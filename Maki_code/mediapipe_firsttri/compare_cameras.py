"""MaKi · Resumen de un registro de cámaras (camera_logger.py).

Uso:  python compare_cameras.py                  (el registro más reciente)
      python compare_cameras.py <archivo.csv>

Por fase (posicionamiento y ejecución) muestra:
  - cada cámara: en qué % de cuadros vio la mano y cuánto giraba la palma (0° = de frente, 90° = de costado)
  - de qué cámara salieron las métricas y en qué % de cuadros no hubo dato
  - las dos cámaras en el mismo cuadro: cuánto difieren ("cam2-cam1"). Es el sesgo que se le resta a la
    secundaria (con el signo cambiado si la principal es la Cámara 2). La corrección sirve si es parecido en el
    posicionamiento y en la ejecución y su desviación es baja.
"""
import csv
import glob
import os
import sys
from statistics import mean, pstdev

from camera_logger import CARPETA, DEDOS

MEDIDAS = list(DEDOS) + ["pip", "pinza", "apertura"]


def numero(texto):
    try:
        return float(texto)
    except (TypeError, ValueError):
        return None


def resumen_camaras(filas):
    for camara in ("camera_1", "camera_2"):
        propias = [f for f in filas if f["fila"] == camara]
        if not propias:
            continue
        con_mano = [f for f in propias if f["mano"] == "1"]
        giro = [v for v in (numero(f["orientacion_palma_deg"]) for f in con_mano) if v is not None]
        print(
            f"  {camara}: {len(propias)} cuadros · mano en {len(con_mano) / len(propias) * 100:.0f} %"
            + (f" · giro de la palma medio {mean(giro):.0f}°" if giro else "")
        )


def resumen_metricas(filas):
    metricas = [f for f in filas if f["fila"] == "metricas"]
    if not metricas:
        return
    partes = []
    for fuente in ("camera_1", "camera_2"):
        n = sum(1 for f in metricas if f["fuente"] == fuente)
        if n:
            partes.append(f"{fuente} {n / len(metricas) * 100:.0f} %")
    sin_dato = sum(1 for f in metricas if f["mano"] != "1")
    partes.append(f"sin dato {sin_dato / len(metricas) * 100:.0f} %")
    print("  Métricas desde: " + " · ".join(partes))


def comparar(filas):
    por_cuadro = {}
    for f in filas:
        if f["fila"] in ("camera_1", "camera_2") and f["mano"] == "1":
            por_cuadro.setdefault(f["cuadro"], {})[f["fila"]] = f

    pares = [c for c in por_cuadro.values() if "camera_1" in c and "camera_2" in c]
    if not pares:
        return

    print(f"  Cuadros con la mano en ambas cámaras: {len(pares)}")
    print(f"  {'medida':<10}{'n':>6}{'|dif|':>9}{'cam2-cam1':>11}{'desv':>9}")

    for medida in MEDIDAS:
        d = []
        for par in pares:
            a, b = numero(par["camera_1"][medida]), numero(par["camera_2"][medida])
            if a is not None and b is not None:
                d.append(b - a)
        if d:
            print(f"  {medida:<10}{len(d):>6}{mean(map(abs, d)):>9.3f}{mean(d):>11.3f}{pstdev(d):>9.3f}")


def main():
    if len(sys.argv) > 1:
        ruta = sys.argv[1]
    else:
        registros = sorted(glob.glob(os.path.join(CARPETA, "*.csv")))
        if not registros:
            print("No hay registros en", CARPETA)
            return
        ruta = registros[-1]

    with open(ruta, encoding="utf-8") as f:
        filas = list(csv.DictReader(f))

    print("Registro:", ruta)
    print("(ángulos en °, pinza y apertura en anchos de palma)")

    for fase in ("posicionamiento", "ejecucion"):
        de_fase = [f for f in filas if f["fase"] == fase]
        if not de_fase:
            continue
        print(f"\n=== {fase.upper()} ===")
        resumen_camaras(de_fase)
        resumen_metricas(de_fase)
        comparar(de_fase)


if __name__ == "__main__":
    main()
