"""MaKi · Calcula cuánto varía cada indicador entre días en personas sin cambio real.

Entra: la tabla de grabmyo.py. Sale: referencia_normal.json, que usa progreso.py.
En GrabMyo nadie mejora, así que lo que cambia entre los días 1, 8 y 29 es variación normal.

Uso: python construir_referencia.py
"""
import json
import os
from datetime import date

import numpy as np
import pandas as pd

import grabmyo
import metricas as m

SALIDA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "referencia_normal.json")
Z = 1.96
# GrabMyo no marca cuándo empieza cada gesto: su tiempo de activación no es confiable
SIN_REFERENCIA = {"activacion_cerrar_s"}


def en_escala(valores, indicador):
    return np.log(valores) if m.INDICADORES[indicador]["log"] else valores


def error_tipico(matriz):
    """SEM: desviación dentro de cada persona, promediada como varianza."""
    return float(np.sqrt(np.nanmean(np.nanvar(matriz, axis=1, ddof=1))))


def icc(matriz):
    """ICC(1,1): 1 = las personas se distinguen bien · 0 = domina la variación entre días."""
    completas = matriz[~np.isnan(matriz).any(axis=1)]
    n, k = completas.shape
    media = completas.mean(axis=1)
    msb = k * media.var(ddof=1)
    msw = ((completas - media[:, None]) ** 2).sum() / (n * (k - 1))
    return float((msb - msw) / (msb + (k - 1) * msw))


def cobertura(matriz):
    """Deja a cada persona fuera y mira cuántos de sus pares de días caen dentro del margen."""
    dentro, total = 0, 0
    for i in range(len(matriz)):
        mdc = Z * np.sqrt(2) * error_tipico(np.delete(matriz, i, axis=0))
        fila = matriz[i][~np.isnan(matriz[i])]
        for a in range(len(fila)):
            for b in range(a + 1, len(fila)):
                total += 1
                dentro += abs(fila[a] - fila[b]) <= mdc
    return float(dentro / total)


def resumen(tabla, indicador):
    ancha = tabla.pivot(index="persona", columns="sesion", values=indicador)
    matriz = en_escala(ancha.to_numpy(dtype=float), indicador)
    matriz = matriz[(~np.isnan(matriz)).sum(axis=1) >= 2]
    sem = error_tipico(matriz)
    mdc = Z * np.sqrt(2) * sem
    r = {"personas": len(matriz), "log": m.INDICADORES[indicador]["log"], "sentido": m.INDICADORES[indicador]["sentido"],
         "sem": sem, "mdc95": mdc, "icc": icc(matriz), "cobertura": cobertura(matriz)}
    if r["log"]:
        r["sube_minimo_pct"] = 100 * (np.exp(mdc) - 1)
        r["baja_minimo_pct"] = 100 * (1 - np.exp(-mdc))
    return r


if __name__ == "__main__":
    df = pd.read_parquet(grabmyo.CACHE)
    tabla = grabmyo.indicadores_todos(df)
    ref = {"fuente": "GrabMyo 1.1.0 (sanos, días 1, 8 y 29)", "fecha": str(date.today()),
           "personas": int(tabla.persona.nunique()), "z": Z,
           "reps_elegir": list(grabmyo.REPS_ELEGIR), "separacion_min": grabmyo.SEPARACION_MIN,
           "indicadores": {i: resumen(tabla, i) for i in m.INDICADORES if i not in SIN_REFERENCIA}}
    with open(SALIDA, "w", encoding="utf-8") as f:
        json.dump(ref, f, indent=2, ensure_ascii=False)
    filas = pd.DataFrame(ref["indicadores"]).T
    print(filas[["personas", "icc", "cobertura", "sube_minimo_pct", "baja_minimo_pct"]].to_string())
