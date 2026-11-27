"""MaKi · Pasa GrabMyo al formato de nuestras sesiones.

Cada repetición se lleva a 1 kHz y pasa por la cadena del ESP32. Se calculan los 8 pares
del antebrazo y los 6 de la muñeca, y después se elige el par que haría de cada módulo.

Uso: python grabmyo.py                 (las 43 personas, ~30 min la primera vez)
     python grabmyo.py --personas 1 2  (solo esas)
"""
import argparse
import os
import re
from multiprocessing import Pool

import numpy as np
import pandas as pd
from scipy.signal import resample_poly

import metricas as m

CARPETA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "grabmyo-1.1.0",
                       "gesture-recognition-and-biometrics-electromyogram-grabmyo-1.1.0")
CACHE = os.path.join(os.environ.get("USERPROFILE", "."), "datos", "maki_cache", "grabmyo_metricas.parquet")

FS_ORIGEN = 2048
GESTOS = {"reposo": 17, "cerrar": 16, "abrir": 15, "pinza": 4}  # orden: reposo primero, da el umbral
REPETICIONES = range(1, 8)
SESIONES = (1, 2, 3)
PERSONAS = range(1, 44)

# Pares a lo largo del antebrazo: entre los anillos 1-2 y entre los anillos 3-4
PARES = {"antebrazo": [(f"F{i}", f"F{i + 8}") for i in range(1, 9)],
         "muneca": [(f"W{i}", f"W{i + 6}") for i in range(1, 7)]}
REPS_ELEGIR = (1, 2, 3)   # con estas se elige el par; con las demás se mide (si no, el valor sale inflado)
SEPARACION_MIN = 2        # pares de distancia alrededor del antebrazo entre flexores y extensores (2 = ~90°)


def leer_registro(ruta):
    """Lee un registro WFDB (formato 16) y devuelve (muestras × canales en mV, nombres)."""
    with open(ruta + ".hea") as f:
        lineas = f.read().strip().split("\n")
    _, canales, _, n = lineas[0].split()[:4]
    canales, n = int(canales), int(n)
    ganancia, base, nombres = [], [], []
    for linea in lineas[1:canales + 1]:
        partes = linea.split()
        g = re.match(r"([\d.\-e+]+)\((-?\d+)\)", partes[2])
        ganancia.append(float(g[1]))
        base.append(int(g[2]))
        nombres.append(partes[-1])
    crudo = np.fromfile(ruta + ".dat", dtype="<i2").reshape(n, canales).astype(float)
    return (crudo - np.array(base)) / np.array(ganancia), nombres


def a_pares_1khz(x, nombres):
    """Forma los pares, pasa a 1 kHz y escala como si saliera del SEN0240."""
    i = {n: j for j, n in enumerate(nombres)}
    filas = []
    for zona, pares in PARES.items():
        for num, (a, b) in enumerate(pares, 1):
            filas.append((zona, num, x[:, i[a]] - x[:, i[b]]))
    bipolar = np.stack([f[2] for f in filas], axis=1)
    remuestreado = resample_poly(bipolar, 125, 256, axis=0) * m.GANANCIA_SEN0240  # 1000/2048
    return [(zona, num, remuestreado[:, k]) for k, (zona, num, _) in enumerate(filas)]


def procesar_sesion(args):
    persona, sesion = args
    base = os.path.join(CARPETA, f"Session{sesion}", f"session{sesion}_participant{persona}")
    umbrales, filas = {}, []
    for gesto, num in GESTOS.items():
        for rep in REPETICIONES:
            ruta = os.path.join(base, f"session{sesion}_participant{persona}_gesture{num}_trial{rep}")
            x, nombres = leer_registro(ruta)
            for zona, par, senal in a_pares_1khz(x, nombres):
                _, lento = m.cadena_esp32(senal)
                if gesto == "reposo":
                    umbrales.setdefault((zona, par), []).append(m.umbral_reposo(lento))
                    umbral = None
                else:
                    umbral = float(np.median(umbrales[(zona, par)]))
                filas.append({"persona": persona, "sesion": sesion, "gesto": gesto, "repeticion": rep,
                              "zona": zona, "par": par, **m.metricas_repeticion(lento, umbral)})
    return filas


def elegir_pares(df):
    """Elige en una sesión el par de cada módulo, como al palpar el músculo con el gesto.

    Extensores = el que más sube al abrir · flexores = el que más sube al cerrar, en otro
    lado del antebrazo (nuestros módulos no van juntos) · muñeca = el que más sube con la
    pinza. Es por señal, no por anatomía: en GrabMyo no se sabe qué músculo queda bajo
    cada electrodo.
    """
    def mejor(gesto, zona, excluir=()):
        d = df[(df.gesto == gesto) & (df.zona == zona) & df.repeticion.isin(REPS_ELEGIR) & ~df.par.isin(excluir)]
        return int(d.groupby("par").amplitud.median().idxmax())

    extensores = mejor("abrir", "antebrazo")
    cerca = [p for p in range(1, 9) if min(abs(p - extensores), 8 - abs(p - extensores)) < SEPARACION_MIN]
    flexores = mejor("cerrar", "antebrazo", cerca)
    muneca = mejor("pinza", "muneca")
    return {"flexores": ("antebrazo", flexores), "extensores": ("antebrazo", extensores), "muneca": ("muneca", muneca)}


def tabla_sesion(df):
    """Una persona y sesión de GrabMyo → tabla en la convención de metricas.py."""
    partes = []
    for canal, (zona, par) in elegir_pares(df).items():
        d = df[(df.zona == zona) & (df.par == par) & ~df.repeticion.isin(REPS_ELEGIR)].copy()
        d["canal"] = canal
        partes.append(d)
    return pd.concat(partes, ignore_index=True)


def indicadores_todos(df):
    """Una fila de indicadores por persona y sesión."""
    filas = []
    for (persona, sesion), d in df.groupby(["persona", "sesion"]):
        filas.append({"persona": persona, "sesion": sesion, **m.indicadores_sesion(tabla_sesion(d))})
    return pd.DataFrame(filas)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--personas", type=int, nargs="*", default=list(PERSONAS))
    ap.add_argument("--procesos", type=int, default=4)
    ap.add_argument("--salida", default=CACHE)
    op = ap.parse_args()
    tareas = [(p, s) for p in op.personas for s in SESIONES]
    filas = []
    with Pool(op.procesos) as pool:
        for n, r in enumerate(pool.imap_unordered(procesar_sesion, tareas), 1):
            filas.extend(r)
            print(f"{n} de {len(tareas)} sesiones", flush=True)
    os.makedirs(os.path.dirname(op.salida), exist_ok=True)
    pd.DataFrame(filas).to_parquet(op.salida)
    print("guardado en", op.salida)
