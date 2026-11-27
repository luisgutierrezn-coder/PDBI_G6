"""MaKi · Evolución del EMG del paciente frente a su línea base: datos para el terapeuta, sin veredicto.

MaKi no decide si el paciente mejoró: entrega cada medición con su contexto y el terapeuta decide.
  - valor de la sesión: el del ejercicio de esa sesión · línea base: sus 3 primeras sesiones con señal buena
  - franja de variación normal = línea base ± 1.96 × σ × √(1 + 1/n); σ = el mayor entre la variación entre
    días de sanos y la variación entre sus repeticiones. La de sanos sale de referencia_maki.json si ya se midió
    con MaKi entre días (calcular_referencia_maki.py, ver PROTOCOLO_REFERENCIA_MAKI.md); si no, de GrabMyo
  - estado: solo dice si el valor quedó dentro, por encima o por debajo de esa franja, y cuántas sesiones
    seguidas lleva fuera. No dice "mejora" ni "retroceso".
  - la activación se compara en mV, sin % MVC: la MVC del mismo día sube junto con la fuerza y esconde el
    cambio; y en GrabMyo dividir entre otra tarea del mismo electrodo aumentó el ruido entre días
    (ver Hito3/analisis/repetibilidad_referencia.py)
  - fuerza máxima = la MVC en mV de la calibración de cada sesión, comparada consigo misma entre sesiones
  - las sesiones con señal débil (MVC < 20 veces el reposo) no entran y quedan como aviso
Antes había un "nivel del paciente" que cambiaba el sentido de la activación; se quitó: con datos reales
clasificaba como "bajo" a una persona sana y el criterio es del terapeuta.
"""
import json
import os

import numpy as np

REFERENCIA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "referencia_normal.json")
# Variación entre días medida con el propio MaKi en sanos. Si no existe, se usa GrabMyo.
REFERENCIA_MAKI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "referencia_maki.json")
SESIONES_BASE = 3
Z = 1.96

# ayuda: una línea de contexto para el terapeuta (no es un veredicto)
INDICADORES = {
    "fuerza_maxima_flexores": {"nombre": "Fuerza máxima de flexores (cerrar)", "unidad": "mV", "log": True,
                               "sem_grabmyo": "amplitud_cerrar",
                               "ayuda": "MVC de la calibración. Más alta suele indicar más fuerza para cerrar."},
    "fuerza_maxima_extensores": {"nombre": "Fuerza máxima de extensores (abrir)", "unidad": "mV", "log": True,
                                 "sem_grabmyo": "amplitud_abrir",
                                 "ayuda": "MVC de la calibración. Más alta suele indicar más fuerza para abrir."},
    "fuerza_maxima_muneca": {"nombre": "Fuerza máxima en la pinza (muñeca)", "unidad": "mV", "log": True,
                             "sem_grabmyo": "amplitud_pinza",
                             "ayuda": "MVC de la calibración del electrodo de muñeca."},
    "activacion_cerrar_mv": {"nombre": "Activación de flexores en el puño", "unidad": "mV", "log": True,
                             "sem_grabmyo": "amplitud_cerrar",
                             "ayuda": "Depende de cuánto apriete en el ejercicio: leer junto con el cierre de los "
                                      "dedos (cámara)."},
    "cocontraccion_cerrar": {"nombre": "Co-contracción en el puño", "unidad": "extensores / flexores", "log": True,
                             "sem_grabmyo": "cocontraccion_cerrar",
                             "ayuda": "Al agarrar es normal que los extensores también trabajen."},
    "inestabilidad_cerrar": {"nombre": "Variación de la activación en el puño", "unidad": "CV", "log": True,
                             "sem_grabmyo": "inestabilidad_cerrar", "ayuda": "Más baja = activación más pareja."},
    "reaccion_cerrar_s": {"nombre": "Tiempo hasta activar en el puño", "unidad": "s", "log": False,
                          "ayuda": "Incluye el tiempo de reacción a la señal de empezar."},
    "eficiencia_cerrar": {"nombre": "Movimiento por mV en el puño", "unidad": "° por mV", "log": True,
                          "ayuda": "Cierre de los dedos (cámara) ÷ activación: más alto = el mismo movimiento con "
                                   "menos activación."},
    "activacion_pinza_mv": {"nombre": "Activación de la muñeca en la pinza", "unidad": "mV", "log": True,
                            "sem_grabmyo": "amplitud_pinza",
                            "ayuda": "Leer junto con el recorrido de la pinza (cámara)."},
    "inestabilidad_pinza": {"nombre": "Variación de la activación en la pinza", "unidad": "CV", "log": True,
                            "ayuda": "Más baja = activación más pareja."},
    "reaccion_pinza_s": {"nombre": "Tiempo hasta activar en la pinza", "unidad": "s", "log": False,
                         "ayuda": "Incluye el tiempo de reacción a la señal de empezar."},
    "eficiencia_pinza": {"nombre": "Movimiento por mV en la pinza", "unidad": "recorrido por mV", "log": True,
                         "ayuda": "Recorrido de la pinza (cámara) ÷ activación."},
}


