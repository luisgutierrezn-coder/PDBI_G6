"""MaKi · Compara una sesión con la línea base del propio paciente.

progreso = (hoy − línea base) / variación normal entre días
Solo se reporta cambio si supera ese margen: lo demás no se distingue de un día cualquiera.
"""
import json
import os

import numpy as np

REFERENCIA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "referencia_normal.json")


def cargar_referencia(ruta=REFERENCIA):
    with open(ruta, encoding="utf-8") as f:
        return json.load(f)


def evaluar(sesiones_base, hoy, referencia):
    """sesiones_base: lista de indicadores (1 o más sesiones) · hoy: indicadores de hoy.

    Con más sesiones de línea base, el promedio es más firme y el margen se achica.
    """
    n = len(sesiones_base)
    resultado = {}
    for nombre, ref in referencia["indicadores"].items():
        base = np.array([s[nombre] for s in sesiones_base], dtype=float)
        valor = hoy.get(nombre, np.nan)
        if ref["log"]:
            base, valor = np.log(base), np.log(valor)
        base = base[~np.isnan(base)]
        if base.size == 0 or np.isnan(valor):
            resultado[nombre] = {"estado": "sin datos"}
            continue
        margen = referencia["z"] * ref["sem"] * np.sqrt(1 + 1 / base.size)
        diferencia = float(valor - base.mean())
        z = diferencia / (margen / referencia["z"])
        if abs(diferencia) <= margen:
            estado = "sin cambio claro"
        else:
            estado = "mejora" if diferencia * ref["sentido"] > 0 else "retroceso"
        cambio = 100 * (np.exp(diferencia) - 1) if ref["log"] else diferencia
        resultado[nombre] = {"estado": estado, "z": round(z, 2), "cambio": round(float(cambio), 1), "sesiones_base": n}
    return resultado
