"""MaKi · Parámetros de progreso que salen de la cámara (grabar_mano.py o el servicio de la mano).

De cada grabación saca un valor por parámetro (mediana de las repeticiones):
  Movilidad: rango total por dedo, déficit de extensión, distancia punta–palma, apertura de la pinza, oposición.
  Control:   individuación del índice, suavidad (SPARC), velocidad pico, tiempo de reacción,
             variación entre repeticiones y variación al sostener la pinza.
Los ángulos son de flexión (0 = recto). Las distancias se dividen entre el largo de la mano, para que no
dependan del tamaño de la mano ni de la distancia a la cámara.
    python cinematica.py <grabación.csv>      (o sin argumentos: la última de %USERPROFILE%\\datos\\maki_mano)
Bases: SPARC (Balasubramanian et al., J NeuroEng Rehabil 2015); individuación (Xu et al., J Neurophysiol 2017);
rango activo total (ASSH). Los márgenes para decir "mejora" todavía no existen: hay que medirlos en sanos.
"""
import glob
import os
import sys

import numpy as np
import pandas as pd
from scipy.signal import savgol_filter

FS = 30.0                                    # todo se pasa a 30 cuadros/s parejos
DEDOS = ("indice", "medio", "anular", "menique")
PUNTA = {"pulgar": 4, "indice": 8, "medio": 12, "anular": 16, "menique": 20}
HUECO_MAX_S = 0.3                            # si la mano se pierde menos que esto, se rellena
VISTA_MIN = 0.85                             # una repetición con menos mano vista no es válida


# ---------------------------------------------------------------- preparación

def leer(ruta):
    return pd.read_csv(ruta)


def parejo(df):
    """Pasa la grabación a 30 cuadros/s exactos. Rellena huecos cortos y deja NaN en los largos."""
    t = df.t_s.to_numpy()
    rejilla = np.arange(t[0], t[-1], 1 / FS)
    idx = np.searchsorted((t[1:] + t[:-1]) / 2, rejilla)        # el cuadro más cercano: su ejercicio y fase
    out = pd.DataFrame({"t_s": rejilla})
    for c in ("ejercicio", "fase", "repeticion"):
        out[c] = df[c].to_numpy()[idx]
    numericas = [c for c in df.columns if c not in ("t_s", "ejercicio", "fase", "repeticion", "mano")]
    vista = df[numericas[0]].notna().to_numpy()
    out["vista"] = vista[idx]
    limite = int(HUECO_MAX_S * FS)
    for c in numericas:
        v = df[c].to_numpy(float)
        ok = ~np.isnan(v)
        if ok.sum() < 2:
            out[c] = np.nan
            continue
        serie = pd.Series(np.where(out.vista, np.interp(rejilla, t[ok], v[ok]), np.nan))
        out[c] = serie.interpolate(limit=limite, limit_area="inside").to_numpy()
    return out


def puntos(df):
    """Matriz (cuadros, 21, 3) con los puntos 3D."""
    return np.stack([df[[f"x{i}", f"y{i}", f"z{i}"]].to_numpy(float) for i in range(21)], axis=1)


def largo_mano(p):
    """Muñeca → punta del dedo medio siguiendo los huesos (mediana de la grabación)."""
    tramos = [(0, 9), (9, 10), (10, 11), (11, 12)]
    return float(np.nanmedian(sum(np.linalg.norm(p[:, a] - p[:, b], axis=1) for a, b in tramos)))


def velocidad(x):
    """Derivada suavizada (Savitzky–Golay, ~0.23 s) en unidades por segundo."""
    x = pd.Series(x).interpolate(limit_direction="both").to_numpy()
    if len(x) < 9:
        return np.gradient(x) * FS
    return savgol_filter(x, 7, 3, deriv=1, delta=1 / FS)


