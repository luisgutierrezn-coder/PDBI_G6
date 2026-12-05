"""MaKi · Evolución de lo que mide la cámara frente a la línea base del paciente (datos para el terapeuta).

La misma lógica que emg_progreso.py:
  - valor de la sesión: el resumen del ejercicio (si hay varias tomas, su mediana) · línea base: sesiones 1 a 3
  - franja = línea base ± 1.96 × σ × √(1 + 1/n) · el estado solo dice dentro / por encima / por debajo de la
    franja y cuántas sesiones seguidas lleva fuera: no dice "mejora" ni "retroceso" (eso lo decide el terapeuta)
  - σ = el mayor entre: la variación entre sus repeticiones, la variación entre sus sesiones de base y un
    PISO PROVISIONAL. Cuando referencia_maki.json trae la variación entre días medida con MaKi en sanos
    (calcular_referencia_maki.py), esa reemplaza al piso.
    Pisos: primero salieron a ojo de 2 pruebas con una webcam (2026-11-20: 5° en ángulos, 10–15 % en
    distancias). El 2026-11-27 se ajustaron con 5 sesiones de un voluntario sano (cámara de la S3, todas el mismo día):
    piso = 1.5 × su variación entre sesiones (sin la primera de cada ejercicio, que fue práctica), moviéndose a lo
    más al doble o a la mitad del anterior, porque es 1 persona y 1 día. Su variación entre sesiones fue:
    cierre 6.7°, recorrido de la pinza 23 %, brusquedad 21 %, compensación 0.2°. Separación y muñeca no se
    midieron: siguen igual.
"sentido" en INDICADORES solo documenta qué dirección suele ser favorable; no se usa para calificar.
Los ángulos ya se calculan en 3D (hand_tracking.py); con 2D dependían de cómo se pusiera la mano.
"""
import numpy as np

from .emg_progreso import cambio_texto, cargar_referencia_maki, estado_neutro, origen_maki

SESIONES_BASE = 3
Z = 1.96

AYUDA = {
    "cierre_dedos_deg": "Cuánto se doblan los dedos al cerrar, frente a su posición inicial (3D).",
    "excursion_pinza": "Cuánto se acercan pulgar e índice, en anchos de palma.",
    "brusquedad_pinza": "Más bajo = movimiento más suave.",
    "compensacion_pinza_deg": "Cuánto se mueven sin querer los otros dedos durante la pinza.",
    "separacion_dedos": "Cuánto se separan los dedos, en anchos de palma.",
    "rango_muneca_deg": "Rango de la muñeca medido en el plano de la imagen.",
}

# resumen = clave en result["summary"] · rep = clave en cada repetición · piso = σ mínimo provisional
INDICADORES = {
    "cierre_dedos_deg": {"ejercicio": "full_fist", "resumen": "mean_flexion_excursion_deg",
                         "rep": "mean_flexion_excursion_deg", "nombre": "Cierre de los dedos (puño)",
                         "unidad": "°", "log": False, "sentido": 1, "piso": 10.0},
    "excursion_pinza": {"ejercicio": "pinch_index", "resumen": "mean_excursion", "rep": "pinch_excursion",
                        "nombre": "Recorrido de la pinza", "unidad": "× ancho de la palma", "log": True,
                        "sentido": 1, "piso": 0.20},
    "brusquedad_pinza": {"ejercicio": "pinch_index", "resumen": "mean_normalized_jerk", "rep": "normalized_jerk",
                         "nombre": "Brusquedad de la pinza (jerk)", "unidad": "", "log": True, "sentido": -1,
                         "piso": 0.30},
    "compensacion_pinza_deg": {"ejercicio": "pinch_index", "resumen": "mean_compensatory_movement_deg",
                               "rep": "compensatory_movement_deg", "nombre": "Movimiento de los otros dedos en la pinza",
                               "unidad": "°", "log": False, "sentido": -1, "piso": 2.5},
    "separacion_dedos": {"ejercicio": "finger_abduction", "resumen": "mean_global_opening_excursion",
                         "rep": "global_opening_excursion", "nombre": "Separación de los dedos",
                         "unidad": "× ancho de la palma", "log": True, "sentido": 1, "piso": 0.10},
    "rango_muneca_deg": {"ejercicio": "wrist_movement", "resumen": "mean_projected_rom_deg",
                         "rep": "projected_rom_deg", "nombre": "Rango de la muñeca", "unidad": "°", "log": False,
                         "sentido": 1, "piso": 5.0},
}


