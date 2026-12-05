import numpy as np
from scipy.signal import lfilter


# ==========================================================
# CADENA DEL FIRMWARE (para cuando la placa envíe el ADC crudo)
# ==========================================================

FS = 1000
ALFA_OFFSET = 0.001
ALFA_RMS = 0.01
ALFA_LENTO = 0.004
MUESTRAS_OFFSET = 200

PASA_ALTOS_20 = (np.array([0.91496843, -1.82993686, 0.91496843]),
                 np.array([1, -1.82269350, 0.83718022]))
NOTCH_60 = (np.array([0.96449459, -1.79352877, 0.96449459]),
            np.array([1, -1.79352877, 0.92898917]))


def cadena_esp32(x_mV, notch=NOTCH_60):
    """Lo mismo que el loop del firmware con una señal a 1 kHz. Devuelve (rms, rms_lento)."""
    x = np.asarray(x_mV, dtype=float)
    offset0 = x[:MUESTRAS_OFFSET].mean()
    offset, _ = lfilter([ALFA_OFFSET], [1, ALFA_OFFSET - 1], x, zi=[(1 - ALFA_OFFSET) * offset0])
    emg = lfilter(*notch, lfilter(*PASA_ALTOS_20, x - offset))
    cuad = emg * emg
    media2 = lfilter([ALFA_RMS], [1, ALFA_RMS - 1], cuad)
    media2_lenta = lfilter([ALFA_LENTO], [1, ALFA_LENTO - 1], cuad)
    return np.sqrt(media2), np.sqrt(media2_lenta)


# ==========================================================
# CONFIGURACIÓN
# ==========================================================

EJERCICIOS_EMG = {
    "full_fist": {
        "gesto": "cerrar",
        "principal": ("flexores",),
        "antagonista": "extensores",
        "movimiento": "mean_flexion_excursion_deg"
    },
    "pinch_index": {
        "gesto": "pinza",
        # Solo el electrodo de muñeca. Antes, sin él, se usaban los flexores, que en la pinza casi no se
        # activan (1.2 veces el reposo en una prueba con un voluntario sano): la curva de la pinza seguía ruido.
        "principal": ("muneca",),
        "antagonista": None,
        "movimiento": "pinch_excursion"
    }
}

MIN_MUESTRAS = 5
SUELTO_MAX = 0.2          # más del 20 % del tramo con electrodo suelto: la repetición no cuenta
VECES_ACTIVO = 2          # como el firmware: activo si supera 2 veces el reposo
# como el firmware: si la MVC no llega a estas veces el reposo, la señal es débil (bajo para pacientes con ACV)
RELACION_MIN = {"flexores": 10, "extensores": 10, "muneca": 5}
# Co-contracción y movimiento por mV son cocientes: si la activación del ejercicio no llega a 3 veces el reposo,
# el ruido de reposo pesa demasiado y el cociente sigue al ruido. A 3 veces, el ruido suma ≤ 6 % a la amplitud.
# En 5 sesiones de un voluntario sano (2026-11-27) el puño salió a 1.9–3.3 veces el reposo y la co-contracción iba de 2.0
# a 0.5 solo porque la activación subía.
VECES_COCIENTE = 3


def calidad_canal(reposo_mv, mvc_mv, canal=None):
    """(ok, aviso) de un canal según su calibración. Sin calibración no se puede revisar: se acepta."""
    if not reposo_mv or not mvc_mv:
        return True, None
    veces = mvc_mv / reposo_mv
    minimo = RELACION_MIN.get(canal, 10)
    if veces >= minimo:
        return True, None
    return False, (f"señal débil (la MVC llegó a {veces:.1f} veces el reposo, mínimo {minimo}); "
                   "no se usó: recolocar el electrodo")


def ventana_estable(duracion):
    """MaKi_progreso usa de 1 a 4 s en repeticiones de 5 s: se descarta el primer y el último segundo."""
    if duracion >= 3:
        return 1.0, duracion - 1.0
    return 0.2 * duracion, 0.9 * duracion


# ==========================================================
# SEÑAL GRABADA
# ==========================================================

