"""
MaKi · Índice de confiabilidad del ejercicio.

Mide qué tan seguro es que el paciente hizo el ejercicio que se le pidió, a partir del gesto
que reconoce el clasificador (gesture_classifier.py) en cada cuadro de la fase de ejecución.

Cada cuadro con la mano reconocida cae en una de tres categorías:

    objetivo     el gesto del ejercicio                               -> sin penalización
    preparacion  el gesto de inicio del ejercicio (si lo tiene):       -> penalización menor
                 probablemente el paciente no logra suficiente
                 movimiento para que se reconozca su intención
    otro         un gesto totalmente diferente:                        -> penalización mayor
                 probablemente se equivocó de ejercicio

    confiabilidad (%) = 100 × (objetivo + (1 − P_PREP) × preparacion + (1 − P_OTRO) × otro)
                              / (objetivo + preparacion + otro)

Los cuadros sin mano o con un gesto dudoso (score < 0.8) no entran en la cuenta: se informan
aparte, porque hablan de la calidad del seguimiento y no de qué ejercicio se hizo.
"""

# Gestos que reconoce el modelo: Open, Close, Pointer, Pinza, Pinza pinky
GESTOS_POR_EJERCICIO = {
    "finger_abduction": {"objetivo": {"Open"}, "preparacion": set()},
    "wrist_movement": {"objetivo": {"Open"}, "preparacion": set()},
    "full_fist": {"objetivo": {"Close"}, "preparacion": {"Open"}},
    "pinch_index": {"objetivo": {"Pinza"}, "preparacion": {"Open"}},
}

PENALIZACION_PREPARACION = 0.5   # un cuadro en preparación vale la mitad
PENALIZACION_OTRO = 1.0          # un cuadro con otro gesto no vale nada

MIN_CUADROS = 10                 # con menos cuadros reconocidos no se calcula el índice

# Niveles para mostrar en la app
NIVEL_ALTO = 80
NIVEL_MEDIO = 50

# Avisos
AVISO_OTRO_PCT = 30              # % de cuadros con otro gesto: posible ejercicio equivocado
AVISO_PREPARACION_PCT = 50       # % de cuadros en preparación: movimiento insuficiente

# Ventana de análisis: solo cuentan los segundos centrales de la ejecución, para dar tiempo
# al paciente a llegar a la posición (inicio) y no contar el regreso (final).
# Con una ejecución de 5 s se descartan 0.5 s al inicio y 0.5 s al final.
VENTANA_CENTRAL_S = 4.0


def contadores_vacios():
    return {
        "frames_total": 0,
        "frames_no_hand": 0,
        "frames_unknown": 0,
        "frames_target": 0,
        "frames_preparation": 0,
        "frames_other": 0,
        "gestures": {},          # cuántas veces se vio cada gesto, para revisar después
    }


def categoria_gesto(ejercicio, gesto):
    """'target', 'preparation', 'other' o 'unknown' (gesto None)."""
    if gesto is None:
        return "unknown"
    gestos = GESTOS_POR_EJERCICIO.get(ejercicio)
    if gestos is None:
        return "unknown"
    if gesto in gestos["objetivo"]:
        return "target"
    if gesto in gestos["preparacion"]:
        return "preparation"
    return "other"


def registrar_cuadro(contadores, ejercicio, gesto, mano_detectada):
    contadores["frames_total"] += 1
    if not mano_detectada:
        contadores["frames_no_hand"] += 1
        return
    if gesto is not None:
        contadores["gestures"][gesto] = contadores["gestures"].get(gesto, 0) + 1
    categoria = categoria_gesto(ejercicio, gesto)
    clave = {
        "target": "frames_target",
        "preparation": "frames_preparation",
        "other": "frames_other",
        "unknown": "frames_unknown",
    }[categoria]
    contadores[clave] += 1


def ventana_central(duracion, ancho=VENTANA_CENTRAL_S):
    """
    (inicio, fin) en segundos de la ventana centrada de `ancho` segundos dentro de una
    ejecución de `duracion` segundos. Si la ejecución dura menos que la ventana, se usa entera.
    """
    margen = max(0.0, (duracion - ancho) / 2)
    return margen, duracion - margen


