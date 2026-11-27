"""Prueba mejora.py con sesiones inventadas de dos pacientes. Uso: python probar_mejora.py"""
import json
import os
import tempfile

import numpy as np

import mejora as m


def toma(carpeta, niveles, cierre, apertura, numero=1):
    """Una toma de fuerza como la guarda la app: reposo, referencias, cerrar y abrir (2 repeticiones),
    y angulos.csv con el cierre del puño que ve la cámara. niveles: gesto → (flexores, extensores) en mV."""
    os.makedirs(carpeta)
    pasos, t = [], 5.0
    for g in ("reposo", "ref_flexores", "ref_extensores", "cerrar", "abrir"):
        for rep in ((1,) if g.startswith("ref_") else (1, 2)):
            pasos.append({"inicio_s": t, "fin_s": t + 5, "gesto": g, "repeticion": rep})
            t += 10
    emg, mano = ["t_s,placa,gesto,repeticion,flexores,extensores,sueltos"], ["t_s,gesto,repeticion,mano,cierre_pct"]
    rng = np.random.default_rng(numero)
    for k in range(int(t * 50)):
        ts = k / 50
        p = next((p for p in pasos if p["inicio_s"] <= ts < p["fin_s"]), None)
        g = p["gesto"] if p else "reposo"
        f, e = niveles.get(g, niveles["reposo"])
        emg.append(f"{ts:.3f},1,{g if p else ''},{p['repeticion'] if p else 0},"
                   f"{f * (1 + .05 * rng.standard_normal()):.2f},{e * (1 + .05 * rng.standard_normal()):.2f},0")
        if k % 2 == 0:
            c = cierre if g == "cerrar" else (100 - apertura if g == "abrir" else 20)
            mano.append(f"{ts:.3f},{g if p else ''},0,derecha,{c:.1f}")
    open(os.path.join(carpeta, "datos.csv"), "w").write("\n".join(emg) + "\n")
    open(os.path.join(carpeta, "angulos.csv"), "w").write("\n".join(mano) + "\n")
    json.dump({"numero": numero, "modo": "fuerza", "reps": 2, "completa": True, "canales": ["flexores", "extensores"],
               "protocolo": pasos, "calibracion": {}}, open(os.path.join(carpeta, "toma.json"), "w"))


def sesiones(base, plan):
    """plan: por sesión, (niveles, cierre, apertura). Dos tomas por sesión (con ruido distinto)."""
    out = []
    with tempfile.TemporaryDirectory() as raiz:
        for i, (niveles, cierre, apertura) in enumerate(plan):
            tomas = []
            for n in (1, 2):
                c = os.path.join(raiz, f"s{i}", f"toma_{n}")
                toma(c, niveles, cierre, apertura, numero=10 * i + n)
                tomas.append(m.indicadores_toma(c))
            out.append(tomas)
    return out


REPOSO = (5, 5)
REF = {"ref_flexores": (40, 8), "ref_extensores": (8, 40)}


def probar_paciente_que_ya_mueve_y_se_vuelve_eficiente():
    # completa el gesto (90% de cierre y apertura) y, con las sesiones, lo hace con la MITAD de activación
    plan = [({"reposo": REPOSO, **REF, "cerrar": (200, 30), "abrir": (30, 160)}, 90, 90)] * 3
    plan += [({"reposo": REPOSO, **REF, "cerrar": (100, 30), "abrir": (30, 80)}, 90, 90)] * 2
    r = m.evolucion(sesiones(None, plan))
    assert r["nivel"] == "medio_alto", r["nivel_por_que"]
    ind = r["indicadores"]
    assert ind["activacion_cerrar_ref"]["estado"] == "bajó"          # antes esto habría sido "retroceso"
    assert ind["eficiencia_cerrar"]["estado"] == "mejora"            # mismo cierre con la mitad del esfuerzo
    assert ind["eficiencia_abrir"]["estado"] == "mejora"
    # la cámara todavía no tiene margen (falta medir sanos) y aquí sus tomas no varían: no se califica
    assert ind["cierre_pct"]["estado"] in ("sin cambio claro", "sin margen")


def probar_paciente_que_casi_no_mueve_y_activa_mas():
    # no completa el gesto (30% de cierre) y con las sesiones activa el triple
    plan = [({"reposo": REPOSO, **REF, "cerrar": (30, 12), "abrir": (12, 25)}, 30, 25)] * 3
    plan += [({"reposo": REPOSO, **REF, "cerrar": (90, 12), "abrir": (12, 75)}, 55, 45)] * 2
    r = m.evolucion(sesiones(None, plan))
    assert r["nivel"] == "bajo", r["nivel_por_que"]
    ind = r["indicadores"]
    assert ind["activacion_cerrar_mv"]["estado"] == "mejora"          # en nivel bajo, activar más es mejora
    assert ind["cierre_pct"]["estado"] == "sin margen"                # sube, pero la cámara aún no tiene margen


def probar_una_sola_sesion_fuera_es_posible():
    plan = [({"reposo": REPOSO, **REF, "cerrar": (200, 30), "abrir": (30, 160)}, 90, 90)] * 4
    plan += [({"reposo": REPOSO, **REF, "cerrar": (100, 30), "abrir": (30, 80)}, 90, 90)]
    r = m.evolucion(sesiones(None, plan))
    assert r["indicadores"]["eficiencia_cerrar"]["estado"] == "posible mejora"


def probar_referencia_que_no_activa_no_cuenta():
    with tempfile.TemporaryDirectory() as raiz:
        c = os.path.join(raiz, "t")
        toma(c, {"reposo": REPOSO, "ref_flexores": (6, 5), "ref_extensores": (5, 40),
                 "cerrar": (200, 30), "abrir": (30, 160)}, 90, 90)
        r = m.indicadores_toma(c)
    assert "activacion_cerrar_ref" not in r and "eficiencia_cerrar" not in r   # la botella no activó: no se divide
    assert "activacion_abrir_ref" in r and abs(r["activacion_abrir_ref"] - 4) < 0.3


if __name__ == "__main__":
    for prueba in (probar_paciente_que_ya_mueve_y_se_vuelve_eficiente, probar_paciente_que_casi_no_mueve_y_activa_mas,
                   probar_una_sola_sesion_fuera_es_posible, probar_referencia_que_no_activa_no_cuenta):
        prueba()
        print("ok ·", prueba.__name__)
