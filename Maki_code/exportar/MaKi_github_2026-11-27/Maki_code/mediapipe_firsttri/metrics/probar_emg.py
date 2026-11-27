"""Pruebas de emg_metrics.py y emg_progreso.py con pacientes inventados (no usa datos de nadie).

Cada caso tiene un resultado que se sabe de antemano. Uso, desde mediapipe_firsttri:
    python -m metrics.probar_emg
Debe terminar con "todas las pruebas pasan".
"""
import math

import numpy as np

from metrics import calcular_referencia_maki as crm
from metrics import emg_metrics, emg_progreso

# Las pruebas no dependen de si ya existe referencia_maki.json: sin archivo, se usa GrabMyo
emg_progreso.REFERENCIA_MAKI = "no_existe_referencia_maki.json"
FS = 50          # datos/s, como manda la placa
REF = emg_progreso.cargar_referencia()
SEM_CERRAR = REF["indicadores"]["amplitud_cerrar"]["sem"]
DENTRO = "dentro de la variación normal"


def toma(reposo, gesto, reps=5, ruido=0.1, sueltos_en=(), movimiento=None, semilla=0, mvc=None,
         ejercicio="full_fist", canales=("flexores", "extensores")):
    """Una toma (posicionamiento 3 s + repeticiones de 5 s) → resultado de emg_metrics.calcular."""
    rng = np.random.default_rng(semilla)
    muestras, segmentos, t = [], [], 1000.0

    def tramo(nivel, dur, suelto=False):
        nonlocal t
        inicio = t
        for _ in range(int(dur * FS)):
            f = max(0.1, nivel * (1 + ruido * rng.standard_normal()))
            valores = {c: (f if c in ("flexores", "muneca") else 0.3 * f) for c in canales}
            muestras.append((t, (t - 1000.0) * 1000, valores, 1 if suelto else 0))
            t += 1 / FS
        return inicio, t

    i, f = tramo(reposo, 3)
    segmentos.append({"fase": "posicionamiento", "rep": None, "inicio": i, "fin": f})
    for rep in range(1, reps + 1):
        i, f = tramo(gesto, 5, suelto=rep in sueltos_en)
        segmentos.append({"fase": "ejecucion", "rep": rep, "inicio": i, "fin": f})
    mvc = mvc or max(1.25 * gesto, 25 * reposo)          # por defecto, una calibración con buena señal
    cal = {c: {"reposo_mv": reposo, "umbral_mv": 2 * reposo, "mvc_mv": mvc} for c in canales}
    datos = {"placa": {"canales": list(canales), "muestras": muestras, "calibracion": cal}}
    mov = None if movimiento is None else {rep: movimiento for rep in range(1, reps + 1)}
    return emg_metrics.calcular(ejercicio, datos, segmentos, mov)


def sesion(gesto, reposo=5.0, semilla=0, **kw):
    r = toma(reposo, gesto, semilla=semilla, **kw)
    v, p = emg_metrics.indicadores(r)
    return {"valores": v, "reps": p, "avisos": emg_metrics.avisos(r)}


def evolucion(niveles, reposo=5.0, **kw):
    return emg_progreso.evolucion([sesion(g, reposo=reposo, semilla=n, **kw) for n, g in enumerate(niveles)])


def estado(ev, clave="activacion_cerrar_mv"):
    return ev["indicadores"][clave]["estado"]


PRUEBAS = []


def prueba(f):
    PRUEBAS.append(f)
    return f


@prueba
def sin_pct_mvc_en_la_evolucion():
    v, p = emg_metrics.indicadores(toma(5, 100))
    assert not any("pct_mvc" in k for k in list(v) + list(p)), v
    assert not any("pct_mvc" in k for k in emg_progreso.INDICADORES)


@prueba
def la_amplitud_es_el_promedio_de_la_ventana_estable():
    r = toma(5, 100, ruido=0.0)["resumen"]
    assert abs(r["activacion_mv"] - 100) < 0.5, r


