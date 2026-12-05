"""MaKi · Prueba rápida del reconocimiento de gestos con la webcam (sin la app ni el servidor).

Uso, desde mediapipe_firsttri y con el venv activado:   python probar_gestos.py   [número de cámara, 0 por defecto]
Muestra el gesto y su probabilidad, con la imagen espejada (como se entrenó) y sin espejar.
Por debajo de 0.80 el servidor lo cuenta como "desconocido". Salir con q.
"""
import sys
import time

import cv2
import numpy as np

from gesture_classifier import ESPEJAR, GestureClassifier, preprocesar_landmarks
from hand_tracking import HandTracker


def probabilidades(clf, landmarks, forma, espejar):
    alto, ancho = forma[0], forma[1]
    vector = preprocesar_landmarks(landmarks, ancho, alto, espejar)
    clf.interprete.set_tensor(clf.entrada, np.array([vector], dtype=np.float32))
    clf.interprete.invoke()
    scores = np.squeeze(clf.interprete.get_tensor(clf.salida))
    i = int(np.argmax(scores))
    return clf.etiquetas[i] if i < len(clf.etiquetas) else "?", float(scores[i])


clf = GestureClassifier()
if not clf.disponible:
    print("\nNo hay intérprete de TFLite en este Python:", sys.executable)
    print("Instálalo en ESTE entorno:  python -m pip install ai-edge-litert")
    sys.exit(1)

tracker = HandTracker("hand_landmarker.task")
cap = cv2.VideoCapture(int(sys.argv[1]) if len(sys.argv) > 1 else 0)
inicio, ts = time.perf_counter(), 0

while True:
    ok, frame = cap.read()
    if not ok:
        print("La cámara no entrega imagen")
        break

    ts = max(int((time.perf_counter() - inicio) * 1000), ts + 1)
    display, _, _, landmarks, _ = tracker.process(frame, ts)

    if landmarks:
        for fila, espejar in enumerate((ESPEJAR, not ESPEJAR)):
            gesto, p = probabilidades(clf, landmarks, frame.shape, espejar)
            texto = f"{'espejado' if espejar else 'sin espejar'}: {gesto} {p:.2f}" + ("" if p >= 0.8 else " (dudoso)")
            color = (0, 200, 0) if p >= 0.8 else (0, 0, 255)
            cv2.putText(display, texto, (20, 70 + 30 * fila), cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 2)

    cv2.imshow("MaKi - prueba de gestos", display)
    if cv2.waitKey(1) & 0xFF == ord("q"):
        break

cap.release()
cv2.destroyAllWindows()
tracker.close() if hasattr(tracker, "close") else None
