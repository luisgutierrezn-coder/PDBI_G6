// Indicadores de cada toma y evolución del paciente frente a su propia línea base.
// Los mismos que analisis/metricas.py y progreso.py:
//   cambio = hoy − línea base (sesiones 1 a 3), y solo cuenta si supera el margen de variación normal.
// El margen usa el mayor de dos ruidos: el de sanos entre días (GrabMyo, referencia_normal.json) y el de las
// propias tomas del paciente en una misma sesión. Por eso conviene hacer 2 o 3 tomas por sesión.
import 'dart:math';

import 'estado.dart';

class Indicador {
  const Indicador(this.nombre, this.explica, {required this.sentido, this.log = true, this.sem, this.unidad = ''});
  final String nombre;
  final String explica;
  final int sentido;      // +1 mayor es mejor · −1 menor es mejor · 0 sin sentido fijo (solo se dice si cambió)
  final bool log;         // cambia por proporción (%) y no por diferencia
  final double? sem;      // error de medida entre días en sanos (GrabMyo), en log; null = sin referencia
  final String unidad;
}

/// SEM entre días de GrabMyo 1.1.0 (43 sanos, días 1, 8 y 29), copiados de analisis/referencia_normal.json.
const indicadoresFuerza = {
  // La amplitud no tiene sentido fijo: en quien casi no mueve, subir es mejora; en quien ya mueve, bajar con el
  // mismo movimiento es más eficiente (Hesam-Shariati et al. 2017). Aquí solo se dice si subió o bajó; quién
  // mejora lo decide el análisis (analisis/mejora.py), que la cruza con la cámara y el nivel del paciente.
  'amplitud_cerrar': Indicador('Activación al cerrar', 'Flexores al cerrar el puño (su lectura depende del nivel)', sentido: 0, sem: 0.3485, unidad: 'mV'),
  'amplitud_abrir': Indicador('Activación al abrir', 'Extensores al abrir la mano (su lectura depende del nivel)', sentido: 0, sem: 0.2072, unidad: 'mV'),
  'amplitud_pinza': Indicador('Activación en la pinza', 'Canal de pinza (su lectura depende del nivel)', sentido: 0, sem: 0.3627, unidad: 'mV'),
  'cocontraccion_cerrar':
      Indicador('Co-contracción al cerrar', 'Extensores / flexores al cerrar (menor = más selectivo)', sentido: -1, sem: 0.4914),
  'cocontraccion_abrir':
      Indicador('Co-contracción al abrir', 'Flexores / extensores al abrir (menor = más selectivo)', sentido: -1, sem: 0.4622),
  'relacion_abrir_cerrar': Indicador('Abrir frente a cerrar', 'Extensores al abrir / flexores al cerrar', sentido: 1, sem: 0.3698),
  'relacion_pinza_cerrar': Indicador('Pinza frente a cerrar', 'Pinza / flexores al cerrar', sentido: 1, sem: 0.5019),
  'inestabilidad_cerrar': Indicador('Variación al cerrar', 'Cuánto oscila la fuerza al sostener el puño', sentido: -1, sem: 0.4858),
  'inestabilidad_abrir': Indicador('Variación al abrir', 'Cuánto oscila al sostener la mano abierta', sentido: -1, sem: 0.4046),
  'activacion_cerrar_s':
      Indicador('Reacción al cerrar', 'Segundos desde la orden hasta que los flexores se activan', sentido: -1, log: false, unidad: 's'),
};

/// Tareas: "tarea_pct:botella" (% del máximo del músculo que más trabaja) y "tarea_cv:botella" (variación del agarre).
Indicador indicadorDe(String clave) {
  if (indicadoresFuerza[clave] case final i?) return i;
  final [tipo, tarea] = clave.split(':');
  return tipo == 'tarea_pct'
      ? Indicador('${nombreDeTarea(tarea)} · fuerza usada', '% del máximo del músculo que más trabaja', sentido: 0, unidad: '%')
      : Indicador('${nombreDeTarea(tarea)} · firmeza', 'Variación al sostener (menor = agarre más firme)', sentido: -1);
}

double mediana(Iterable<double> valores) {
  final v = valores.where((x) => x.isFinite).toList()..sort();
  if (v.isEmpty) return double.nan;
  return v.length.isOdd ? v[v.length ~/ 2] : (v[v.length ~/ 2 - 1] + v[v.length ~/ 2]) / 2;
}