@prueba
def la_franja_es_la_de_grabmyo():
    ev = evolucion([100, 100, 100, 100], ruido=0.0)
    lo, hi = ev["indicadores"]["activacion_cerrar_mv"]["franja"]
    margen = 1.96 * SEM_CERRAR * math.sqrt(1 + 1 / 3)
    assert abs(math.log(hi / 100) - margen) < 0.01 and abs(math.log(100 / lo) - margen) < 0.01, (lo, hi)


@prueba
def armando_linea_base_con_3_sesiones():
    assert estado(evolucion([100, 100, 100])) == "armando línea base"


@prueba
def sin_cambio_queda_dentro():
    assert estado(evolucion([100, 100, 100, 105, 95, 102])) == DENTRO


@prueba
def un_cambio_dentro_del_margen_queda_dentro():
    """+80% está dentro del margen de cerrar (+120% con 3 sesiones de base)."""
    assert estado(evolucion([100, 100, 100, 180, 180])) == DENTRO


@prueba
def nunca_dice_mejora_ni_retroceso():
    """El criterio es del terapeuta: el estado solo dice dónde quedó el valor."""
    for niveles in ([100, 100, 100, 250, 250], [100, 100, 100, 35, 35], [100, 100, 100, 100, 250]):
        for ind in evolucion(niveles)["indicadores"].values():
            assert not any(p in ind["estado"] for p in ("mejora", "retroceso", "subió", "bajó")), ind["estado"]


@prueba
def por_encima_cuenta_las_sesiones_seguidas():
    assert estado(evolucion([100, 100, 100, 100, 250])) == "por encima de la variación normal"
    assert estado(evolucion([100, 100, 100, 250, 250])) == "por encima de la variación normal (2 sesiones seguidas)"


@prueba
def por_debajo_tambien_si_deja_de_activar():
    """35 mV no llega a 2× el reposo (30 → 60), pero se registra igual: la caída se ve."""
    ev = evolucion([100, 100, 100, 35, 35], reposo=30)
    assert ev["indicadores"]["activacion_cerrar_mv"]["serie"][3] is not None
    assert estado(ev) == "por debajo de la variación normal (2 sesiones seguidas)", estado(ev)


@prueba
def una_vuelta_a_la_base_queda_dentro():
    assert estado(evolucion([100, 100, 100, 250, 100])) == DENTRO


@prueba
def sesion_con_senal_debil_no_entra_y_avisa():
    """Como una sesión real de prueba: la MVC llegó a 16× el reposo. No entra a la línea base y queda el aviso."""
    sesiones = [sesion(100, semilla=0), sesion(100, semilla=1), sesion(100, reposo=30, mvc=480, semilla=2),
                sesion(100, semilla=3), sesion(100, semilla=4)]
    ev = emg_progreso.evolucion(sesiones)
    ind = ev["indicadores"]["activacion_cerrar_mv"]
    assert ind["serie"][2] is None, ind["serie"]
    assert ind["estado"] == DENTRO, ind["estado"]          # 4 válidas: base = sesiones 1, 2 y 4; se compara la 5
    assert any("señal débil" in a for a in ev["avisos"][2]), ev["avisos"]


@prueba
def fuerza_maxima_sale_de_la_calibracion_y_filtra_la_debil():
    v, avisos = emg_metrics.fuerza_maxima({"flexores": {"reposo_mv": 5.2, "mvc_mv": 714},
                                           "extensores": {"reposo_mv": 142, "mvc_mv": 400}})
    assert v == {"fuerza_maxima_flexores": 714.0}, v
    assert len(avisos) == 1 and "extensores" in avisos[0] and "débil" in avisos[0], avisos


@prueba
def fuerza_maxima_tiene_franja_de_grabmyo():
    sesiones = [{"valores": emg_metrics.fuerza_maxima({"flexores": {"reposo_mv": 5, "mvc_mv": m}})[0]}
                for m in (700, 600, 650, 640)]
    ind = emg_progreso.evolucion(sesiones)["indicadores"]["fuerza_maxima_flexores"]
    assert ind["estado"] == DENTRO and "GrabMyo" in ind["margen_origen"], ind


