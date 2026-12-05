"""MaKi · Cámara principal y secundaria para las métricas.

Cada cámara ya entrega sus medidas en 3D y suavizadas (hand_tracking.py). Aquí solo se decide de cuál salen:
- Cada ejercicio tiene su cámara principal (CAMARA_PRINCIPAL en server.py). Se usa siempre que ve la mano.
- La secundaria solo la reemplaza si la principal pierde la mano CUADROS_CAMBIO cuadros seguidos, y se vuelve
  a la principal cuando la recupera otros CUADROS_CAMBIO cuadros.
- Sesgo: en el posicionamiento (mano quieta) se mide cuánto marca la secundaria de más o de menos que la
  principal en cada medida, y después se le resta. Todo queda en la escala de la principal.
"""
import copy
from statistics import median

MIN_CUADROS_SESGO = 10
CUADROS_CAMBIO = 3

# Medidas a las que se les corrige el sesgo (lo demás, como los píxeles, solo sirve para dibujar)
RUTAS = (
    ("full_fist_angles",),
    ("finger_angles",),
    ("normalized",),
    ("abduction", "normalized"),
)


def _plano(medidas):
    """{(ruta..., clave): valor} con los números que se comparan entre cámaras."""
    distances, pip, dip = medidas
    valores = {("pip",): pip, ("dip",): dip}

    for ruta in RUTAS:
        nodo = distances
        for paso in ruta:
            nodo = nodo.get(paso) if isinstance(nodo, dict) else None
        if isinstance(nodo, dict):
            for clave, v in nodo.items():
                valores[ruta + (clave,)] = v

    abduccion = distances.get("abduction")
    if isinstance(abduccion, dict):
        valores[("abduction", "global_opening")] = abduccion.get("global_opening")

    return {k: v for k, v in valores.items() if isinstance(v, (int, float))}


def _restar_sesgo(medidas, sesgo):
    distances, pip, dip = medidas
    distances = copy.deepcopy(distances)

    for ruta, valor in sesgo.items():
        if ruta == ("pip",):
            pip = None if pip is None else round(pip - valor, 2)
            continue
        if ruta == ("dip",):
            dip = None if dip is None else round(dip - valor, 2)
            continue

        nodo = distances
        for paso in ruta[:-1]:
            nodo = nodo.get(paso) if isinstance(nodo, dict) else None
        if isinstance(nodo, dict) and isinstance(nodo.get(ruta[-1]), (int, float)):
            nodo[ruta[-1]] = round(nodo[ruta[-1]] - valor, 4)

    return distances, pip, dip


class CameraFusion:

    def __init__(self, principal="camera_1", respaldo=True):
        self.principal = principal
        self.secundaria = "camera_2" if principal == "camera_1" else "camera_1"
        self.respaldo = respaldo
        self.usando = principal
        self.sesgo = {}
        self.midiendo_sesgo = False
        self._diferencias = {}
        self._sin_principal = 0
        self._con_principal = 0

    # ------------------------------------------
    # SESGO ENTRE CÁMARAS
    # ------------------------------------------

    def empezar_sesgo(self):
        self.midiendo_sesgo = True
        self._diferencias = {}

    def fijar_sesgo(self):
        self.midiendo_sesgo = False
        self.sesgo = {
            ruta: round(median(d), 4)
            for ruta, d in self._diferencias.items()
            if len(d) >= MIN_CUADROS_SESGO
        }
        resumen = {".".join(r): v for r, v in self.sesgo.items()}
        print(f"Principal: {self.principal} · sesgo de la secundaria:", resumen or "sin datos (no se corrige)")
        return self.sesgo

    # ------------------------------------------
    # ELEGIR CÁMARA
    # ------------------------------------------

    def combinar(self, camaras):
        """camaras: {"camera_1": (distances, pip, dip) o None, "camera_2": ...}. None = no ve la mano.

        Devuelve (distances, pip, dip) de la cámara que corresponde, o (None, None, None).
        self.usando dice de qué cámara salió.
        """
        p = camaras.get(self.principal)
        s = camaras.get(self.secundaria) if self.respaldo else None

        if self.midiendo_sesgo and p and s:
            plano_p, plano_s = _plano(p), _plano(s)
            for ruta, valor in plano_p.items():
                if ruta in plano_s:
                    self._diferencias.setdefault(ruta, []).append(plano_s[ruta] - valor)

        if p:
            self._con_principal += 1
            self._sin_principal = 0
        else:
            self._sin_principal += 1
            self._con_principal = 0

        if self.usando == self.secundaria and s is None and p:
            self.usando = self.principal
        elif self.usando == self.principal and self._sin_principal >= CUADROS_CAMBIO and s:
            self.usando = self.secundaria
        elif self.usando == self.secundaria and self._con_principal >= CUADROS_CAMBIO:
            self.usando = self.principal

        if self.usando == self.principal:
            return p if p else (None, None, None)

        return _restar_sesgo(s, self.sesgo) if s else (None, None, None)