/// Media y variación relativa (desviación / media) de un canal entre `desde` y `hasta`.
(double, double) tramo(List<(double, double)> serie, double desde, double hasta) {
  final v = [for (final x in serie) if (x.$1 >= desde && x.$1 < hasta) x.$2];
  if (v.length < 5) return (double.nan, double.nan);
  final media = v.reduce((a, b) => a + b) / v.length;
  final desv = sqrt(v.map((x) => (x - media) * (x - media)).reduce((a, b) => a + b) / v.length);
  return (media, media > 0 ? desv / media : double.nan);
}

Map<String, double> indicadoresDeToma(DatosToma t) {
  final r = t.modo == Modo.tareas ? _deTareas(t) : _deFuerza(t);
  r.removeWhere((_, v) => !v.isFinite);
  return r;
}

/// Ventana estable de 1 a 4 s de cada repetición; mediana de las repeticiones (metricas.py).
Map<String, double> _deFuerza(DatosToma t) {
  final amp = <(String, String), List<double>>{};
  final cv = <(String, String), List<double>>{};
  final act = <(String, String), List<double>>{};
  for (final c in t.canales) {
    final serie = t.serie(c).toList();
    final umbral = t.calibracion[c]?.umbral;
    for (final p in t.pasos) {
      final (m, v) = tramo(serie, p.inicio + 1, p.inicio + 4);
      amp.putIfAbsent((p.gesto, c), () => []).add(m);
      cv.putIfAbsent((p.gesto, c), () => []).add(v);
      if (umbral != null) {
        final arriba = serie.where((x) => x.$1 >= p.inicio && x.$1 < p.fin && x.$2 > umbral);
        act.putIfAbsent((p.gesto, c), () => []).add(arriba.isEmpty ? double.nan : arriba.first.$1 - p.inicio);
      }
    }
  }
  double bruto(String g, String c) => mediana(amp[(g, c)] ?? const []);
  // un gesto que no llega a 2× el reposo no cuenta, igual que el umbral del firmware
  double activa(String g, String c) => bruto(g, c) >= 2 * bruto('reposo', c) ? bruto(g, c) : double.nan;
  final cerrar = activa('cerrar', 'flexores');
  final abrir = activa('abrir', 'extensores');
  final pinza = activa('pinza', 'muneca');
  return {
    'amplitud_cerrar': cerrar,
    'amplitud_abrir': abrir,
    'amplitud_pinza': pinza,
    'cocontraccion_cerrar': bruto('cerrar', 'extensores') / cerrar,
    'cocontraccion_abrir': bruto('abrir', 'flexores') / abrir,
    'relacion_abrir_cerrar': abrir / cerrar,
    'relacion_pinza_cerrar': pinza / cerrar,
    'inestabilidad_cerrar': mediana(cv[('cerrar', 'flexores')] ?? const []),
    'inestabilidad_abrir': mediana(cv[('abrir', 'extensores')] ?? const []),
    'activacion_cerrar_s': mediana(act[('cerrar', 'flexores')] ?? const []),
  };
}

/// Cada tarea: el músculo que más trabaja, cuánto de su máximo usa y qué tan firme lo sostiene
/// (de 2 s después de empezar a 1 s antes del final: agarre ya estable).
Map<String, double> _deTareas(DatosToma t) {
  final r = <String, double>{};
  for (final (tarea, pct, cv, _) in resumenDeTareas(t)) {
    r['tarea_pct:$tarea'] = pct;
    r['tarea_cv:$tarea'] = cv;
  }
  return r;
}

/// (tarea, % del máximo del músculo principal, su variación, músculo principal) de cada tarea de la toma.
List<(String, double, double, String)> resumenDeTareas(DatosToma t) {
  final r = <(String, double, double, String)>[];
  for (final tarea in t.gestos) {
    final pasos = t.pasos.where((p) => p.gesto == tarea);
    String? principal;
    var mejor = -1.0, cvPrincipal = double.nan;
    for (final c in t.canales) {
      final cal = t.calibracion[c];
      if (cal?.mvc == null) continue;
      final serie = t.serie(c).toList();
      final tramos = [for (final p in pasos) tramo(serie, p.inicio + 2, p.fin - 1)];
      final pct = cal!.porcentaje(mediana(tramos.map((x) => x.$1)));
      if (pct.isFinite && pct > mejor) {
        mejor = pct;
        principal = c;
        cvPrincipal = mediana(tramos.map((x) => x.$2));
      }
    }
    if (principal != null) r.add((tarea, mejor, cvPrincipal, principal));
  }
  return r;
}

// ---------------------------------------------------------------- evolución

const sesionesDeBase = 3;
const _z = 1.96;

