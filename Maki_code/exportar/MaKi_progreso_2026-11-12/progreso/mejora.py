"""MaKi · De las tomas que guarda la app a la mejora del paciente. Es lo que el servicio de análisis le entrega a
la app fusionada.

1. Por toma (datos.csv del EMG, angulos.csv de la cámara si la hay, toma.json):
   - activación de cada músculo en su gesto, en mV y en "veces su referencia submáxima" (la botella de 500 ml,
     los dedos estirados en el aire, la tarjeta en pinza). La referencia se mide en la misma toma, así que no
     depende de dónde quedó el electrodo ni de cómo está la piel, y tampoco de la motivación ni del dolor,
     como pasa con el máximo (MVC).
   - lo que hizo la mano (cámara): cierre del puño al cerrar y apertura al abrir, en %.
   - eficiencia = movimiento logrado ÷ activación en veces la referencia: cuánto movimiento sale por cada
     unidad de esfuerzo.
2. Nivel del paciente, con su línea base (sesiones 1 a 3):
   - "bajo": todavía no completa el gesto (la cámara ve menos del 50% de cierre o de apertura) o, sin cámara,
     el músculo sube menos de 5 veces su reposo.
   - "medio_alto": completa el gesto.
3. Cómo se lee la activación según el nivel (Hesam-Shariati et al., Front Neurol 2017;8:340):
   - nivel bajo: activar más ES mejora (recupera la capacidad de activar el músculo).
   - nivel medio o alto: la activación solo se informa (subió o bajó). Lo que decide es la eficiencia:
     el mismo movimiento con menos esfuerzo es mejora; menos activación con menos movimiento, no.
4. Evolución: valor de la sesión = mediana de sus tomas completas · línea base = sesiones 1 a 3 · margen =
   1.96 × σ × √(1 + 1/n) · "mejora" solo si sale del margen dos sesiones seguidas ("posible mejora" con una).
   σ = el mayor entre el de sanos (GrabMyo, solo para la amplitud en mV) y el de las tomas del propio paciente.
   Sin ninguno de los dos, el estado es "sin margen" (se informa el valor, no se califica).

Uso: python mejora.py --paciente P01      (lee %USERPROFILE%\\datos\\maki_sesiones_app\\P01)
"""
import argparse
import json
import os

import numpy as np
import pandas as pd

import leer_sesion_app as lsa
import progreso

VENTANA = (1.0, 4.0)               # parte estable de cada repetición de 5 s (como metricas.py)
GESTO_DE = {"flexores": "cerrar", "extensores": "abrir", "muneca": "pinza"}
REFERENCIA_DE = {"flexores": "ref_flexores", "extensores": "ref_extensores", "muneca": "ref_pinza"}
MOVIMIENTO_MIN_PCT = 50            # nivel bajo si no completa la mitad del gesto (por confirmar con pacientes)
SENAL_MIN_VECES = 5                # sin cámara: nivel bajo si el músculo no sube 5× su reposo (por confirmar)
SESIONES_BASE = 3
Z = 1.96

# sentido: +1 mayor es mejor · −1 menor es mejor · 0 se informa sin calificar · "nivel" depende del paciente
INDICADORES = {
    "activacion_cerrar_mv": {"nombre": "Activación de flexores al cerrar", "unidad": "mV", "log": True,
                             "sentido": "nivel", "sem_grabmyo": "amplitud_cerrar"},
    "activacion_abrir_mv": {"nombre": "Activación de extensores al abrir", "unidad": "mV", "log": True,
                            "sentido": "nivel", "sem_grabmyo": "amplitud_abrir"},
    "activacion_pinza_mv": {"nombre": "Activación en la pinza", "unidad": "mV", "log": True,
                            "sentido": "nivel", "sem_grabmyo": "amplitud_pinza"},
    "activacion_cerrar_ref": {"nombre": "Flexores al cerrar (veces su referencia)", "unidad": "×", "log": True,
                              "sentido": "nivel"},
    "activacion_abrir_ref": {"nombre": "Extensores al abrir (veces su referencia)", "unidad": "×", "log": True,
                             "sentido": "nivel"},
    "activacion_pinza_ref": {"nombre": "Pinza (veces su referencia)", "unidad": "×", "log": True, "sentido": "nivel"},
    "cierre_pct": {"nombre": "Cierre del puño (cámara)", "unidad": "%", "log": False, "sentido": 1},
    "apertura_pct": {"nombre": "Apertura de la mano (cámara)", "unidad": "%", "log": False, "sentido": 1},
    "eficiencia_cerrar": {"nombre": "Eficiencia al cerrar", "unidad": "% por vez de la referencia", "log": True,
                          "sentido": 1},
    "eficiencia_abrir": {"nombre": "Eficiencia al abrir", "unidad": "% por vez de la referencia", "log": True,
                         "sentido": 1},
    "cocontraccion_abrir": {"nombre": "Co-contracción al abrir", "unidad": "", "log": True, "sentido": -1,
                            "sem_grabmyo": "cocontraccion_abrir"},
}


