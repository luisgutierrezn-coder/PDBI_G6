"""
MaKi · Clasificador de gestos de la mano.

Usa el modelo entrenado en Hand_gesture_recognition_file (keypoint_classifier.tflite)
sobre los 21 landmarks que ya calcula HandTracker. No vuelve a correr MediaPipe.

Gestos del modelo (keypoint_classifier_label.csv): Open, Close, Pointer, Pinza, Pinza pinky.
Si la probabilidad más alta es menor que SCORE_MINIMO, el cuadro se marca como desconocido (None).

Necesita un intérprete de TFLite. Se prueba, en este orden:
    ai-edge-litert  (pip install ai-edge-litert)   <- el más liviano
    tflite-runtime  (pip install tflite-runtime)
    tensorflow      (pip install tensorflow)
Si no hay ninguno, el clasificador queda desactivado y la sesión funciona igual,
solo que sin índice de confiabilidad.
"""

import copy
import csv
import itertools
import os

import numpy as np

CARPETA_MODELO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "models", "gestos")
RUTA_MODELO = os.path.join(CARPETA_MODELO, "keypoint_classifier.tflite")
RUTA_ETIQUETAS = os.path.join(CARPETA_MODELO, "keypoint_classifier_label.csv")

# Igual que en el app.py original: por debajo de esto el gesto es "desconocido"
SCORE_MINIMO = 0.8

# El modelo se entrenó con la imagen de la webcam espejada (cv.flip(image, 1) en app.py).
# Para que los landmarks se parezcan a los del entrenamiento, se espeja la coordenada x.
# Si con la cámara ESP los gestos salen peor, probar con False.
ESPEJAR = True


def _cargar_interprete(ruta_modelo):
    try:
        from ai_edge_litert.interpreter import Interpreter
        return Interpreter(model_path=ruta_modelo), "ai-edge-litert"
    except ImportError:
        pass
    try:
        from tflite_runtime.interpreter import Interpreter
        return Interpreter(model_path=ruta_modelo), "tflite-runtime"
    except ImportError:
        pass
    import tensorflow as tf  # si tampoco está, el ImportError lo maneja GestureClassifier
    return tf.lite.Interpreter(model_path=ruta_modelo), "tensorflow"


def preprocesar_landmarks(landmarks, ancho, alto, espejar=ESPEJAR):
    """
    Convierte los landmarks de HandTracker (lista de 21 dicts con x, y normalizados)
    al vector de 42 valores que espera el modelo, igual que calc_landmark_list +
    pre_process_landmark del app.py original.
    """
    puntos = []
    for punto in landmarks:
        x = 1.0 - punto["x"] if espejar else punto["x"]
        y = punto["y"]
        px = min(int(x * ancho), ancho - 1)
        py = min(int(y * alto), alto - 1)
        puntos.append([px, py])

    # Coordenadas relativas a la muñeca (landmark 0)
    relativos = copy.deepcopy(puntos)
    base_x, base_y = relativos[0]
    for p in relativos:
        p[0] -= base_x
        p[1] -= base_y

    plano = list(itertools.chain.from_iterable(relativos))
    maximo = max(map(abs, plano)) or 1
    return [v / maximo for v in plano]


class GestureClassifier:

    def __init__(self, ruta_modelo=RUTA_MODELO, ruta_etiquetas=RUTA_ETIQUETAS, score_minimo=SCORE_MINIMO):
        self.score_minimo = score_minimo
        self.disponible = False
        self.motivo = None
        self.etiquetas = []

        try:
            with open(ruta_etiquetas, encoding="utf-8-sig") as f:
                self.etiquetas = [fila[0].strip() for fila in csv.reader(f) if fila]

            self.interprete, self.motor = _cargar_interprete(ruta_modelo)
            self.interprete.allocate_tensors()
            self.entrada = self.interprete.get_input_details()[0]["index"]
            self.salida = self.interprete.get_output_details()[0]["index"]
            self.disponible = True
            print(f"Clasificador de gestos listo ({self.motor}): {', '.join(self.etiquetas)}")

        except ImportError:
            self.motivo = "Falta un intérprete TFLite (pip install ai-edge-litert o tensorflow)"
            print("Clasificador de gestos desactivado:", self.motivo)
        except Exception as error:
            self.motivo = str(error)
            print("Clasificador de gestos desactivado:", error)

    def clasificar(self, landmarks, forma_frame):
        """
        landmarks: lista de 21 dicts de HandTracker (o None si no hay mano)
        forma_frame: frame.shape (alto, ancho, canales)
        Devuelve (etiqueta, score). etiqueta es None si no hay mano, el gesto es dudoso
        o el clasificador no está disponible.
        """
        if not self.disponible or not landmarks or len(landmarks) != 21:
            return None, 0.0

        alto, ancho = forma_frame[0], forma_frame[1]
        vector = preprocesar_landmarks(landmarks, ancho, alto)

        self.interprete.set_tensor(self.entrada, np.array([vector], dtype=np.float32))
        self.interprete.invoke()
        scores = np.squeeze(self.interprete.get_tensor(self.salida))

        indice = int(np.argmax(scores))
        score = float(scores[indice])
        if score < self.score_minimo or indice >= len(self.etiquetas):
            return None, score
        return self.etiquetas[indice], score
