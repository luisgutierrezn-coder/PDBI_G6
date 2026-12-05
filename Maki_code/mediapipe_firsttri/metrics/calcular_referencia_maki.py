"""MaKi · Cuánto varía cada indicador entre días en personas sanas medidas con MaKi → referencia_maki.json.

Con eso la franja de variación normal (emg_progreso.py, camara_progreso.py) deja de depender de GrabMyo (otro
equipo) y de los pisos puestos a ojo para la cámara. Cómo medir: PROTOCOLO_REFERENCIA_MAKI.md.

Uso, desde mediapipe_firsttri (la base de la app se abre solo para leer):
    python -m metrics.calcular_referencia_maki --listar
    python -m metrics.calcular_referencia_maki --pacientes 4 7 9              # muestra el resultado
    python -m metrics.calcular_referencia_maki --pacientes 4 7 9 --escribir   # y lo guarda

Cómo calcula:
  - cada sesión se lee igual que en la pantalla de Progreso (mismas funciones del servidor; las de señal débil
    no entran)
  - por persona y día cuenta UNA sesión, la última del día (la práctica del primer día queda fuera si se hace
    antes). Varias sesiones el mismo día no sirven: no cambian los electrodos ni la piel, y achican la variación.
  - σ = variación entre días de cada persona, juntada entre personas (en escala log si el indicador es log)
  - con pocos datos σ puede estar muy por debajo del real (con 5 días: entre 0.6 y 2.9 veces), así que se usa
    su límite superior de confianza al 90 %: con pocos datos la franja queda ancha y se angosta al medir más
  - solo entran personas con 3 días o más, y un indicador solo se guarda con 4 grados de libertad o más
    (por ejemplo, 2 personas × 3 días, o 1 persona × 5 días)
  - --mismo-dia (provisional): si todavía no hay días suficientes, usa la variación entre sesiones del MISMO día
    × --margen (1.25 por defecto). Sirve para no quedarse con GrabMyo mientras se mide entre días, pero esa
    variación es menor que la de entre días: cuando haya días suficientes, se vuelve a correr sin --mismo-dia.
    Ejemplo (2026-11-27, 5 sesiones de un voluntario en una tarde, solo EMG):
        python -m metrics.calcular_referencia_maki --pacientes 4 --mismo-dia --solo emg --escribir
El archivo no guarda nombres ni identificadores: solo σ y cuántas personas y días hubo.
"""
import argparse
import json
import os
import sqlite3
import sys
from datetime import date

import numpy as np
from scipy.stats import chi2

from metrics import camara_progreso, emg_metrics, emg_progreso

DIAS_MIN = 3
GL_MIN = 4
CONFIANZA = 0.90
Z = 1.96
N_BASE = 3


def base_app():
    return os.path.join(os.environ.get("APPDATA", ""), "MaKi", "maki_database.db")