def registrar_ventana_central(contadores, ejercicio, cuadros, duracion):
    """
    Registra en `contadores` solo los cuadros dentro de la ventana central.
    `cuadros` es una lista de (tiempo_s, gesto, mano_detectada), con el tiempo medido
    desde el inicio de la ejecución. Devuelve (inicio, fin, cuadros_descartados).
    """
    inicio, fin = ventana_central(duracion)
    descartados = 0
    for tiempo, gesto, mano in cuadros:
        if inicio <= tiempo <= fin:
            registrar_cuadro(contadores, ejercicio, gesto, mano)
        else:
            descartados += 1
    return inicio, fin, descartados


def _nivel(pct):
    if pct is None:
        return "sin_datos"
    if pct >= NIVEL_ALTO:
        return "alta"
    if pct >= NIVEL_MEDIO:
        return "media"
    return "baja"


def calcular_confiabilidad(contadores, ejercicio=None):
    """Índice de una repetición (o de la sesión, si los contadores están sumados)."""
    objetivo = contadores["frames_target"]
    prep = contadores["frames_preparation"]
    otro = contadores["frames_other"]
    reconocidos = objetivo + prep + otro
    total = contadores["frames_total"]

    resultado = {
        "frames_total": total,
        "frames_recognized": reconocidos,
        "frames_target": objetivo,
        "frames_preparation": prep,
        "frames_other": otro,
        "frames_unknown": contadores["frames_unknown"],
        "frames_no_hand": contadores["frames_no_hand"],
        "gestures": dict(contadores["gestures"]),
        "recognized_pct": round(reconocidos / total * 100, 2) if total else 0.0,
        "target_pct": None,
        "preparation_pct": None,
        "other_pct": None,
        "reliability_pct": None,
        "level": "sin_datos",
        "warnings": [],
    }

    if ejercicio is not None and ejercicio not in GESTOS_POR_EJERCICIO:
        resultado["warnings"].append("ejercicio_sin_gestos_definidos")
        return resultado

    if reconocidos < MIN_CUADROS:
        resultado["warnings"].append("pocos_cuadros_reconocidos")
        return resultado

    puntos = objetivo + (1 - PENALIZACION_PREPARACION) * prep + (1 - PENALIZACION_OTRO) * otro
    pct = puntos / reconocidos * 100

    resultado["target_pct"] = round(objetivo / reconocidos * 100, 2)
    resultado["preparation_pct"] = round(prep / reconocidos * 100, 2)
    resultado["other_pct"] = round(otro / reconocidos * 100, 2)
    resultado["reliability_pct"] = round(pct, 2)
    resultado["level"] = _nivel(pct)

    if resultado["other_pct"] >= AVISO_OTRO_PCT:
        resultado["warnings"].append("posible_ejercicio_equivocado")
    if resultado["preparation_pct"] >= AVISO_PREPARACION_PCT:
        resultado["warnings"].append("movimiento_insuficiente")

    return resultado


def calcular_confiabilidad_sesion(contadores_reps, ejercicio=None):
    """
    Índice de la sesión: suma los cuadros de todas las repeticiones (las repeticiones
    largas pesan más) y además informa el índice de cada una.
    """
    suma = contadores_vacios()
    por_rep = []
    for numero, contadores in contadores_reps:
        for clave in suma:
            if clave == "gestures":
                for gesto, n in contadores["gestures"].items():
                    suma["gestures"][gesto] = suma["gestures"].get(gesto, 0) + n
            else:
                suma[clave] += contadores[clave]
        rep = calcular_confiabilidad(contadores, ejercicio)
        por_rep.append({"number": numero, "reliability_pct": rep["reliability_pct"], "level": rep["level"]})

    resultado = calcular_confiabilidad(suma, ejercicio)
    resultado["by_repetition"] = por_rep
    resultado["weights"] = {
        "preparation_penalty": PENALIZACION_PREPARACION,
        "other_penalty": PENALIZACION_OTRO,
    }
    return resultado