# ---------------------------------------------------------------- 1. por toma

def _ventanas(datos, pasos, canal, gesto, desde=VENTANA[0], hasta=VENTANA[1]):
    """Mediana entre repeticiones del promedio de un canal en la ventana estable de cada repetición."""
    medias = []
    for _, p in pasos[pasos.gesto == gesto].iterrows():
        d = datos[(datos.t_s >= p.inicio_s + desde) & (datos.t_s < p.inicio_s + hasta)][canal].dropna()
        if len(d) >= 5:
            medias.append(d.mean())
    return float(np.median(medias)) if medias else np.nan


def indicadores_toma(carpeta):
    meta, datos, pasos = lsa.leer(carpeta)
    r, canales = {}, meta["canales"]
    for canal, gesto in GESTO_DE.items():
        if canal not in canales:
            continue
        nombre = gesto if gesto != "cerrar" else "cerrar"
        reposo = _ventanas(datos, pasos, canal, "reposo")
        gesto_mv = _ventanas(datos, pasos, canal, gesto)
        ref = _ventanas(datos, pasos, canal, REFERENCIA_DE[canal])
        r[f"senal_{nombre}_veces"] = gesto_mv / reposo if reposo > 0 else np.nan
        if gesto_mv >= 2 * reposo:                     # el gesto activó el músculo (como el umbral del firmware)
            r[f"activacion_{nombre}_mv"] = gesto_mv
            # la referencia solo vale si también activó el músculo; si no, la división no dice nada
            if ref >= 2 * reposo:
                r[f"activacion_{nombre}_ref"] = gesto_mv / ref
    if {"flexores", "extensores"} <= set(canales):
        ext = _ventanas(datos, pasos, "extensores", "abrir")
        flex = _ventanas(datos, pasos, "flexores", "abrir")
        if ext > 0:
            r["cocontraccion_abrir"] = flex / ext

    ruta = os.path.join(carpeta, "angulos.csv")
    if os.path.exists(ruta):
        mano = pd.read_csv(ruta)
        if "cierre_pct" in mano and mano.cierre_pct.notna().any():
            cerrar = _ventanas(mano.rename(columns={"cierre_pct": "v"}), pasos, "v", "cerrar")
            abrir = _ventanas(mano.rename(columns={"cierre_pct": "v"}), pasos, "v", "abrir")
            r["cierre_pct"] = cerrar
            r["apertura_pct"] = 100 - abrir if np.isfinite(abrir) else np.nan
            if np.isfinite(r.get("activacion_cerrar_ref", np.nan)):
                r["eficiencia_cerrar"] = r["cierre_pct"] / r["activacion_cerrar_ref"]
            if np.isfinite(r.get("activacion_abrir_ref", np.nan)):
                r["eficiencia_abrir"] = r["apertura_pct"] / r["activacion_abrir_ref"]
    return {k: float(v) for k, v in r.items() if v is not None and np.isfinite(v) and v > 0}


# ---------------------------------------------------------------- 2. nivel del paciente

def nivel(sesiones_base):
    """sesiones_base: lista de dicts (valor de cada sesión de la línea base). Devuelve (nivel, por qué)."""
    def med(clave):
        v = [s[clave] for s in sesiones_base if clave in s]
        return float(np.median(v)) if v else None

    cierre, apertura = med("cierre_pct"), med("apertura_pct")
    if cierre is not None and apertura is not None:
        if min(cierre, apertura) < MOVIMIENTO_MIN_PCT:
            return "bajo", f"la cámara ve {cierre:.0f}% de cierre y {apertura:.0f}% de apertura (menos de {MOVIMIENTO_MIN_PCT}%)"
        return "medio_alto", f"completa el gesto: {cierre:.0f}% de cierre y {apertura:.0f}% de apertura"
    senal = [x for x in (med("senal_cerrar_veces"), med("senal_abrir_veces")) if x is not None]
    if not senal:
        return "sin_datos", "no hay datos de la línea base"
    if min(senal) < SENAL_MIN_VECES:
        return "bajo", f"sin cámara: el músculo sube {min(senal):.1f} veces su reposo (menos de {SENAL_MIN_VECES})"
    return "medio_alto", f"sin cámara: el músculo sube {min(senal):.1f} veces su reposo"


def sentido(clave, niv):
    s = INDICADORES[clave]["sentido"]
    if s != "nivel":
        return s
    return 1 if niv == "bajo" else 0       # en medio_alto se informa; decide la eficiencia


# ---------------------------------------------------------------- 3. evolución

def valor_sesion(tomas, clave):
    v = [t[clave] for t in tomas if clave in t]
    return float(np.median(v)) if v else None


