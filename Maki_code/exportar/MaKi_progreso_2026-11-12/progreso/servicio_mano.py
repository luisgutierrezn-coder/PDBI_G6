"""MaKi · Servicio local de la mano: cámara → MediaPipe → ángulos de los dedos.

La app MaKi lo abre sola al elegir "Laptop + ángulos". Muestra el video con la mano dibujada
(http://127.0.0.1:8765/stream) y lee los ángulos (http://127.0.0.1:8765/angulos), que guarda con cada toma.
La fuente puede ser la cámara de la laptop (0) o el video del ESP32-S3-CAM (http://IP/stream): el análisis
es el mismo. Solo escucha en la propia laptop (127.0.0.1).

    python servicio_mano.py                          (cámara 0 de la laptop)
    python servicio_mano.py --fuente 1
    python servicio_mano.py --fuente http://192.168.1.50/stream
    python servicio_mano.py --probar foto.jpg        (una imagen: imprime los ángulos y sale)

Ángulos de flexión en grados (0 = dedo recto), con los puntos 3D de MediaPipe ("world landmarks", en metros):
MCP (nudillo), PIP (articulación del medio) y DIP (la de la punta); en el pulgar MCP e IP.
La muñeca no sale: MediaPipe Hands no ve el antebrazo (haría falta el modelo de cuerpo).
Modelo: hand_landmarker.task de Google (MediaPipe Tasks), en %USERPROFILE%\\datos\\modelos.
"""
import argparse
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np

PUERTO = 8765
MODELO = os.path.join(os.environ.get("USERPROFILE", "."), "datos", "modelos", "hand_landmarker.task")
URL_MODELO = ("https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/"
              "float16/latest/hand_landmarker.task")

# Puntos de MediaPipe: 0 muñeca · pulgar 1-4 · índice 5-8 · medio 9-12 · anular 13-16 · meñique 17-20
DEDOS = {"pulgar": (1, 2, 3, 4), "indice": (5, 6, 7, 8), "medio": (9, 10, 11, 12),
         "anular": (13, 14, 15, 16), "menique": (17, 18, 19, 20)}
PUÑO_COMPLETO = 90 + 100        # MCP + PIP de un dedo en un puño cerrado, aproximado (por confirmar)
CONEXIONES = [(0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8), (5, 9), (9, 10), (10, 11),
              (11, 12), (9, 13), (13, 14), (14, 15), (15, 16), (13, 17), (0, 17), (17, 18), (18, 19), (19, 20)]


def flexion(a, b, c):
    """Grados que se dobla la articulación b entre los segmentos a→b y b→c (0 = en línea recta)."""
    u, v = np.asarray(a, float) - np.asarray(b, float), np.asarray(c, float) - np.asarray(b, float)
    nu, nv = np.linalg.norm(u), np.linalg.norm(v)
    if nu == 0 or nv == 0:
        return float("nan")
    coseno = np.clip(np.dot(u, v) / (nu * nv), -1, 1)
    return float(180 - np.degrees(np.arccos(coseno)))


def angulos_de(p):
    """p: 21 puntos (x, y, z). Devuelve los ángulos de cada articulación, el cierre del puño y la pinza."""
    p = np.asarray(p, float)
    r = {}
    for dedo, (a, b, c, d) in DEDOS.items():
        if dedo == "pulgar":
            r["pulgar_mcp"] = flexion(p[a], p[b], p[c])
            r["pulgar_ip"] = flexion(p[b], p[c], p[d])
        else:
            r[f"{dedo}_mcp"] = flexion(p[0], p[a], p[b])
            r[f"{dedo}_pip"] = flexion(p[a], p[b], p[c])
            r[f"{dedo}_dip"] = flexion(p[b], p[c], p[d])
    cierre = np.mean([(r[f"{d}_mcp"] + r[f"{d}_pip"]) / PUÑO_COMPLETO for d in ("indice", "medio", "anular", "menique")])
    return {
        "angulos": {k: _redondo(v) for k, v in r.items()},
        "cierre_pct": _redondo(np.clip(cierre * 100, 0, 100)),
        "pinza_mm": _redondo(np.linalg.norm(p[4] - p[8]) * 1000),     # punta del pulgar a punta del índice
    }


def _redondo(v):
    """JSON no admite NaN: un ángulo que no se pudo calcular va como null."""
    v = float(v)
    return round(v, 1) if np.isfinite(v) else None