def cargar_referencia(ruta=REFERENCIA):
    with open(ruta, encoding="utf-8") as f:
        return json.load(f)


def cargar_referencia_maki(ruta=None):
    """{indicador: {"sigma_usado", "personas", "dias", ...}} o {} si todavía no se midió con MaKi."""
    ruta = ruta or REFERENCIA_MAKI
    try:
        with open(ruta, encoding="utf-8") as f:
            return json.load(f).get("indicadores") or {}
    except (OSError, ValueError):
        return {}


def origen_maki(r):
    if r.get("origen"):              # p. ej. la referencia provisional del mismo día (calcular_referencia_maki.py)
        return r["origen"]
    quienes = f"{r['personas']} persona" + ("s" if r["personas"] != 1 else "")
    return f"variación entre días medida con MaKi ({quienes}, {r['dias']} días)"


def estado_neutro(fuera_ultima, seguidas):
    """Dónde quedó la última sesión respecto de la franja, sin decir si es bueno o malo."""
    if fuera_ultima == 0:
        return "dentro de la variación normal"
    lado = "por encima" if fuera_ultima > 0 else "por debajo"
    extra = f" ({seguidas} sesiones seguidas)" if seguidas >= 2 else ""
    return f"{lado} de la variación normal{extra}"


def cambio_texto(d, ind):
    if ind["log"]:
        return f"{'+' if d >= 0 else '−'}{abs(np.expm1(d) * 100):.0f}%"
    return f"{'+' if d >= 0 else '−'}{abs(d):.1f} {ind['unidad']}"


def evolucion(sesiones, nivel_fijo=None, referencia=None, referencia_maki=None):
    """sesiones: de la más antigua a la más nueva, cada una {"valores": {...}, "reps": {...}, "avisos": [...]}.

    Devuelve, por indicador: serie, línea base, franja, cambio y estado (neutro), y los avisos de cada sesión.
    nivel_fijo se acepta por compatibilidad con la app, pero ya no se usa.
    """
    referencia = referencia or cargar_referencia()
    maki = cargar_referencia_maki() if referencia_maki is None else referencia_maki
    valores = [s.get("valores") or {} for s in sesiones]
    salida = {"indicadores": {}, "avisos": [list(s.get("avisos") or []) for s in sesiones]}

    for clave, ind in INDICADORES.items():
        serie = [v.get(clave) for v in valores]
        puntos = [(i, x) for i, x in enumerate(serie) if x is not None and (x > 0 or not ind["log"])]

        if not puntos:
            continue

        ida = np.log if ind["log"] else (lambda x: x)
        vuelta = np.exp if ind["log"] else (lambda x: x)
        fila = {"nombre": ind["nombre"], "unidad": ind["unidad"], "ayuda": ind["ayuda"], "serie": serie}
        # Línea base: las primeras 3 sesiones con valor (las de señal débil ya vienen vacías)
        en_base = [float(ida(x)) for _, x in puntos[:SESIONES_BASE]]

        if len(puntos) <= SESIONES_BASE:
            fila["estado"] = "armando línea base"
            salida["indicadores"][clave] = fila
            continue

        propio = []
        for s in sesiones:
            reps = [float(ida(x)) for x in (s.get("reps") or {}).get(clave, [])
                    if x is not None and (x > 0 or not ind["log"])]
            if len(reps) >= 2:
                propio.append((np.var(reps, ddof=1), len(reps) - 1))
        sigma_propio = float(np.sqrt(sum(a * b for a, b in propio) / sum(b for _, b in propio))) if propio else 0.0
        if clave in maki:
            sem, origen_sanos = float(maki[clave]["sigma_usado"]), origen_maki(maki[clave])
        else:
            sem = referencia["indicadores"].get(ind.get("sem_grabmyo"), {}).get("sem", 0.0) if ind["log"] else 0.0
            origen_sanos = "variación entre días de sanos (GrabMyo)"
        sigma = max(sem, sigma_propio)
        linea = float(np.mean(en_base))
        fila["linea_base"] = float(vuelta(linea))

        if sigma == 0:
            fila["estado"] = "sin margen"
            salida["indicadores"][clave] = fila
            continue

        margen = Z * sigma * np.sqrt(1 + 1 / len(en_base))
        fila["franja"] = [float(vuelta(linea - margen)), float(vuelta(linea + margen))]
        fila["margen_origen"] = (origen_sanos if sem >= sigma_propio
                                 else "variación entre sus repeticiones (orientativo)")

        def fuera(x):
            d = ida(x) - linea
            return 0 if abs(d) <= margen else int(np.sign(d))

        lados = [fuera(x) for _, x in puntos[SESIONES_BASE:]]
        seguidas = 0
        for lado in reversed(lados):
            if lado != 0 and lado == lados[-1]:
                seguidas += 1
            else:
                break
        fila["cambio"] = cambio_texto(float(ida(puntos[-1][1]) - linea), ind)
        fila["estado"] = estado_neutro(lados[-1], seguidas)
        salida["indicadores"][clave] = fila

    return salida
