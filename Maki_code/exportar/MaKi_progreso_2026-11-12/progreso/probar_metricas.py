"""Comprueba que metricas.py hace lo mismo que el firmware. Uso: python probar_metricas.py"""
import numpy as np
import pandas as pd

import metricas as m
import progreso


def firmware_python(x):
    """El loop de emg_1canal.ino, muestra por muestra (lento, solo para comparar)."""
    b1, a1 = m.PASA_ALTOS_20
    b2, a2 = m.NOTCH_60
    z = [0.0, 0.0, 0.0, 0.0]
    offset = float(np.mean(x[:m.MUESTRAS_OFFSET]))
    media2 = media2_lenta = 0.0
    rms = np.zeros(len(x))
    lento = np.zeros(len(x))
    for i, v in enumerate(x):
        offset += m.ALFA_OFFSET * (v - offset)
        e = v - offset
        y = b1[0] * e + z[0]
        z[0] = b1[1] * e - a1[1] * y + z[1]
        z[1] = b1[2] * e - a1[2] * y
        e = y
        y = b2[0] * e + z[2]
        z[2] = b2[1] * e - a2[1] * y + z[3]
        z[3] = b2[2] * e - a2[2] * y
        media2 += m.ALFA_RMS * (y * y - media2)
        media2_lenta += m.ALFA_LENTO * (y * y - media2_lenta)
        rms[i] = np.sqrt(media2)
        lento[i] = np.sqrt(media2_lenta)
    return rms, lento


def seno(f, amplitud=100, s=5):
    t = np.arange(int(s * m.FS)) / m.FS
    return 1500 + amplitud * np.sin(2 * np.pi * f * t)


def probar_igual_al_firmware():
    rng = np.random.default_rng(1)
    x = 1540 + 40 * rng.standard_normal(5000)
    rms, lento = m.cadena_esp32(x)
    rms_f, lento_f = firmware_python(x)
    assert np.allclose(rms, rms_f, atol=1e-6) and np.allclose(lento, lento_f, atol=1e-6)


def probar_coeficientes_notch():
    b, a = m.coef_notch(60)
    assert np.allclose(b, m.NOTCH_60[0], atol=1e-7) and np.allclose(a, m.NOTCH_60[1], atol=1e-7)


def probar_filtros():
    def final(x):
        return m.cadena_esp32(x)[1][-1000:].mean()
    pasa = final(seno(150))
    assert abs(pasa - 100 / np.sqrt(2)) < 3, pasa      # 150 Hz pasa casi entero
    assert final(seno(60)) < 2                         # la red se va
    assert final(seno(5)) < 8                          # el movimiento de cables se va


def probar_indicadores():
    filas = []
    valores = {("reposo", "flexores"): 10, ("reposo", "extensores"): 10, ("reposo", "muneca"): 10,
               ("cerrar", "flexores"): 310, ("cerrar", "extensores"): 70,
               ("abrir", "flexores"): 40, ("abrir", "extensores"): 160,
               ("pinza", "muneca"): 110}
    for (g, c), a in valores.items():
        for r in range(4):
            filas.append({"gesto": g, "repeticion": r, "canal": c, "amplitud": a, "cv": 0.1, "t_activacion": 0.4})
    r = m.indicadores_sesion(pd.DataFrame(filas))
    assert r["amplitud_cerrar"] == 310 and r["amplitud_abrir"] == 160 and r["amplitud_pinza"] == 110
    assert np.isclose(r["cocontraccion_cerrar"], 70 / 310) and np.isclose(r["cocontraccion_abrir"], 40 / 160)
    assert np.isclose(r["relacion_abrir_cerrar"], 160 / 310) and r["activacion_cerrar_s"] == 0.4
    assert set(r) == set(m.INDICADORES)


def probar_gesto_debil():
    filas = [{"gesto": g, "repeticion": 0, "canal": c, "amplitud": a, "cv": 0.1, "t_activacion": 0.4}
             for g, c, a in (("reposo", "flexores", 10), ("cerrar", "flexores", 15))]
    assert np.isnan(m.indicadores_sesion(pd.DataFrame(filas))["amplitud_cerrar"])  # no llega a 2× el reposo


def probar_progreso():
    ref = {"z": 1.96, "indicadores": {"amplitud_abrir": {"log": True, "sentido": 1, "sem": 0.2},
                                      "cocontraccion_cerrar": {"log": True, "sentido": -1, "sem": 0.2}}}
    base = [{"amplitud_abrir": 100, "cocontraccion_cerrar": 1.0}]
    igual = progreso.evaluar(base, {"amplitud_abrir": 110, "cocontraccion_cerrar": 1.0}, ref)
    mejor = progreso.evaluar(base, {"amplitud_abrir": 250, "cocontraccion_cerrar": 0.4}, ref)
    peor = progreso.evaluar(base, {"amplitud_abrir": 40, "cocontraccion_cerrar": 2.5}, ref)
    assert igual["amplitud_abrir"]["estado"] == "sin cambio claro"
    assert mejor["amplitud_abrir"]["estado"] == "mejora" and mejor["cocontraccion_cerrar"]["estado"] == "mejora"
    assert peor["amplitud_abrir"]["estado"] == "retroceso" and peor["cocontraccion_cerrar"]["estado"] == "retroceso"
    assert progreso.evaluar(base, {"amplitud_abrir": np.nan}, ref)["amplitud_abrir"]["estado"] == "sin datos"


if __name__ == "__main__":
    for prueba in (probar_igual_al_firmware, probar_coeficientes_notch, probar_filtros, probar_indicadores,
                   probar_gesto_debil, probar_progreso):
        prueba()
        print("ok ·", prueba.__name__)