def series_por_canal(datos_placas):
    """datos_placas: {ip: {"canales", "muestras": [(t_recibido, ms, {canal: mV}, sueltos)], "calibracion"}}.

    Cada placa tiene su propio reloj (ms). Se pasa al reloj de la laptop con el menor desfase visto,
    así los datos que llegan en ráfagas por Wi-Fi quedan otra vez cada 20 ms.
    """
    series, calibracion = {}, {}

    for placa in datos_placas.values():
        muestras = placa.get("muestras") or []
        calibracion.update(placa.get("calibracion") or {})

        if not muestras:
            continue

        recibido = np.array([m[0] for m in muestras], dtype=float)
        ms = np.array([m[1] for m in muestras], dtype=float) / 1000.0
        t = ms + np.min(recibido - ms)
        sueltos = np.array([m[3] for m in muestras], dtype=float)

        for canal in placa.get("canales", []):
            valores = np.array([m[2].get(canal, np.nan) for m in muestras], dtype=float)
            series[canal] = (t, valores, sueltos)

    return series, calibracion


def _tramo(serie, inicio, fin):
    t, v, sueltos = serie
    sel = (t >= inicio) & (t < fin) & np.isfinite(v)
    return v[sel], sueltos[sel], t[sel]


# ==========================================================
# MÉTRICAS POR REPETICIÓN
# ==========================================================

def metricas_repeticion(series, segmento, principal, antagonista, reposo, umbral, mvc):
    duracion = segmento["fin"] - segmento["inicio"]
    v0, v1 = ventana_estable(duracion)
    v, sueltos, _ = _tramo(series[principal], segmento["inicio"] + v0, segmento["inicio"] + v1)

    if len(v) < MIN_MUESTRAS:
        return {"valid": False, "motivo": "pocas muestras de EMG"}

    if np.mean(sueltos > 0) > SUELTO_MAX:
        return {"valid": False, "motivo": "electrodo suelto"}

    amplitud = float(np.mean(v))

    r = {
        "valid": True,
        "amplitud_mv": round(amplitud, 2),
        "cv": round(float(np.std(v) / amplitud), 4) if amplitud > 0 else None,
        "veces_reposo": round(amplitud / reposo, 2) if reposo else None,
        "activo": bool(reposo and amplitud >= VECES_ACTIVO * reposo),
        "pct_mvc": None,
        "t_activacion_s": None,
        "antagonista_mv": None
    }

    if mvc and reposo is not None and mvc > reposo:
        r["pct_mvc"] = round(max(amplitud - reposo, 0) / (mvc - reposo) * 100, 1)

    # Tiempo desde que empieza la fase hasta que el músculo pasa su umbral (toda la fase)
    if umbral:
        todo, _, t = _tramo(series[principal], segmento["inicio"], segmento["fin"])
        arriba = np.flatnonzero(todo > umbral)
        if arriba.size:
            r["t_activacion_s"] = round(float(t[arriba[0]] - segmento["inicio"]), 2)

    if antagonista and antagonista in series:
        va, _, _ = _tramo(series[antagonista], segmento["inicio"] + v0, segmento["inicio"] + v1)
        if len(va) >= MIN_MUESTRAS:
            r["antagonista_mv"] = round(float(np.mean(va)), 2)

    return r


def _mediana(valores):
    v = [x for x in valores if x is not None and np.isfinite(x)]
    return float(np.median(v)) if v else None


def _redondo(v, n=2):
    return round(v, n) if v is not None else None


# ==========================================================
# MÉTRICAS DEL EJERCICIO
# ==========================================================