@prueba
def pinza_sin_electrodo_de_muneca_no_usa_los_flexores():
    r = toma(5, 100, ejercicio="pinch_index", canales=("flexores", "extensores"))
    assert r["disponible"] is False and "muñeca" in r["motivo"], r
    assert emg_metrics.avisos(r) == ["EMG: sin electrodo de muñeca en esta sesión"]


@prueba
def pinza_guardada_con_flexores_tampoco_entra():
    """Resultados viejos: la pinza se medía con flexores si faltaba la muñeca."""
    viejo = {"disponible": True, "repeticiones": [], "resumen": {"gesto": "pinza", "canal": "flexores",
                                                                 "activacion_mv": 6.5}}
    assert emg_metrics.indicadores(viejo) == ({}, {})
    assert emg_metrics.avisos(viejo) == ["EMG: sin electrodo de muñeca en esta sesión"]


@prueba
def pinza_con_electrodo_de_muneca_se_mide():
    r = toma(5, 100, ejercicio="pinch_index", canales=("flexores", "extensores", "muneca"))
    assert r["disponible"] and r["resumen"]["canal"] == "muneca", r.get("resumen")
    assert "activacion_pinza_mv" in emg_metrics.indicadores(r)[0]


@prueba
def repeticion_con_electrodo_suelto_no_cuenta():
    r = toma(5, 100, sueltos_en=(2, 4))
    validas = [x for x in r["repeticiones"] if x["valid"]]
    assert len(validas) == 3, [x.get("motivo") for x in r["repeticiones"]]


@prueba
def sin_camara_no_hay_eficiencia():
    v, _ = emg_metrics.indicadores(toma(5, 100))
    assert "eficiencia_cerrar" not in v


@prueba
def con_camara_la_eficiencia_es_movimiento_entre_mv():
    v, _ = emg_metrics.indicadores(toma(5, 100, ruido=0.0, movimiento=90))
    assert abs(v["eficiencia_cerrar"] - 0.9) < 0.01, v


@prueba
def gesto_que_no_activa_igual_se_registra_y_se_marca():
    r = toma(50, 60)
    v, _ = emg_metrics.indicadores(r)
    assert "activacion_cerrar_mv" in v and r["resumen"]["activa"] is False, (v, r["resumen"]["activa"])
    assert toma(5, 100)["resumen"]["activa"] is True


@prueba
def resultados_guardados_antes_del_cambio_tambien_se_filtran():
    """Los resultados viejos no traen calidad_ok: se revisa con su reposo y su MVC."""
    viejo = {"disponible": True, "repeticiones": [], "resumen": {
        "gesto": "cerrar", "canal": "flexores", "reposo_mv": 30.4, "mvc_mv": 484, "origen_reposo": "calibracion",
        "activacion_mv": 14.5}}
    assert emg_metrics.indicadores(viejo) == ({}, {})
    assert "débil" in emg_metrics.avisos(viejo)[0]



@prueba
def con_activacion_baja_no_hay_cocontraccion_ni_movimiento_por_mv():
    """Puño a 2.5 veces el reposo (como en las pruebas del 2026-11-27): los cocientes seguirían al ruido."""
    r = toma(10, 25, movimiento=60)
    v, p = emg_metrics.indicadores(r)
    assert "activacion_cerrar_mv" in v and "cocontraccion_cerrar" not in v and "eficiencia_cerrar" not in v, v
    assert "cocontraccion_cerrar" not in p and "eficiencia_cerrar" not in p, p
    aviso = emg_metrics.avisos(r)
    assert len(aviso) == 1 and "activación baja" in aviso[0] and "co-contracción" in aviso[0], aviso


@prueba
def con_activacion_suficiente_si_hay_cocontraccion_y_movimiento_por_mv():
    r = toma(10, 40, movimiento=60)
    v, _ = emg_metrics.indicadores(r)
    assert "cocontraccion_cerrar" in v and "eficiencia_cerrar" in v, v
    assert emg_metrics.avisos(r) == []


def _ev_ref(maki):
    return emg_progreso.evolucion([sesion(100, semilla=n) for n in range(5)], referencia_maki=maki)


