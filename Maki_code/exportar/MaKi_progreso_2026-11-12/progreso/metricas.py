"""MaKi · Métricas de EMG: el mismo código para el ESP32 y para los datasets.

Regla del proyecto: cualquier señal pasa por `cadena_esp32` antes de medir algo,
para que una sesión nuestra y un registro de GrabMyo sean comparables.

Convención de una sesión: una tabla con una fila por repetición y canal, con las
columnas gesto, repeticion, canal, amplitud, cv y t_activacion.
"""
import numpy as np
from scipy.signal import lfilter

FS = 1000                    # Hz, como el firmware
ALFA_OFFSET = 0.001          # media lenta (~1 s) para quitar el offset
ALFA_RMS = 0.01              # RMS rápido (~100 ms)
ALFA_LENTO = 0.004           # RMS lento (~250 ms): el mismo de la MVC y la fuerza en %
MUESTRAS_OFFSET = 200        # el firmware promedia 200 muestras al arrancar

VENTANA_S = (1.0, 4.0)       # parte estable de cada repetición de 5 s
GANANCIA_SEN0240 = 1000      # ~×1000 (por confirmar): pasa mV en la piel a mV en el ADC

CANALES = ("flexores", "extensores", "muneca")
GESTOS = ("reposo", "cerrar", "abrir", "pinza")

# Mayor es mejor (+1) o menor es mejor (-1). `log` = cambia por proporción, no por diferencia.
INDICADORES = {
    "amplitud_cerrar": {"sentido": 1, "log": True},
    "amplitud_abrir": {"sentido": 1, "log": True},
    "amplitud_pinza": {"sentido": 1, "log": True},
    "cocontraccion_cerrar": {"sentido": -1, "log": True},
    "cocontraccion_abrir": {"sentido": -1, "log": True},
    "relacion_abrir_cerrar": {"sentido": 1, "log": True},
    "relacion_pinza_cerrar": {"sentido": 1, "log": True},
    "inestabilidad_cerrar": {"sentido": -1, "log": True},
    "inestabilidad_abrir": {"sentido": -1, "log": True},
    "activacion_cerrar_s": {"sentido": -1, "log": False},
}


def coef_notch(f0, q=5, fs=FS):
    """Notch de 2.º orden (R. Bristow-Johnson). 60 Hz en Perú y Canadá, 50 Hz en Alemania."""
    w0 = 2 * np.pi * f0 / fs
    alfa = np.sin(w0) / (2 * q)
    a0 = 1 + alfa
    b = np.array([1, -2 * np.cos(w0), 1]) / a0
    a = np.array([1, -2 * np.cos(w0) / a0, (1 - alfa) / a0])
    return b, a


# Copiados tal cual de emg_1canal.ino
PASA_ALTOS_20 = (np.array([0.91496843, -1.82993686, 0.91496843]),
                 np.array([1, -1.82269350, 0.83718022]))
NOTCH_60 = (np.array([0.96449459, -1.79352877, 0.96449459]),
            np.array([1, -1.79352877, 0.92898917]))


def cadena_esp32(x_mV, notch=NOTCH_60):
    """Hace con una señal a 1 kHz lo mismo que el loop del firmware.

    Devuelve (rms, rms_lento) en las unidades de entrada, con una muestra por cada muestra.
    """
    x = np.asarray(x_mV, dtype=float)
    offset0 = x[:MUESTRAS_OFFSET].mean()
    offset, _ = lfilter([ALFA_OFFSET], [1, ALFA_OFFSET - 1], x, zi=[(1 - ALFA_OFFSET) * offset0])
    emg = lfilter(*notch, lfilter(*PASA_ALTOS_20, x - offset))
    cuad = emg * emg
    media2 = lfilter([ALFA_RMS], [1, ALFA_RMS - 1], cuad)
    media2_lenta = lfilter([ALFA_LENTO], [1, ALFA_LENTO - 1], cuad)
    return np.sqrt(media2), np.sqrt(media2_lenta)


def metricas_repeticion(rms_lento, umbral=None, ventana=VENTANA_S, fs=FS):
    """Amplitud, variación relativa y tiempo de activación de una repetición."""
    i0, i1 = int(ventana[0] * fs), int(ventana[1] * fs)
    tramo = rms_lento[i0:i1]
    amplitud = float(tramo.mean())
    cv = float(tramo.std() / amplitud) if amplitud > 0 else np.nan
    t_activacion = np.nan
    if umbral is not None:
        arriba = np.flatnonzero(rms_lento > umbral)
        if arriba.size:
            t_activacion = float(arriba[0] / fs)
    return {"amplitud": amplitud, "cv": cv, "t_activacion": t_activacion}


def umbral_reposo(rms_lento_reposo, ventana=VENTANA_S, fs=FS):
    """Mismo criterio del firmware: al menos 2× el reposo."""
    i0, i1 = int(ventana[0] * fs), int(ventana[1] * fs)
    tramo = rms_lento_reposo[i0:i1]
    return float(max(tramo.mean() + 3 * tramo.std(), 2 * tramo.mean()))


def indicadores_sesion(tabla):
    """Convierte las repeticiones de una sesión en un valor por indicador.

    Usa la mediana de las repeticiones, para que una mala no mueva el resultado.
    La amplitud no se resta del reposo: en un gesto débil la resta casi llega a 0 y multiplica
    el error (con GrabMyo, el margen de cerrar pasó de +178% a +462%). En cambio, un gesto
    que no llega a 2× el reposo no cuenta, igual que el umbral del firmware.
    """
    medianas = tabla.groupby(["gesto", "canal"])[["amplitud", "cv", "t_activacion"]].median()

    def bruto(gesto, canal, col="amplitud"):
        try:
            return float(medianas.loc[(gesto, canal), col])
        except KeyError:
            return np.nan

    def activa(gesto, canal):
        v = bruto(gesto, canal)
        return v if v >= 2 * bruto("reposo", canal) else np.nan

    cerrar = activa("cerrar", "flexores")
    abrir = activa("abrir", "extensores")
    pinza = activa("pinza", "muneca")
    return {
        "amplitud_cerrar": cerrar,
        "amplitud_abrir": abrir,
        "amplitud_pinza": pinza,
        "cocontraccion_cerrar": bruto("cerrar", "extensores") / cerrar,
        "cocontraccion_abrir": bruto("abrir", "flexores") / abrir,
        "relacion_abrir_cerrar": abrir / cerrar,
        "relacion_pinza_cerrar": pinza / cerrar,
        "inestabilidad_cerrar": bruto("cerrar", "flexores", "cv"),
        "inestabilidad_abrir": bruto("abrir", "extensores", "cv"),
        "activacion_cerrar_s": bruto("cerrar", "flexores", "t_activacion"),
    }