def calcular(exercise, datos_placas, segmentos, movimiento_por_rep=None):
    """Métricas de EMG de un ejercicio completo.

    segmentos: [{"fase": "posicionamiento"|"ejecucion", "rep": n, "inicio": t, "fin": t}] (reloj de la laptop)
    movimiento_por_rep: {n: movimiento de la cámara en esa repetición}, para la eficiencia.
    """
    cfg = EJERCICIOS_EMG.get(exercise)

    if cfg is None:
        return {"disponible": False, "motivo": "ejercicio sin métricas de EMG por ahora"}

    series, calibracion = series_por_canal(datos_placas)
    principal = next((c for c in cfg["principal"] if c in series), None)

    if principal is None:
        motivo = ("sin electrodo de muñeca en esta sesión" if exercise == "pinch_index"
                  else "no hay datos del canal necesario")
        return {"disponible": False, "motivo": motivo}

    segmentos = [s for s in segmentos if s.get("fin") is not None]
    cal = calibracion.get(principal, {})
    reposo, umbral, mvc = cal.get("reposo_mv"), cal.get("umbral_mv"), cal.get("mvc_mv")
    origen = "calibracion"

    if not reposo:
        # Sin calibración: el reposo sale del posicionamiento (mano relajada)
        medias = []
        for s in segmentos:
            if s["fase"] == "posicionamiento":
                v, _, _ = _tramo(series[principal], s["inicio"], s["fin"])
                if len(v) >= MIN_MUESTRAS:
                    medias.append(float(np.mean(v)))
        reposo = _mediana(medias)
        umbral = VECES_ACTIVO * reposo if reposo else None
        mvc = None
        origen = "posicionamiento"

    movimiento_por_rep = movimiento_por_rep or {}
    repeticiones = []

    for s in segmentos:
        if s["fase"] != "ejecucion":
            continue

        r = metricas_repeticion(series, s, principal, cfg["antagonista"], reposo, umbral, mvc)
        r["numero"] = s["rep"]

        # Eficiencia = movimiento de la cámara por cada mV de activación. Antes era por % MVC, pero la MVC del
        # mismo día sube junto con la fuerza y esconde la mejora (ver emg_progreso.py).
        movimiento = movimiento_por_rep.get(s["rep"])
        if r["valid"] and movimiento is not None and r.get("amplitud_mv"):
            r["eficiencia"] = round(movimiento / r["amplitud_mv"], 4)

        repeticiones.append(r)

    validas = [r for r in repeticiones if r["valid"]]
    activas = [r for r in validas if r["activo"]]
    gesto = cfg["gesto"]

    calidad_ok, calidad_aviso = calidad_canal(reposo if origen == "calibracion" else None, mvc, principal)

    resumen = {
        "gesto": gesto,
        "canal": principal,
        # Si la calibración de este músculo salió débil, la sesión no entra a la evolución (ver indicadores)
        "calidad_ok": calidad_ok,
        "calidad_aviso": calidad_aviso,
        "repeticiones_validas": len(validas),
        "repeticiones_activas": len(activas),
        "reposo_mv": _redondo(reposo),
        "mvc_mv": _redondo(mvc),
        "origen_reposo": origen,
        "senal_veces_reposo": _redondo(_mediana([r["veces_reposo"] for r in validas])),
        # La activación es la mediana de TODAS las repeticiones válidas, aunque no lleguen a 2 veces el reposo.
        # Antes solo contaban las activas: si el paciente dejaba de activar, la sesión quedaba sin valor y la
        # evolución mostraba "armando línea base" en vez de "retroceso". "activa" dice si llegó al umbral.
        "activacion_mv": _redondo(_mediana([r["amplitud_mv"] for r in validas])),
        "activa": bool(activas) and _mediana([r["amplitud_mv"] for r in validas]) >= VECES_ACTIVO * (reposo or 0),
        # El % MVC queda solo para mostrarlo en la sesión: no entra a la evolución
        "activacion_pct_mvc": _redondo(_mediana([r["pct_mvc"] for r in activas]), 1),
        "inestabilidad": _redondo(_mediana([r["cv"] for r in activas]), 4),
        "reaccion_s": _redondo(_mediana([r["t_activacion_s"] for r in activas])),
        "eficiencia": _redondo(_mediana([r.get("eficiencia") for r in activas]), 4),
        "cocontraccion": None
    }

    if cfg["antagonista"]:
        cociente = [
            r["antagonista_mv"] / r["amplitud_mv"]
            for r in activas
            if r.get("antagonista_mv") is not None and r["amplitud_mv"] > 0
        ]
        resumen["cocontraccion"] = _redondo(_mediana(cociente), 4)

    return {
        "disponible": True,
        "repeticiones": repeticiones,
        "resumen": resumen
    }


def activacion_suficiente(resumen):
    """¿La activación del ejercicio llegó a VECES_COCIENTE veces el reposo? (para los cocientes)"""
    veces = resumen.get("senal_veces_reposo")
    if veces is None and resumen.get("reposo_mv") and resumen.get("activacion_mv") is not None:
        veces = resumen["activacion_mv"] / resumen["reposo_mv"]
    return veces is not None and veces >= VECES_COCIENTE