class Punto {
  Punto(this.sesion, this.fecha, this.valor, this.tomas);
  final int sesion;      // 1, 2, 3… en el orden de las sesiones del paciente
  final String fecha;
  final double valor;    // mediana de sus tomas completas
  final int tomas;
}

class Evolucion {
  Evolucion(this.clave, this.indicador, this.puntos,
      {required this.estado, this.base, this.bajo, this.alto, this.cambio = '', this.nBase = 0, this.soloPropio = false});
  final String clave;
  final Indicador indicador;
  final List<Punto> puntos;
  final String estado;         // mejora · retroceso · sin cambio claro · subió · bajó · armando línea base · sin margen
  final double? base;          // línea base y franja de variación normal, en las unidades del indicador
  final double? bajo;
  final double? alto;
  final String cambio;         // de la última sesión frente a la línea base: "+35%" o "−0.4 s"
  final int nBase;             // cuántas sesiones forman la línea base
  final bool soloPropio;       // el margen sale solo de sus tomas (no hay referencia de sanos): orientativo
}

/// `sesiones`: de la más antigua a la más nueva, cada una con su fecha y los indicadores de sus tomas completas.
List<Evolucion> evolucion(List<(String, List<Map<String, double>>)> sesiones) {
  final claves = <String>[
    for (final k in indicadoresFuerza.keys)
      if (sesiones.any((s) => s.$2.any((t) => t.containsKey(k)))) k,
  ];
  final deTareas = {for (final s in sesiones) for (final t in s.$2) ...t.keys.where((k) => k.startsWith('tarea_'))}.toList()
    ..sort((a, b) => a.split(':').last == b.split(':').last ? b.compareTo(a) : a.split(':').last.compareTo(b.split(':').last));
  claves.addAll(deTareas);

  final r = <Evolucion>[];
  for (final clave in claves) {
    final ind = indicadorDe(clave);
    double ida(double v) => ind.log ? log(v) : v;
    double vuelta(double x) => ind.log ? exp(x) : x;
    final puntos = <Punto>[];
    var suma = 0.0, grados = 0;
    for (var i = 0; i < sesiones.length; i++) {
      final v = [
        for (final t in sesiones[i].$2)
          if (t[clave] case final x? when x.isFinite && (!ind.log || x > 0)) ida(x),
      ];
      if (v.isEmpty) continue;
      puntos.add(Punto(i + 1, sesiones[i].$1, vuelta(mediana(v)), v.length));
      if (v.length >= 2) {
        final m = v.reduce((a, b) => a + b) / v.length;
        suma += v.map((x) => (x - m) * (x - m)).reduce((a, b) => a + b);
        grados += v.length - 1;
      }
    }
    if (puntos.isEmpty) continue;
    final propio = grados > 0 ? sqrt(suma / grados) : 0.0;
    final sigma = max(ind.sem ?? 0.0, propio);
    final nBase = puntos.length == 1 ? 1 : min(sesionesDeBase, puntos.length - 1);
    final base = puntos.take(nBase).map((p) => ida(p.valor)).reduce((a, b) => a + b) / nBase;
    if (sigma == 0) {
      r.add(Evolucion(clave, ind, puntos, estado: 'sin margen', base: vuelta(base), nBase: nBase));
      continue;
    }
    final margen = _z * sigma * sqrt(1 + 1 / nBase);
    final soloPropio = ind.sem == null;
    if (puntos.length == 1) {
      r.add(Evolucion(clave, ind, puntos,
          estado: 'armando línea base', base: vuelta(base), bajo: vuelta(base - margen), alto: vuelta(base + margen),
          nBase: 1, soloPropio: soloPropio));
      continue;
    }
    final diferencia = ida(puntos.last.valor) - base;
    final String estado;
    if (diferencia.abs() <= margen) {
      estado = 'sin cambio claro';
    } else if (ind.sentido == 0) {
      estado = diferencia > 0 ? 'subió' : 'bajó';
    } else {
      estado = diferencia * ind.sentido > 0 ? 'mejora' : 'retroceso';
    }
    final cambio = ind.log
        ? '${diferencia >= 0 ? '+' : '−'}${(100 * (exp(diferencia) - 1)).abs().round()}%'
        : '${diferencia >= 0 ? '+' : '−'}${diferencia.abs().toStringAsFixed(1)} ${ind.unidad}';
    r.add(Evolucion(clave, ind, puntos,
        estado: estado, base: vuelta(base), bajo: vuelta(base - margen), alto: vuelta(base + margen),
        cambio: cambio, nBase: nBase, soloPropio: soloPropio));
  }
  return r;
}