def sparc(vel, fs=FS, relleno=4, fc=10.0, umbral=0.05):
    """Suavidad por longitud de arco espectral del perfil de velocidad. Más cerca de 0 = más suave."""
    vel = np.abs(np.asarray(vel, float))
    if len(vel) < 8 or vel.max() == 0:
        return np.nan
    n = int(2 ** (np.ceil(np.log2(len(vel))) + relleno))
    f = np.arange(0, fs, fs / n)
    m = np.abs(np.fft.fft(vel, n))
    m = m / m.max()
    sel = f <= fc
    f, m = f[sel], m[sel]
    arriba = np.nonzero(m >= umbral)[0]
    f, m = f[arriba[0]:arriba[-1] + 1], m[arriba[0]:arriba[-1] + 1]
    if len(f) < 2:
        return np.nan
    return float(-np.sum(np.sqrt((np.diff(f) / (f[-1] - f[0])) ** 2 + np.diff(m) ** 2)))


def repeticiones(df, ejercicio):
    """Trozos válidos de un ejercicio, por repetición."""
    d = df[df.ejercicio == ejercicio]
    return [g for _, g in d.groupby("repeticion") if g.vista.mean() >= VISTA_MIN]


def flexion_total(g, dedo):
    return g[f"{dedo}_mcp"] + g[f"{dedo}_pip"] + g[f"{dedo}_dip"]


def _fin(g, fase, segundos=1.0):
    """El último tramo de una fase: la postura ya alcanzada."""
    f = g[g.fase == fase]
    return f[f.t_s >= f.t_s.max() - segundos]


# ---------------------------------------------------------------- parámetros

def abrir_cerrar(df):
    reps = repeticiones(df, "abrir_cerrar")
    if not reps:
        return {}
    por_rep = []
    for g in reps:
        abierta, cerrada = _fin(g, "abrir"), _fin(g, "cerrar")
        if abierta.empty or cerrada.empty:
            continue
        r = {}
        for d in DEDOS:
            flex, deficit = flexion_total(cerrada, d).median(), flexion_total(abierta, d).median()
            r[f"rango_{d}"] = flex - deficit
            r[f"deficit_{d}"] = deficit
        r["rango_total"] = np.mean([r[f"rango_{d}"] for d in DEDOS])
        r["deficit_extension"] = np.mean([r[f"deficit_{d}"] for d in DEDOS])
        p = puntos(cerrada)
        palma = p[:, [0, 5, 9, 13, 17]].mean(axis=1)
        r["punta_palma_pct"] = 100 * np.nanmedian(
            np.mean([np.linalg.norm(p[:, PUNTA[d]] - palma, axis=1) for d in DEDOS], axis=0)) / largo_mano(puntos(g))
        # movimiento de abrir → cerrar: velocidad, suavidad y reacción sobre la flexión de los 4 dedos
        cierre = g[g.fase == "cerrar"]
        senal = sum(flexion_total(cierre, d) for d in DEDOS).to_numpy() / len(DEDOS)
        v = velocidad(senal)
        r["velocidad_pico"] = float(np.nanmax(np.abs(v)))
        r["sparc"] = sparc(v)
        mueve = np.nonzero(np.abs(v) > 0.1 * np.nanmax(np.abs(v)))[0]
        r["reaccion_s"] = float(mueve[0] / FS) if len(mueve) else np.nan
        por_rep.append(r)
    if not por_rep:
        return {}
    t = pd.DataFrame(por_rep)
    out = t.median().to_dict()
    out["variacion_reps_pct"] = float(100 * t.rango_total.std() / t.rango_total.mean()) if len(t) > 1 else np.nan
    out["reps_validas"] = len(t)
    return out


def pinza(df):
    reps = repeticiones(df, "pinza")
    filas = []
    for g in reps:
        p = puntos(g)
        apertura = pd.Series(100 * np.linalg.norm(p[:, 4] - p[:, 8], axis=1) / largo_mano(p), index=g.index)
        sosten = apertura[_fin(g, "sostener", 2.0).index]
        filas.append({"pinza_apertura_max_pct": apertura[g.fase == "abrir"].max(),
                      "pinza_cierre_min_pct": sosten.median(),
                      "pinza_variacion_pct": sosten.std()})
    return pd.DataFrame(filas).median().to_dict() if filas else {}