def indicadores(resultado_emg):
    """Pasa el resumen de un ejercicio a los nombres de indicador de la evolución (emg_progreso.py),
    junto con los valores por repetición (para el ruido propio del paciente)."""
    if not resultado_emg or not resultado_emg.get("disponible"):
        return {}, {}

    r = resultado_emg["resumen"]
    g = r["gesto"]

    # La pinza solo vale con el electrodo de muñeca (los resultados viejos pueden traerla medida con flexores)
    if g == "pinza" and r.get("canal") != "muneca":
        return {}, {}

    # Filtro de calidad. Los resultados guardados antes de este cambio no traen "calidad_ok": se revisa con
    # el reposo y la MVC de su calibración, que sí traen.
    ok = r.get("calidad_ok")
    if ok is None:
        ok, _ = calidad_canal(r.get("reposo_mv") if r.get("origen_reposo") == "calibracion" else None,
                              r.get("mvc_mv"), r.get("canal"))
    if not ok:
        return {}, {}
    activas = [x for x in resultado_emg["repeticiones"] if x.get("valid") and x.get("activo")]

    # Sin % MVC: la evolución se lee en mV frente a la línea base del propio paciente
    valores = {
        f"activacion_{g}_mv": r["activacion_mv"],
        f"inestabilidad_{g}": r["inestabilidad"],
        f"eficiencia_{g}": r["eficiencia"],
        f"reaccion_{g}_s": r["reaccion_s"],
        f"senal_{g}_veces": r["senal_veces_reposo"]
    }
    validas = [x for x in resultado_emg["repeticiones"] if x.get("valid")]
    por_rep = {
        f"activacion_{g}_mv": [x["amplitud_mv"] for x in validas],
        f"inestabilidad_{g}": [x["cv"] for x in activas],
        f"eficiencia_{g}": [x.get("eficiencia") for x in activas],
        f"reaccion_{g}_s": [x["t_activacion_s"] for x in activas]
    }

    if r.get("cocontraccion") is not None:
        valores[f"cocontraccion_{g}"] = r["cocontraccion"]
        por_rep[f"cocontraccion_{g}"] = [
            x["antagonista_mv"] / x["amplitud_mv"]
            for x in activas
            if x.get("antagonista_mv") is not None and x["amplitud_mv"] > 0
        ]

    if not activacion_suficiente(r):
        for k in (f"cocontraccion_{g}", f"eficiencia_{g}"):
            valores.pop(k, None)
            por_rep.pop(k, None)

    valores = {k: v for k, v in valores.items() if v is not None}
    por_rep = {k: [x for x in v if x is not None] for k, v in por_rep.items()}
    return valores, por_rep


NOMBRE_CANAL = {"flexores": "flexores", "extensores": "extensores", "muneca": "muñeca"}
NOMBRE_GESTO = {"cerrar": "puño", "pinza": "pinza"}


def fuerza_maxima(calibracion):
    """Calibración de una sesión ({canal: {reposo_mv, mvc_mv}}) → (valores, avisos).

    La MVC en mV de cada músculo es su fuerza máxima de ese día: se compara consigo misma entre sesiones (no se
    divide nada entre ella). Si la señal salió débil, ese músculo no entra y queda el aviso.
    """
    valores, avisos = {}, []
    for canal, d in (calibracion or {}).items():
        if not isinstance(d, dict):
            continue
        mvc, reposo = d.get("mvc_mv"), d.get("reposo_mv")
        if not mvc:
            continue
        ok, aviso = calidad_canal(reposo, mvc, canal)
        if ok:
            valores[f"fuerza_maxima_{canal}"] = float(mvc)
        else:
            avisos.append(f"Fuerza máxima de {NOMBRE_CANAL.get(canal, canal)}: {aviso}")
    return valores, avisos


def avisos(resultado_emg):
    """Por qué un ejercicio no aportó EMG a la evolución (para mostrárselo al terapeuta)."""
    if not isinstance(resultado_emg, dict):
        return []
    if not resultado_emg.get("disponible"):
        motivo = resultado_emg.get("motivo")
        return [f"EMG: {motivo}"] if motivo and "por ahora" not in motivo else []
    r = resultado_emg.get("resumen") or {}
    if r.get("gesto") == "pinza" and r.get("canal") != "muneca":
        return ["EMG: sin electrodo de muñeca en esta sesión"]
    ok = r.get("calidad_ok")
    aviso = r.get("calidad_aviso")
    if ok is None:
        ok, aviso = calidad_canal(r.get("reposo_mv") if r.get("origen_reposo") == "calibracion" else None,
                                  r.get("mvc_mv"), r.get("canal"))
    gesto = NOMBRE_GESTO.get(r.get("gesto"), r.get("gesto"))
    if not ok:
        return [f"{gesto} ({NOMBRE_CANAL.get(r.get('canal'), r.get('canal'))}): {aviso}"]
    if not activacion_suficiente(r):
        veces = r.get("senal_veces_reposo")
        cuanto = f" ({veces:.1f} veces el reposo; hace falta {VECES_COCIENTE})" if veces is not None else ""
        cuales = "co-contracción ni movimiento por mV" if r.get("gesto") == "cerrar" else "movimiento por mV"
        return [f"{gesto.capitalize()}: activación baja{cuanto}, no se calculan {cuales}"]
    return []