def _num(x):
    return float(x) if isinstance(x, (int, float)) and np.isfinite(x) else None


def valores_sesion(ejercicios):
    """ejercicios: lista de resultados guardados de una sesión ({exercise, summary, repetitions})."""
    valores, reps = {}, {}
    for clave, ind in INDICADORES.items():
        tomas, por_rep = [], []
        for r in ejercicios:
            if not isinstance(r, dict) or r.get("exercise") != ind["ejercicio"]:
                continue
            v = _num((r.get("summary") or {}).get(ind["resumen"]))
            if v is not None and (v > 0 or not ind["log"]):
                tomas.append(v)
            por_rep += [x for x in (_num(rep.get(ind["rep"])) for rep in r.get("repetitions") or []
                                    if isinstance(rep, dict) and rep.get("valid", True))
                        if x is not None and (x > 0 or not ind["log"])]
        if tomas:
            valores[clave] = float(np.median(tomas))
        if por_rep:
            reps[clave] = por_rep
    return valores, reps


def evolucion(sesiones, referencia_maki=None):
    """sesiones: de la más antigua a la más nueva; cada una, la lista de resultados de sus ejercicios."""
    maki = cargar_referencia_maki() if referencia_maki is None else referencia_maki
    datos = [valores_sesion(s or []) for s in sesiones]
    salida = {"indicadores": {}}

    for clave, ind in INDICADORES.items():
        ida = np.log if ind["log"] else (lambda x: x)
        vuelta = np.exp if ind["log"] else (lambda x: x)
        serie = [v.get(clave) for v, _ in datos]
        puntos = [(i, x) for i, x in enumerate(serie) if x is not None]
        if not puntos:
            continue
        fila = {"nombre": ind["nombre"], "unidad": ind["unidad"], "ayuda": AYUDA.get(clave, ""), "serie": serie}
        en_base = [float(ida(x)) for _, x in puntos[:SESIONES_BASE]]
        if len(puntos) <= SESIONES_BASE:
            fila["estado"] = "armando línea base"
            salida["indicadores"][clave] = fila
            continue

        # ruido: entre repeticiones (dentro de cada sesión), entre sesiones de la base, y el piso provisional
        propio = [(np.var([ida(x) for x in r[clave]], ddof=1), len(r[clave]) - 1)
                  for _, r in datos if len(r.get(clave, [])) >= 2]
        sigma_reps = float(np.sqrt(sum(a * b for a, b in propio) / sum(b for _, b in propio))) if propio else 0.0
        sigma_base = float(np.std(en_base, ddof=1)) if len(en_base) >= 2 else 0.0
        candidatos = {"variación entre sus repeticiones": sigma_reps,
                      "variación entre sus sesiones de base": sigma_base}
        if clave in maki:
            candidatos[origen_maki(maki[clave])] = float(maki[clave]["sigma_usado"])
        else:
            candidatos["piso provisional (falta medirlo entre días)"] = ind["piso"]
        origen, sigma = max(candidatos.items(), key=lambda kv: kv[1])

        linea = float(np.mean(en_base))
        margen = Z * sigma * np.sqrt(1 + 1 / len(en_base))
        fila.update(linea_base=float(vuelta(linea)), margen_origen=origen,
                    franja=[float(vuelta(linea - margen)), float(vuelta(linea + margen))])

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