def abrir(ruta):
    c = sqlite3.connect(f"file:{ruta}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    return c


def info_indicadores():
    """{clave: {"nombre", "unidad", "log", "actual": (σ que se usa hoy, de dónde sale)}}"""
    ref = emg_progreso.cargar_referencia()["indicadores"]
    salida = {}
    for clave, ind in emg_progreso.INDICADORES.items():
        sem = ref.get(ind.get("sem_grabmyo"), {}).get("sem") if ind["log"] else None
        salida[clave] = {"nombre": ind["nombre"], "unidad": ind["unidad"], "log": ind["log"],
                         "actual": (sem, "GrabMyo") if sem else (None, "sus repeticiones")}
    for clave, ind in camara_progreso.INDICADORES.items():
        salida[clave] = {"nombre": ind["nombre"], "unidad": ind["unidad"], "log": ind["log"],
                         "actual": (ind["piso"], "piso provisional")}
    return salida


def valores_por_sesion(c, paciente):
    """[(día, valores)] de un paciente, de la sesión más antigua a la más nueva, leídas como en Progreso."""
    terapias = c.execute("SELECT id, session_date FROM therapy_sessions WHERE patient_id = ? ORDER BY session_date",
                         (paciente,)).fetchall()
    salida = []
    for t in terapias:
        filas = c.execute("SELECT result_json FROM sessions WHERE therapy_session_id = ? AND session_type = 'real'",
                          (t["id"],)).fetchall()
        if not filas:
            continue
        resultados = []
        for f in filas:
            try:
                r = json.loads(f["result_json"])
            except (TypeError, ValueError):
                continue
            if isinstance(r, dict):
                resultados.append(r)
        valores = {}
        for r in resultados:
            v, _ = emg_metrics.indicadores(r.get("emg"))
            valores.update(v)
        calib = {k["channel"]: {"reposo_mv": k["rest_mv"], "mvc_mv": k["mvc_mv"]} for k in
                 c.execute("SELECT channel, rest_mv, mvc_mv FROM emg_calibrations WHERE therapy_session_id = ?",
                           (t["id"],))}
        valores.update(emg_metrics.fuerza_maxima(calib)[0])
        cam, _ = camara_progreso.valores_sesion([{"exercise": r.get("exercise"), "summary": r.get("summary"),
                                                  "repetitions": r.get("repetitions")} for r in resultados])
        valores.update(cam)
        salida.append((t["session_date"][:10], valores))
    return salida


def _junta(grupos):
    """Varianza juntada de varios grupos (cada uno, una lista de valores ya transformados)."""
    pares = [(np.var(g, ddof=1), len(g) - 1) for g in grupos if len(g) >= 2]
    gl = sum(b for _, b in pares)
    return (float(np.sqrt(sum(a * b for a, b in pares) / gl)), gl) if gl else (None, 0)


def calcular(personas, info, mismo_dia_ok=False, margen=1.25):
    """personas: [[(día, valores), ...] por persona] → {clave: resultado}; "sigma_usado" solo si alcanza."""
    salida = {}
    for clave, ind in info.items():
        ida = np.log if ind["log"] else (lambda x: x)
        entre, mismo_dia, dias, quienes = [], [], 0, 0
        quienes_dia = 0
        for sesiones in personas:
            por_dia = {}
            for dia, valores in sesiones:
                x = valores.get(clave)
                if x is not None and (x > 0 or not ind["log"]):
                    por_dia.setdefault(dia, []).append(float(ida(x)))
            del_dia = [v for v in por_dia.values() if len(v) >= 2]
            mismo_dia += del_dia
            quienes_dia += bool(del_dia)
            ultimos = [v[-1] for v in por_dia.values()]
            if len(ultimos) >= DIAS_MIN:
                entre.append(ultimos)
                dias += len(ultimos)
                quienes += 1
        sigma, gl = _junta(entre)
        sigma_dia, gl_dia = _junta(mismo_dia)
        fila = {"log": ind["log"], "personas": quienes, "dias": dias, "gl": gl,
                "sigma": sigma, "mismo_dia_sigma": sigma_dia, "mismo_dia_gl": gl_dia}
        if sigma is not None and gl >= GL_MIN:
            fila["sigma_usado"] = sigma * float(np.sqrt(gl / chi2.ppf(1 - CONFIANZA, gl)))
        elif mismo_dia_ok and sigma_dia is not None and gl_dia >= GL_MIN:
            n = sum(len(v) for v in mismo_dia)
            fila["sigma_usado"] = sigma_dia * margen
            fila["origen"] = (f"provisional: variación en un mismo día medida con MaKi ({quienes_dia} persona"
                              f"{'s' if quienes_dia != 1 else ''}, {n} sesiones) + {round((margen - 1) * 100)} %")
        salida[clave] = fila
    return salida


def margen_txt(sigma, ind):
    if sigma is None:
        return "—"
    m = Z * sigma * np.sqrt(1 + 1 / N_BASE)
    if ind["log"]:
        return f"{np.expm1(-m) * 100:+.0f}% a {np.expm1(m) * 100:+.0f}%"
    return f"±{m:.2f} {ind['unidad']}".strip()


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--base", default=base_app(), help="base de la app (por defecto la de esta laptop)")
    ap.add_argument("--listar", action="store_true", help="lista los pacientes con sus sesiones y días")
    ap.add_argument("--pacientes", type=int, nargs="+", help="ids de los voluntarios SANOS")
    ap.add_argument("--escribir", action="store_true", help="guarda referencia_maki.json")
    ap.add_argument("--mismo-dia", action="store_true",
                    help="provisional: sin días suficientes, usa la variación del mismo día × --margen")
    ap.add_argument("--margen", type=float, default=1.25, help="margen para --mismo-dia (1.25 = +25 %%)")
    ap.add_argument("--solo", choices=["emg", "camara", "todo"], default="todo", help="qué indicadores calcular")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    c = abrir(a.base)

    if a.listar or not a.pacientes:
        print("id  paciente                       sesiones  días distintos")
        for p in c.execute("SELECT id, name, surname FROM patients ORDER BY id"):
            s = valores_por_sesion(c, p["id"])
            print(f"{p['id']:<3} {(p['name'] + ' ' + p['surname'])[:30]:30s} {len(s):>8}  {len({d for d, _ in s}):>14}")
        if not a.pacientes:
            print("\nElige solo voluntarios sanos: --pacientes <id> <id> ...")
        return

    info = info_indicadores()
    if a.solo != "todo":
        de = emg_progreso.INDICADORES if a.solo == "emg" else camara_progreso.INDICADORES
        info = {k: v for k, v in info.items() if k in de}
    personas = [valores_por_sesion(c, p) for p in a.pacientes]
    res = calcular(personas, info, mismo_dia_ok=a.mismo_dia, margen=a.margen)

    print(f"{len(personas)} voluntario(s). Cuenta 1 sesión por persona y día (la última); hacen falta "
          f"≥{DIAS_MIN} días por persona y ≥{GL_MIN} grados de libertad.\n")
    print(f"{'indicador':40s} {'pers':>4} {'días':>4}  {'franja con MaKi':>22}  {'referencia de hoy':>22}  mismo día (info)")
    for clave, r in res.items():
        ind = info[clave]
        if not r["dias"] and r["mismo_dia_sigma"] is None:
            continue
        actual, de = ind["actual"]
        nueva = margen_txt(r.get("sigma_usado"), ind) if "sigma_usado" in r else "faltan días"
        if "origen" in r:
            nueva += " *"
        print(f"{ind['nombre'][:40]:40s} {r['personas']:>4} {r['dias']:>4}  {nueva:>22}  "
              f"{margen_txt(actual, ind) + ' (' + de + ')' if actual else de:>22}  {margen_txt(r['mismo_dia_sigma'], ind)}")

    if any("origen" in r for r in res.values()):
        print()
        print(f"* provisional: variación del mismo día × {a.margen:g} (todavía no hay días suficientes)")
    listos = {k: {kk: (round(v, 5) if isinstance(v, float) else v) for kk, v in r.items()}
              for k, r in res.items() if "sigma_usado" in r}
    if not listos:
        print("\nNingún indicador tiene datos de días suficientes: no se escribe nada (la app sigue con GrabMyo y "
              "los pisos de la cámara).")
        return
    if not a.escribir:
        print(f"\n{len(listos)} indicador(es) listos. Agrega --escribir para guardarlos en referencia_maki.json.")
        return
    fuente = ("MaKi, voluntarios sanos, variación entre días (calcular_referencia_maki.py)" if not a.mismo_dia else
              f"MaKi, voluntarios sanos; provisional con la variación del mismo día × {a.margen:g} donde faltan días")
    salida = {"fuente": fuente,
              "fecha": date.today().isoformat(), "confianza": CONFIANZA, "dias_min": DIAS_MIN, "gl_min": GL_MIN,
              "personas": max(r["personas"] for r in listos.values()) or len(personas), "indicadores": listos}
    with open(emg_progreso.REFERENCIA_MAKI, "w", encoding="utf-8") as f:
        json.dump(salida, f, ensure_ascii=False, indent=1)
    print(f"\nGuardado {emg_progreso.REFERENCIA_MAKI} ({len(listos)} indicadores). El servidor lo lee en cada "
          f"cálculo: no hace falta reiniciarlo.")


if __name__ == "__main__":
    main()
