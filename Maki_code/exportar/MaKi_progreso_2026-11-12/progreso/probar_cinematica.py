"""Prueba cinematica.py con una mano inventada de la que se sabe la respuesta. Uso: python probar_cinematica.py"""
import numpy as np
import pandas as pd

import cinematica as c
import grabar_mano as g

FS = 30


def mano(flex, pinza_cerrada=0.0, solo_indice=False, toca=None):
    """21 puntos (m) y 14 ángulos de una mano de 18 cm. flex: 0 abierta, 1 puño (MCP 80, PIP 90, DIP 50)."""
    p = np.zeros((21, 3))
    ang = {"pulgar_mcp": 10.0, "pulgar_ip": 10.0}
    for k, d in enumerate(c.DEDOS):
        f = flex if (not solo_indice or d == "indice") else 0.1 * flex
        ang.update({f"{d}_mcp": 5 + 80 * f, f"{d}_pip": 5 + 90 * f, f"{d}_dip": 5 + 50 * f})
        x = (k - 1.5) * 0.02
        base = 5 + 4 * k
        largo = 0.09 * (1 - 0.8 * f)                       # al cerrar, la punta se acerca a la palma
        for j in range(4):
            p[base + j] = (x, 0.09 + largo * j / 3, 0)
    p[1:5] = [(-0.03, 0.02, 0), (-0.05, 0.04, 0), (-0.06, 0.06, 0), (-0.07, 0.08, 0)]
    if pinza_cerrada:
        p[4] = p[8] + (1 - pinza_cerrada) * (p[4] - p[8])
    if toca is not None:
        p[4] = p[toca]
    return ang, p


def grabacion(reps=4, alcanza=("indice", "medio", "anular")):
    filas, t = [], 0.0

    def tramo(ejercicio, fase, rep, segundos, hacer):
        nonlocal t
        n = int(segundos * FS)
        for i in range(n):
            ang, p = hacer(i / n)
            filas.append({"t_s": t, "ejercicio": ejercicio, "fase": fase, "repeticion": rep, "mano": "derecha", **ang,
                          **{f"{e}{k}": p[k][j] for k in range(21) for j, e in enumerate("xyz")}})
            t += 1 / FS

    suave = lambda u: 0.5 - 0.5 * np.cos(np.pi * min(u * 3, 1))      # el movimiento dura 1 s y luego sostiene
    for r in range(1, reps + 1):
        tramo("abrir_cerrar", "abrir", r, 3, lambda u: mano(1 - suave(u)))
        tramo("abrir_cerrar", "cerrar", r, 3, lambda u: mano(suave(u)))
    for r in range(1, reps + 1):
        tramo("pinza", "abrir", r, 3, lambda u: mano(0))
        tramo("pinza", "sostener", r, 4, lambda u: mano(0, pinza_cerrada=suave(u)))
    for r in range(1, reps + 1):
        tramo("indice", "quieto", r, 2, lambda u: mano(0))
        tramo("indice", "doblar", r, 3, lambda u: mano(suave(u), solo_indice=True))
    destino = {"indice": 8, "medio": 12, "anular": 16, "menique": 20, "base_menique": 17}
    for fase, punto in destino.items():
        tramo("oposicion", fase, 1, 3, lambda u, q=punto, f=fase: mano(0, toca=q if f in alcanza else None))
    return pd.DataFrame(filas)


def probar_parametros_conocidos():
    r = c.parametros(c.parejo(grabacion()))
    assert abs(r["rango_total"] - 220) < 3, r["rango_total"]            # 80 + 90 + 50 de flexión
    assert abs(r["deficit_extension"] - 15) < 2                          # 5° por articulación al abrir
    assert r["punta_palma_pct"] < 40                                     # puño cerrado: puntas cerca de la palma
    assert r["pinza_cierre_min_pct"] < 2 and r["pinza_apertura_max_pct"] > 30
    assert r["pinza_variacion_pct"] < 1                                  # sostiene sin oscilar
    assert abs(r["individuacion_indice"] - 0.9) < 0.03                   # los otros dedos mueven el 10%
    assert r["oposicion_de_5"] == 3
    assert r["reps_validas"] == 4 and r["variacion_reps_pct"] < 1
    assert 0.0 <= r["reaccion_s"] < 0.2 and r["velocidad_pico"] > 100
    assert r["mano_vista_pct"] == 100


def probar_suavidad():
    t = np.arange(0, 1, 1 / FS)
    campana = np.sin(np.pi * t) ** 2                                     # un solo impulso: movimiento sano
    a_saltos = campana * (1 + 0.6 * np.sin(2 * np.pi * 6 * t))           # el mismo, con paradas y arranques
    assert -2.2 < c.sparc(campana) < -1.2
    assert c.sparc(a_saltos) < c.sparc(campana) - 0.5


def probar_mano_perdida():
    df = grabacion(reps=3)
    angulos = [k for k in df.columns if k not in ("t_s", "ejercicio", "fase", "repeticion", "mano")]
    perdida = (df.ejercicio == "abrir_cerrar") & (df.repeticion == 2)
    df.loc[perdida, angulos] = np.nan                                    # la mano salió de cámara toda la rep. 2
    df.loc[df.index[100:105], angulos] = np.nan                          # y un parpadeo de 0.17 s: se rellena
    r = c.parametros(c.parejo(df))
    assert r["reps_validas"] == 2
    assert abs(r["rango_total"] - 220) < 3


def probar_demora_para_relajar():
    t = np.arange(0, 6, 0.02)
    mv = np.where(t < 3.0 + 0.8, 60.0, 5.0)                              # la orden termina a los 3 s; relaja 0.8 s después
    mv[(t > 3.3) & (t < 3.35)] = 5.0                                     # un bajón corto no cuenta
    assert abs(c.demora_relajar(t, mv, 3.0, 10.0) - 0.8) < 0.03
    assert np.isnan(c.demora_relajar(t, np.full_like(t, 60.0), 3.0, 10.0))


def probar_el_grabador_usa_las_mismas_columnas():
    assert set(g.ARTICULACIONES) <= set(grabacion(reps=1).columns)
    ejercicios = {p[0] for p in g.protocolo(2)}
    assert ejercicios == {"preparar", "abrir_cerrar", "pinza", "indice", "oposicion"}


if __name__ == "__main__":
    for prueba in (probar_parametros_conocidos, probar_suavidad, probar_mano_perdida, probar_demora_para_relajar,
                   probar_el_grabador_usa_las_mismas_columnas):
        prueba()
        print("ok ·", prueba.__name__)
