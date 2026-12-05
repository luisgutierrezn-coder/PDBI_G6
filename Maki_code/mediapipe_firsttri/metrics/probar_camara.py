"""Pruebas de camara_progreso.py con sesiones inventadas (no usa datos de nadie).

Uso, desde mediapipe_firsttri:   python -m metrics.probar_camara
Debe terminar con "todas las pruebas pasan".
"""
import numpy as np

from metrics import camara_progreso as cp
from metrics import emg_progreso

# Las pruebas no dependen de si ya existe referencia_maki.json: sin archivo, mandan los pisos provisionales
emg_progreso.REFERENCIA_MAKI = "no_existe_referencia_maki.json"


def puno(media, reps=5, ruido=2.0, semilla=0):
    """Resultado guardado de un ejercicio full_fist con su resumen y sus repeticiones."""
    rng = np.random.default_rng(semilla)
    valores = media + ruido * rng.standard_normal(reps)
    return {"exercise": "full_fist", "summary": {"mean_flexion_excursion_deg": float(np.mean(valores))},
            "repetitions": [{"number": i + 1, "valid": True, "mean_flexion_excursion_deg": float(v)}
                            for i, v in enumerate(valores)]}


def pinza(excursion, jerk):
    return {"exercise": "pinch_index", "summary": {"mean_excursion": excursion, "mean_normalized_jerk": jerk},
            "repetitions": []}


def estado(ev, clave="cierre_dedos_deg"):
    return ev["indicadores"][clave]["estado"]


def ev_puno(medias, **kw):
    return cp.evolucion([[puno(m, semilla=i, **kw)] for i, m in enumerate(medias)])


PRUEBAS = []


def prueba(f):
    PRUEBAS.append(f)
    return f


@prueba
def armando_linea_base_con_3_sesiones():
    assert estado(ev_puno([80, 80, 80])) == "armando línea base"


@prueba
def persona_sana_que_no_cambia_queda_en_la_franja():
    """Lo que debería pasarle a una persona sana: valores que suben y bajan un poco, siempre 'sin cambio claro'."""
    ev = ev_puno([80, 83, 78, 81, 79, 84])
    assert estado(ev) == "dentro de la variación normal", ev["indicadores"]["cierre_dedos_deg"]


@prueba
def el_piso_provisional_manda_si_el_ruido_es_chico():
    ind = ev_puno([80, 80, 80, 80], ruido=0.1)["indicadores"]["cierre_dedos_deg"]
    margen = 1.96 * cp.INDICADORES["cierre_dedos_deg"]["piso"] * np.sqrt(1 + 1 / 3)
    assert ind["margen_origen"].startswith("piso") and abs(ind["franja"][1] - (80 + margen)) < 0.5, ind


@prueba
def la_referencia_maki_reemplaza_al_piso_provisional():
    maki = {"cierre_dedos_deg": {"sigma_usado": 3.0, "personas": 2, "dias": 8}}
    ind = cp.evolucion([[puno(80, ruido=0.1, semilla=i)] for i in range(4)], referencia_maki=maki)
    ind = ind["indicadores"]["cierre_dedos_deg"]
    margen = 1.96 * 3.0 * np.sqrt(1 + 1 / 3)
    assert "MaKi (2 personas, 8 días)" in ind["margen_origen"], ind["margen_origen"]
    assert abs(ind["franja"][1] - (80 + margen)) < 0.5, ind

@prueba
def si_las_sesiones_de_base_varian_mucho_la_franja_se_ensancha():
    ind = ev_puno([60, 80, 100, 80])["indicadores"]["cierre_dedos_deg"]
    assert ind["margen_origen"] == "variación entre sus sesiones de base", ind["margen_origen"]


@prueba
def cerrar_mas_dos_sesiones_seguidas_queda_por_encima():
    assert estado(ev_puno([60, 60, 60, 85, 85])) == "por encima de la variación normal (2 sesiones seguidas)"


@prueba
def una_sola_sesion_fuera_queda_por_encima():
    assert estado(ev_puno([60, 60, 60, 60, 85])) == "por encima de la variación normal"


@prueba
def cerrar_menos_queda_por_debajo():
    assert estado(ev_puno([80, 80, 80, 55, 55])) == "por debajo de la variación normal (2 sesiones seguidas)"


@prueba
def en_la_pinza_menos_brusquedad_queda_por_debajo():
    ev = cp.evolucion([[pinza(0.5, 10)], [pinza(0.5, 10)], [pinza(0.5, 10)], [pinza(0.5, 5)], [pinza(0.5, 5)]])
    assert estado(ev, "brusquedad_pinza").startswith("por debajo"), ev["indicadores"]["brusquedad_pinza"]
    assert estado(ev, "excursion_pinza") == "dentro de la variación normal"


@prueba
def varias_tomas_en_una_sesion_usan_la_mediana():
    ev = cp.evolucion([[puno(80, ruido=0), puno(80, ruido=0), puno(20, ruido=0)]])
    assert abs(ev["indicadores"]["cierre_dedos_deg"]["serie"][0] - 80) < 0.01


@prueba
def sesion_sin_ese_ejercicio_queda_vacia():
    ev = cp.evolucion([[puno(80)], [pinza(0.5, 10)], [puno(80)]])
    assert ev["indicadores"]["cierre_dedos_deg"]["serie"][1] is None


@prueba
def resultados_raros_no_rompen_nada():
    ev = cp.evolucion([[{"exercise": "full_fist", "summary": None}], [None], [], [{"exercise": "otro"}]])
    assert ev == {"indicadores": {}}, ev


if __name__ == "__main__":
    fallas = 0
    for f in PRUEBAS:
        try:
            f()
            print("ok   ", f.__name__)
        except AssertionError as e:
            fallas += 1
            print("FALLA", f.__name__, e)
    print("\ntodas las pruebas pasan" if not fallas else f"\n{fallas} de {len(PRUEBAS)} fallan")
