"""MaKi · Registro de lo que mide cada cámara en una sesión, para revisar las dos cámaras después.

Un CSV por sesión en camera_logs/<fecha>_<ejercicio>.csv con, en cada cuadro:
  - una fila por cámara (camera_1, camera_2): lo que midió esa cámara, sin corregir
  - una fila "metricas": lo que se usó para las métricas y de qué cámara salió (con el sesgo ya restado)
Las filas con el mismo "cuadro" son de la misma vuelta del bucle.
Para resumirlo: python compare_cameras.py
"""
import csv
import os
import time

CARPETA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "camera_logs")
DEDOS = ("thumb", "index", "middle", "ring", "pinky")
COLUMNAS = (
    ["cuadro", "t_s", "fase", "rep", "fila", "fuente", "mano", "orientacion_palma_deg"]
    + list(DEDOS)
    + ["pip", "pinza", "apertura", "muneca_2d"]
)


class CameraLogger:

    def __init__(self, exercise):
        os.makedirs(CARPETA, exist_ok=True)
        self.ruta = os.path.join(CARPETA, f"{time.strftime('%Y%m%d_%H%M%S')}_{exercise}.csv")
        self.archivo = open(self.ruta, "w", newline="", encoding="utf-8")
        self.escritor = csv.writer(self.archivo)
        self.escritor.writerow(COLUMNAS)
        self.inicio = time.perf_counter()
        self.fase = "posicionamiento"
        self.rep = None

    def marcar(self, fase, rep=None):
        self.fase = fase
        self.rep = rep

    def agregar(self, cuadro, fila, fuente, distances, pip, orientacion=None, muneca=None):
        """fila: "camera_1", "camera_2" o "metricas" · fuente: de qué cámara salen los datos (o None)."""
        d = distances or {}
        angulos = d.get("full_fist_angles") or {}

        valores = [
            cuadro,
            round(time.perf_counter() - self.inicio, 3),
            self.fase,
            self.rep,
            fila,
            fuente,
            int(distances is not None),
            orientacion
        ]
        valores += [angulos.get(dedo) for dedo in DEDOS]
        valores += [
            pip,
            (d.get("normalized") or {}).get("thumb_index"),
            (d.get("abduction") or {}).get("global_opening"),
            muneca
        ]

        self.escritor.writerow(["" if v is None else v for v in valores])

    def cerrar(self):
        if not self.archivo.closed:
            self.archivo.close()
            print("Registro de cámaras guardado en:", self.ruta)