def elegir_camara(cv2, maximo=4):
    """La primera cámara que da imagen a color. Las laptops también tienen la infrarroja de Windows Hello
    (imagen gris) o cámaras virtuales: se saltan."""
    for indice in range(maximo):
        cap = cv2.VideoCapture(indice, cv2.CAP_DSHOW)
        if not cap.isOpened():
            continue
        cuadro = None
        for _ in range(10):                 # los primeros cuadros salen negros mientras ajusta la exposición
            ok, c = cap.read()
            if ok:
                cuadro = c
        cap.release()
        if cuadro is None or cuadro.mean() < 5:
            continue
        color = np.abs(cuadro[..., 0].astype(int) - cuadro[..., 2].astype(int)).mean()
        if color > 2:
            return indice
    return 0


class Mano:
    """Lee la fuente, corre MediaPipe y deja listo el último cuadro (JPEG con la mano dibujada) y sus ángulos."""

    def __init__(self, fuente, modelo=MODELO):
        import cv2
        from mediapipe.tasks.python import vision
        from mediapipe.tasks.python.core.base_options import BaseOptions

        if not os.path.exists(modelo):
            raise SystemExit(f"Falta el modelo {modelo}. Descárgalo de {URL_MODELO}")
        self.cv2 = cv2
        self.fuente = fuente
        opciones = vision.HandLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=modelo),
            running_mode=vision.RunningMode.VIDEO, num_hands=1)
        self.detector = vision.HandLandmarker.create_from_options(opciones)
        self.cambio = threading.Condition()
        self.jpeg = None
        self.lectura = {"t": 0.0, "cuadro": 0, "fps": 0.0, "mano": None, "angulos": None,
                        "cierre_pct": None, "pinza_mm": None, "estado": "abriendo la cámara"}
        self.parar = threading.Event()

    def _abrir(self):
        cv2 = self.cv2
        if self.fuente == "auto":
            self.fuente = elegir_camara(cv2)
            print(f"Cámara elegida: {self.fuente}", flush=True)
        if isinstance(self.fuente, int):
            cap = cv2.VideoCapture(self.fuente, cv2.CAP_DSHOW)      # en Windows abre más rápido que MSMF
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        else:
            cap = cv2.VideoCapture(self.fuente)
        return cap

    def procesar(self, bgr, t_ms):
        """Un cuadro: detecta la mano, calcula ángulos y dibuja. Devuelve (lectura parcial, cuadro dibujado)."""
        import mediapipe as mp
        cv2 = self.cv2
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        res = self.detector.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), t_ms)
        lectura = {"mano": None, "angulos": None, "cierre_pct": None, "pinza_mm": None}
        self.puntos = None              # los 21 puntos 3D del último cuadro (metros), para grabar_mano.py
        if res.hand_world_landmarks:
            mundo = [(q.x, q.y, q.z) for q in res.hand_world_landmarks[0]]
            self.puntos = mundo
            lectura.update(angulos_de(mundo))
            # MediaPipe supone la imagen en espejo (selfie); la cámara no lo está, así que se invierte
            etiqueta = res.handedness[0][0].category_name if res.handedness else ""
            lectura["mano"] = {"Left": "derecha", "Right": "izquierda"}.get(etiqueta)
            alto, ancho = bgr.shape[:2]
            pts = [(int(q.x * ancho), int(q.y * alto)) for q in res.hand_landmarks[0]]
            for i, j in CONEXIONES:
                cv2.line(bgr, pts[i], pts[j], (80, 220, 120), 2)
            for x, y in pts:
                cv2.circle(bgr, (x, y), 4, (255, 255, 255), -1)
            texto = f"cierre {lectura['cierre_pct']:.0f}%  pinza {lectura['pinza_mm']:.0f} mm"
            cv2.putText(bgr, texto, (10, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 0), 4)
            cv2.putText(bgr, texto, (10, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
        return lectura, bgr

    def correr(self):
        cv2 = self.cv2
        cap = self._abrir()
        inicio = time.monotonic()
        cuadros, ultimo_t, tiempos = 0, -1, []
        while not self.parar.is_set():
            ok, bgr = cap.read()
            if not ok:
                self._publicar(None, {"estado": "no llega imagen de la cámara: reintentando"})
                cap.release()
                time.sleep(1)
                cap = self._abrir()
                continue
            t_ms = int((time.monotonic() - inicio) * 1000)
            if t_ms <= ultimo_t:            # MediaPipe exige tiempos crecientes
                t_ms = ultimo_t + 1
            ultimo_t = t_ms
            lectura, dibujado = self.procesar(bgr, t_ms)
            cuadros += 1
            tiempos = [x for x in tiempos if x > t_ms - 2000] + [t_ms]
            fps = (len(tiempos) - 1) / ((tiempos[-1] - tiempos[0]) / 1000) if len(tiempos) > 1 else 0.0
            ok, jpeg = cv2.imencode(".jpg", dibujado, [cv2.IMWRITE_JPEG_QUALITY, 75])
            lectura.update({"t": round(t_ms / 1000, 3), "cuadro": cuadros, "fps": round(fps, 1),
                            "estado": "mano detectada" if lectura["angulos"] else "no veo la mano"})
            self._publicar(jpeg.tobytes() if ok else None, lectura)
        cap.release()

    def _publicar(self, jpeg, cambios):
        with self.cambio:
            if jpeg is not None:
                self.jpeg = jpeg
            self.lectura = {**self.lectura, **cambios}
            self.cambio.notify_all()


def servidor(mano, puerto=PUERTO):
    class Pedido(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass                    # sin una línea por cada pedido

        def _cabeceras(self, tipo):
            self.send_response(200)
            self.send_header("Content-Type", tipo)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Access-Control-Allow-Origin", "*")      # la app en el navegador también lo lee
            self.end_headers()

        def do_GET(self):
            if self.path.startswith("/angulos"):
                with mano.cambio:
                    cuerpo = json.dumps(mano.lectura).encode()
                self._cabeceras("application/json")
                self.wfile.write(cuerpo)
            elif self.path.startswith("/stream"):
                self._cabeceras("multipart/x-mixed-replace; boundary=cuadro")
                visto = None
                try:
                    while not mano.parar.is_set():
                        with mano.cambio:
                            mano.cambio.wait_for(lambda: mano.jpeg is not None and mano.jpeg is not visto, timeout=2)
                            jpeg = mano.jpeg
                        if jpeg is None or jpeg is visto:
                            continue
                        visto = jpeg
                        self.wfile.write(b"--cuadro\r\nContent-Type: image/jpeg\r\nContent-Length: "
                                         + str(len(jpeg)).encode() + b"\r\n\r\n" + jpeg + b"\r\n")
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    pass            # la app cerró el video
            else:
                self._cabeceras("text/plain; charset=utf-8")
                self.wfile.write("MaKi · servicio de la mano: /stream (video) y /angulos (JSON)\n".encode())

    http = ThreadingHTTPServer(("127.0.0.1", puerto), Pedido)
    http.daemon_threads = True
    return http


def probar_imagen(ruta, modelo=MODELO):
    import cv2
    mano = Mano(0, modelo)          # no abre la cámara: solo el detector
    lectura, _ = mano.procesar(cv2.imread(ruta), 0)
    print(json.dumps(lectura, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    import sys
    if sys.stdout is None or sys.stderr is None:      # pythonw sin salida: que print no falle
        sys.stdout = sys.stdout or open(os.devnull, "w")
        sys.stderr = sys.stderr or open(os.devnull, "w")
    ap = argparse.ArgumentParser(description="Servicio de la mano para MaKi (MediaPipe)")
    ap.add_argument("--fuente", default="auto",
                    help="auto (la primera cámara a color), número de cámara o URL del video (http://IP/stream)")
    ap.add_argument("--puerto", type=int, default=PUERTO)
    ap.add_argument("--modelo", default=MODELO)
    ap.add_argument("--probar", help="una imagen: imprime los ángulos y sale")
    ap.add_argument("--con-app", action="store_true",
                    help="lo abre la app: se cierra solo cuando la app se cierra (fin de la entrada estándar)")
    op = ap.parse_args()
    if op.probar:
        probar_imagen(op.probar, op.modelo)
        raise SystemExit
    fuente = int(op.fuente) if op.fuente.isdigit() else op.fuente
    mano = Mano(fuente, op.modelo)
    http = servidor(mano, op.puerto)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    if op.con_app:
        def vigilar_app():
            import sys
            if sys.stdin is None:
                return
            sys.stdin.read()                 # vuelve cuando la app se cierra (o lo cierra)
            mano.parar.set()
            time.sleep(2)
            os._exit(0)                      # por si la cámara no suelta
        threading.Thread(target=vigilar_app, daemon=True).start()
    print(f"MaKi · servicio de la mano en http://127.0.0.1:{op.puerto} · fuente {fuente} · Ctrl+C para salir", flush=True)
    try:
        mano.correr()
    except KeyboardInterrupt:
        pass
    finally:
        mano.parar.set()
        http.shutdown()