def evolucion(sesiones, nivel_fijo=None, referencia=None):
    """sesiones: lista (de la más antigua a la más nueva) de listas de dicts, uno por toma completa.
    Devuelve el nivel y, por indicador: valores por sesión, línea base, margen, cambio y estado."""
    referencia = referencia or progreso.cargar_referencia()
    valores = [{k: valor_sesion(tomas, k) for k in set().union(*tomas)} if tomas else {} for tomas in sesiones]
    valores = [{k: v for k, v in s.items() if v is not None} for s in valores]
    base = valores[:SESIONES_BASE]
    niv, por_que = (nivel_fijo, "elegido por el terapeuta") if nivel_fijo else nivel(base)
    claves = [k for k in INDICADORES if any(k in s for s in valores)]
    salida = {"nivel": niv, "nivel_por_que": por_que, "indicadores": {}}
    for k in claves:
        ind = INDICADORES[k]
        ida = np.log if ind["log"] else (lambda x: x)
        vuelta = np.exp if ind["log"] else (lambda x: x)
        serie = [s.get(k) for s in valores]
        puntos = [(i, x) for i, x in enumerate(serie) if x is not None]
        en_base = [ida(x) for i, x in puntos if i < SESIONES_BASE]
        fila = {"nombre": ind["nombre"], "unidad": ind["unidad"], "serie": serie,
                "sentido": sentido(k, niv)}
        if len(puntos) <= SESIONES_BASE or not en_base:
            fila["estado"] = "armando línea base"
            salida["indicadores"][k] = fila
            continue
        # ruido: el de sanos (si existe para este indicador) o el de sus propias tomas, el mayor
        propio = []
        for i, tomas in enumerate(sesiones):
            v = [ida(t[k]) for t in tomas if k in t]
            if len(v) >= 2:
                propio.append((np.var(v, ddof=1), len(v) - 1))
        sigma_propio = np.sqrt(sum(a * b for a, b in propio) / sum(b for _, b in propio)) if propio else 0.0
        sem = referencia["indicadores"].get(ind.get("sem_grabmyo"), {}).get("sem", 0.0) if ind["log"] else 0.0
        sigma = max(sem, sigma_propio)
        linea = float(np.mean(en_base))
        fila["linea_base"] = float(vuelta(linea))
        if sigma == 0:
            fila["estado"] = "sin margen"
            salida["indicadores"][k] = fila
            continue
        margen = Z * sigma * np.sqrt(1 + 1 / len(en_base))
        fila["franja"] = (float(vuelta(linea - margen)), float(vuelta(linea + margen)))
        fila["margen_origen"] = "sanos (GrabMyo)" if sem >= sigma_propio else "sus propias tomas (orientativo)"

        def fuera(x):
            d = ida(x) - linea
            return 0 if abs(d) <= margen else int(np.sign(d))

        ultimas = [x for _, x in puntos[-2:]]
        f_ult, f_ant = fuera(ultimas[-1]), fuera(ultimas[0]) if len(ultimas) == 2 else 0
        d = ida(ultimas[-1]) - linea
        fila["cambio"] = f"{'+' if d >= 0 else '−'}{abs(np.expm1(d) * 100):.0f}%" if ind["log"] else \
            f"{'+' if d >= 0 else '−'}{abs(d):.1f} {ind['unidad']}"
        s = fila["sentido"]
        if f_ult == 0:
            estado = "sin cambio claro"
        elif s == 0:
            estado = "subió" if f_ult > 0 else "bajó"
        else:
            bueno = f_ult * s > 0
            seguida = f_ant == f_ult
            estado = ("mejora" if seguida else "posible mejora") if bueno else ("retroceso" if seguida else "posible retroceso")
        fila["estado"] = estado
        salida["indicadores"][k] = fila
    return salida


# ---------------------------------------------------------------- uso desde la terminal o el servicio

def sesiones_del_paciente(paciente, base=lsa.CARPETA):
    """Lista de sesiones (más antigua primero), cada una con los indicadores de sus tomas de fuerza completas."""
    carpeta = os.path.join(base, paciente)
    nombres = sorted(d for d in os.listdir(carpeta) if os.path.exists(os.path.join(carpeta, d, "sesion.json")))
    sesiones = []
    for n in nombres:
        tomas = []
        for t in lsa.tomas_de(os.path.join(carpeta, n)):
            meta = lsa.leer(t)[0]
            if meta.get("modo") == "fuerza" and meta.get("completa", True):
                tomas.append(indicadores_toma(t))
        sesiones.append(tomas)
    return nombres, sesiones


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Mejora de un paciente frente a su línea base")
    ap.add_argument("--paciente", default="P01")
    ap.add_argument("--nivel", choices=["bajo", "medio_alto"], help="si el terapeuta lo fija a mano")
    ap.add_argument("--json", action="store_true", help="salida para el servicio de la app")
    op = ap.parse_args()
    nombres, sesiones = sesiones_del_paciente(op.paciente)
    r = evolucion(sesiones, op.nivel)
    if op.json:
        print(json.dumps({"sesiones": nombres, **r}, ensure_ascii=False, indent=1))
        raise SystemExit
    print(f"Paciente {op.paciente} · {len(nombres)} sesiones · nivel {r['nivel']} ({r['nivel_por_que']})\n")
    for k, f in r["indicadores"].items():
        print(f"  {f['nombre']:42s} {f['estado']:18s} {f.get('cambio', '')}")