@prueba
def sin_referencia_maki_la_franja_sale_de_grabmyo():
    ind = _ev_ref({})["indicadores"]["activacion_cerrar_mv"]
    assert "GrabMyo" in ind["margen_origen"], ind["margen_origen"]


@prueba
def la_referencia_maki_reemplaza_a_grabmyo():
    maki = {"activacion_cerrar_mv": {"sigma_usado": 0.12, "personas": 3, "dias": 12}}
    con, sin = _ev_ref(maki)["indicadores"]["activacion_cerrar_mv"], _ev_ref({})["indicadores"]["activacion_cerrar_mv"]
    assert "MaKi (3 personas, 12 días)" in con["margen_origen"], con["margen_origen"]
    assert con["franja"][1] - con["franja"][0] < sin["franja"][1] - sin["franja"][0], (con["franja"], sin["franja"])
    # lo que no está en la referencia MaKi sigue con GrabMyo
    otro = emg_progreso.evolucion([sesion(100, semilla=n) for n in range(5)],
                                  referencia_maki={"fuerza_maxima_flexores": maki["activacion_cerrar_mv"]})
    assert "GrabMyo" in otro["indicadores"]["activacion_cerrar_mv"]["margen_origen"]


def _persona(dias, rng, sd=0.1, por_dia=1):
    """Sesiones inventadas: [(día, {"activacion_cerrar_mv": x})], por_dia sesiones cada día."""
    return [(f"2026-12-{d + 1:02d}", {"activacion_cerrar_mv": float(np.exp(np.log(30) + sd * rng.standard_normal()))})
            for d in range(dias) for _ in range(por_dia)]


@prueba
def la_referencia_maki_no_sale_con_un_solo_dia():
    """Como 5 sesiones de un voluntario el 2026-11-27: todas el mismo día, no alcanzan."""
    rng = np.random.default_rng(1)
    r = crm.calcular([_persona(1, rng, por_dia=5)], crm.info_indicadores())["activacion_cerrar_mv"]
    assert "sigma_usado" not in r and r["dias"] == 0 and r["mismo_dia_sigma"] is not None, r


@prueba
def la_referencia_maki_usa_una_sesion_por_dia_y_su_limite_superior():
    rng = np.random.default_rng(2)
    personas = [_persona(5, rng, sd=0.15), _persona(3, rng, sd=0.15, por_dia=2), _persona(2, rng)]
    r = crm.calcular(personas, crm.info_indicadores())["activacion_cerrar_mv"]
    # la de 2 días no entra; la de 3 días cuenta 3 (no 6) sesiones
    assert r["personas"] == 2 and r["dias"] == 8 and r["gl"] == 6, r
    assert r["sigma_usado"] > r["sigma"] > 0, r
    # con muchos días el límite superior se acerca al σ real (0.15)
    rng = np.random.default_rng(3)
    r = crm.calcular([_persona(60, rng, sd=0.15) for _ in range(5)], crm.info_indicadores())["activacion_cerrar_mv"]
    assert abs(r["sigma"] - 0.15) < 0.02 and r["sigma_usado"] / r["sigma"] < 1.1, r


@prueba
def provisional_del_mismo_dia_solo_si_se_pide_y_con_su_margen():
    rng = np.random.default_rng(4)
    personas = [_persona(1, rng, sd=0.2, por_dia=5)]
    info = crm.info_indicadores()
    assert "sigma_usado" not in crm.calcular(personas, info)["activacion_cerrar_mv"]
    r = crm.calcular(personas, info, mismo_dia_ok=True, margen=1.25)["activacion_cerrar_mv"]
    assert abs(r["sigma_usado"] - 1.25 * r["mismo_dia_sigma"]) < 1e-9, r
    assert r["origen"].startswith("provisional") and "+ 25 %" in r["origen"], r["origen"]
    ev = emg_progreso.evolucion([sesion(100, semilla=n) for n in range(5)],
                                referencia_maki={"activacion_cerrar_mv": r})
    assert ev["indicadores"]["activacion_cerrar_mv"]["margen_origen"] == r["origen"]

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