def individuacion(df):
    """1 = solo se mueve el índice · 0 = los otros dedos se mueven tanto como él."""
    filas = []
    for g in repeticiones(df, "indice"):
        rango = {d: (g[f"{d}_mcp"] + g[f"{d}_pip"]).pipe(lambda s: s.quantile(0.95) - s.quantile(0.05)) for d in DEDOS}
        if rango["indice"] < 10:           # no movió el índice: la repetición no dice nada
            continue
        otros = np.mean([rango[d] for d in DEDOS if d != "indice"])
        filas.append(float(np.clip(1 - otros / rango["indice"], 0, 1)))
    return {"individuacion_indice": float(np.median(filas))} if filas else {}


def oposicion(df, cerca=0.22):
    """A cuántos de los 5 puntos llega el pulgar (4 puntas y la base del meñique). `cerca`: fracción del largo
    de la mano que cuenta como tocar (por confirmar con sanos)."""
    d = df[(df.ejercicio == "oposicion") & df.vista]
    if d.empty:
        return {}
    largo = largo_mano(puntos(df[df.vista]))
    destino = {"indice": 8, "medio": 12, "anular": 16, "menique": 20, "base_menique": 17}
    logrados = 0
    for fase, punto in destino.items():
        p = puntos(d[d.fase == fase])
        if len(p) and np.nanmin(np.linalg.norm(p[:, 4] - p[:, punto], axis=1)) / largo < cerca:
            logrados += 1
    return {"oposicion_de_5": logrados}


def parametros(df):
    """Todos los parámetros de cámara de una grabación ya pasada por `parejo`."""
    r = {"mano_vista_pct": float(100 * df.vista.mean())}
    for f in (abrir_cerrar, pinza, individuacion, oposicion):
        r.update(f(df))
    return {k: (round(float(v), 2) if np.isfinite(v) else None) for k, v in r.items()}


# ---------------------------------------------------------------- EMG: lo que faltaba

def demora_relajar(t, mv, fin_orden, umbral, sostenido_s=0.2):
    """Segundos desde que termina la orden hasta que el músculo queda bajo su umbral (y se mantiene 0.2 s)."""
    t, mv = np.asarray(t, float), np.asarray(mv, float)
    despues = t >= fin_orden
    tt, bajo = t[despues], mv[despues] < umbral
    for i in range(len(tt)):
        j = np.searchsorted(tt, tt[i] + sostenido_s)
        if bajo[i] and j < len(tt) and bajo[i:j].all():
            return float(tt[i] - fin_orden)
    return float("nan")


NOMBRES = {
    "rango_total": ("Rango total por dedo", "°"), "deficit_extension": ("Déficit de extensión al abrir", "°"),
    "punta_palma_pct": ("Distancia punta–palma al cerrar", "% de la mano"),
    "pinza_apertura_max_pct": ("Apertura máxima de la pinza", "% de la mano"),
    "pinza_cierre_min_pct": ("Pinza cerrada (distancia)", "% de la mano"),
    "pinza_variacion_pct": ("Variación al sostener la pinza", "% de la mano"),
    "oposicion_de_5": ("Oposición del pulgar", "de 5"), "individuacion_indice": ("Individuación del índice", "0 a 1"),
    "sparc": ("Suavidad (SPARC)", ""), "velocidad_pico": ("Velocidad pico al cerrar", "°/s"),
    "reaccion_s": ("Tiempo de reacción", "s"), "variacion_reps_pct": ("Variación entre repeticiones", "%"),
    "reps_validas": ("Repeticiones válidas (abrir y cerrar)", ""), "mano_vista_pct": ("Mano vista por la cámara", "%"),
}

if __name__ == "__main__":
    ruta = sys.argv[1] if len(sys.argv) > 1 else max(
        glob.glob(os.path.join(os.environ.get("USERPROFILE", "."), "datos", "maki_mano", "*.csv")), default=None)
    if not ruta:
        raise SystemExit("No hay grabaciones. Primero: python grabar_mano.py")
    r = parametros(parejo(leer(ruta)))
    print(f"Grabación: {ruta}\n")
    for k, (nombre, unidad) in NOMBRES.items():
        if k in r:
            print(f"  {nombre:40s} {'—' if r[k] is None else r[k]} {unidad}")
    print("\n  Por dedo (rango · lo que falta para extender):")
    for d in DEDOS:
        if f"rango_{d}" in r:
            print(f"    {d:8s} {r[f'rango_{d}']}° · {r[f'deficit_{d}']}°")
