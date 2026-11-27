"""MaKi · Revisa una sesión guardada por la app para ajustar parámetros.

Carpetas de la app (versión 0.4): <paciente>/<sesión>/toma_NN_<modo>/ con datos.csv y toma.json.
Las sesiones de la versión 0.3 (datos.csv suelto en la carpeta de la sesión) se leen como una sola toma.

Por cada toma muestra: calibración, datos por segundo y electrodos sueltos; por gesto o tarea, el % del máximo
de cada canal, el tiempo de reacción y si el agarre se mantiene hasta el final. Con varias tomas, además,
cuánto cambia el mismo gesto de una toma a otra (repetibilidad).
    python leer_sesion_app.py                  (la última sesión de P01, todas sus tomas)
    python leer_sesion_app.py --paciente P02
    python leer_sesion_app.py --carpeta "C:\\...\\maki_sesiones_app\\P01\\2026-11-05_19-30-12"   (sesión o toma)
"""
import argparse
import json
import os

import numpy as np
import pandas as pd

CARPETA = os.path.join(os.environ.get("USERPROFILE", "."), "datos", "maki_sesiones_app")
# músculo que hace cada gesto de fuerza; en las tareas se usa el que más trabaja
PRINCIPAL = {"cerrar": "flexores", "abrir": "extensores", "pinza": "muneca"}


def ultima(paciente, base=CARPETA):
    carpeta = os.path.join(base, paciente)
    sesiones = sorted(d for d in os.listdir(carpeta) if os.path.exists(os.path.join(carpeta, d, "sesion.json")))
    if not sesiones:
        raise SystemExit(f"No hay sesiones guardadas de {paciente} en {carpeta}.")
    return os.path.join(carpeta, sesiones[-1])


def tomas_de(carpeta):
    """Carpetas de las tomas de una sesión (o la misma carpeta si ya es una toma o es de la versión 0.3)."""
    if os.path.exists(os.path.join(carpeta, "toma.json")):
        return [carpeta]
    tomas = sorted(os.path.join(carpeta, d) for d in os.listdir(carpeta)
                   if d.startswith("toma_") and os.path.exists(os.path.join(carpeta, d, "toma.json")))
    if not tomas and os.path.exists(os.path.join(carpeta, "datos.csv")):
        return [carpeta]
    return tomas


def leer(carpeta):
    propio = os.path.join(carpeta, "toma.json")
    with open(propio if os.path.exists(propio) else os.path.join(carpeta, "sesion.json"), encoding="utf-8") as f:
        meta = json.load(f)
    datos = pd.read_csv(os.path.join(carpeta, "datos.csv"))
    pasos = pd.DataFrame(meta["protocolo"])
    return meta, datos, pasos


def porcentaje(mv, cal):
    if not cal or cal.get("mvc_mV") in (None, 0):
        return np.nan
    return max(mv - cal["reposo_mV"], 0) / (cal["mvc_mV"] - cal["reposo_mV"]) * 100


def reaccion(t, mv, inicio, umbral):
    """Segundos desde la orden hasta que el canal pasa su umbral por primera vez (NaN si nunca)."""
    arriba = np.flatnonzero((t >= inicio) & (mv > umbral))
    return float(t[arriba[0]] - inicio) if arriba.size else np.nan


def analizar(meta, datos, pasos):
    canales, cal = meta["canales"], meta["calibracion"]
    filas = []
    for _, p in pasos.iterrows():
        tramo = datos[(datos.t_s >= p.inicio_s) & (datos.t_s < p.fin_s)]
        for c in canales:
            serie = tramo[["t_s", c]].dropna()
            if len(serie) < 10:
                continue
            t, mv = serie.t_s.to_numpy(), serie[c].to_numpy()
            dur = p.fin_s - p.inicio_s
            tercios = [mv[(t >= p.inicio_s + k * dur / 3) & (t < p.inicio_s + (k + 1) * dur / 3)].mean() for k in range(3)]
            filas.append({"gesto": p.gesto, "rep": p.repeticion, "canal": c,
                          "pct": porcentaje(np.median(mv[t >= p.inicio_s + min(2, dur / 3)]), cal.get(c)),
                          "reaccion_s": reaccion(t, mv, p.inicio_s, (cal.get(c) or {}).get("umbral_mV", np.inf)),
                          "final_vs_medio": tercios[2] / tercios[1] if tercios[1] > 0 else np.nan})
    return pd.DataFrame(filas)


def principal(tabla, gesto):
    """El canal que hace el gesto (fuerza) o el que más trabaja (tareas)."""
    d = tabla[tabla.gesto == gesto]
    if gesto in PRINCIPAL:
        return PRINCIPAL[gesto] if PRINCIPAL[gesto] in set(d.canal) else None
    medias = d.groupby("canal").pct.median().dropna()
    return medias.idxmax() if len(medias) else None


def informe_toma(carpeta):
    meta, datos, pasos = leer(carpeta)
    print(f"\n##### Toma {meta.get('numero', 1)} · {meta['modo']} · {meta['reps']} repeticiones"
          f"{' · INCOMPLETA' if meta.get('completa') is False else ''}{' · SIMULADA' if meta.get('simulado') else ''}")
    print("=== Calibración ===")
    for c in meta["canales"]:
        k = meta["calibracion"].get(c) or {}
        mvc = k.get("mvc_mV")
        veces = f"{mvc / k['reposo_mV']:.0f}×" if mvc else "sin máximo"
        print(f"  {c:11s} reposo {k.get('reposo_mV', float('nan')):6.1f} mV · máximo {mvc if mvc else '—'} mV ({veces}) · {k.get('calidad', '')}")

    print("=== Calidad de la grabación ===")
    for placa, d in datos.groupby("placa"):
        dur = d.t_s.max() - d.t_s.min()
        print(f"  placa {placa}: {len(d)} datos en {dur:.0f} s = {len(d) / dur:.1f} datos/s · "
              f"con electrodo suelto: {(d.sueltos > 0).mean() * 100:.0f}% del tiempo")
    preparacion = datos[datos.t_s < pasos.inicio_s.min()]
    if len(preparacion) > 20:
        print("  reposo en la preparación: " + " · ".join(
            f"{c} {preparacion[c].median():.1f} mV" for c in meta["canales"] if c in preparacion))

    tabla = analizar(meta, datos, pasos)
    if tabla.empty:
        print("No hay datos dentro de los pasos del protocolo.")
        return tabla
    print("=== % del máximo de cada canal (mediana de las repeticiones) ===")
    pct = tabla.pivot_table(index="gesto", columns="canal", values="pct", aggfunc="median")
    print(pct.reindex([g for g in pasos.gesto.unique() if g in pct.index]).round(0).to_string())

    print("=== Lo que sirve para ajustar parámetros ===")
    for gesto in tabla.gesto.unique():
        c = principal(tabla, gesto)
        if gesto == "reposo" or c is None:
            continue
        e = tabla[(tabla.gesto == gesto) & (tabla.canal == c)]
        print(f"  {gesto:10s} ({c}): reacción {e.reaccion_s.median():.1f} s · final/medio {e.final_vs_medio.median():.2f}")
    reac = tabla[tabla.gesto != "reposo"].reaccion_s.dropna()
    if len(reac):
        print(f"  Reacción: mediana {reac.median():.1f} s, máximo {reac.max():.1f} s. "
              f"Las ventanas empiezan a los 1 s (fuerza) y 2 s (tareas): "
              f"{'bien' if reac.quantile(0.8) < 1.5 else 'conviene empezar más tarde'}.")
    caida = tabla[tabla.gesto != "reposo"].final_vs_medio.dropna()
    if len(caida):
        print(f"  Final/medio: mediana {caida.median():.2f} "
              f"({'se mantiene hasta el final' if caida.median() > 0.85 else 'se suelta o se cansa antes de terminar: acortar la ventana'}).")
    informe_mano(carpeta, pasos)
    tabla["toma"] = meta.get("numero", 1)
    tabla["completa"] = meta.get("completa", True)
    return tabla


def informe_mano(carpeta, pasos):
    """Si la toma se hizo con la cámara + MediaPipe (angulos.csv): qué hizo la mano en cada gesto o tarea."""
    ruta = os.path.join(carpeta, "angulos.csv")
    if not os.path.exists(ruta):
        return None
    mano = pd.read_csv(ruta)
    if mano.empty:
        return None
    print("=== La mano según la cámara (MediaPipe; mediana desde 1 s después de la orden) ===")
    dt = mano.t_s.diff().median()
    print(f"  {len(mano)} lecturas, {1 / dt:.0f} por segundo · mano vista {mano.cierre_pct.notna().mean() * 100:.0f}% del tiempo")
    filas = []
    for gesto in pasos.gesto.unique():
        ventana = pd.concat([mano[(mano.t_s >= p.inicio_s + 1) & (mano.t_s < p.fin_s)]
                             for _, p in pasos[pasos.gesto == gesto].iterrows()])
        if ventana.empty:
            continue
        filas.append({"gesto": gesto, "vista_%": ventana.cierre_pct.notna().mean() * 100,
                      **{c: ventana[c].median() for c in ("cierre_pct", "pinza_mm", "indice_mcp", "indice_pip", "pulgar_ip")}})
    resumen = pd.DataFrame(filas).set_index("gesto") if filas else pd.DataFrame()
    if len(resumen):
        print(resumen.round(0).to_string())
    return resumen


def informe(carpeta):
    tomas = tomas_de(carpeta)
    if not tomas:
        raise SystemExit(f"No hay tomas en {carpeta}.")
    print(f"Sesión: {carpeta} · {len(tomas)} toma(s)")
    tablas = [t for t in (informe_toma(c) for c in tomas) if not t.empty]
    todas = pd.concat(tablas) if tablas else pd.DataFrame()
    completas = todas[todas.completa] if len(todas) else todas
    if len(completas) and completas.toma.nunique() >= 2:
        print("\n##### Entre tomas (repetibilidad: cuánto cambia el mismo gesto de una toma a otra)")
        for gesto in completas.gesto.unique():
            c = principal(completas, gesto)
            if gesto == "reposo" or c is None:
                continue
            por_toma = completas[(completas.gesto == gesto) & (completas.canal == c)].groupby("toma").pct.median().dropna()
            if len(por_toma) >= 2:
                cv = por_toma.std() / por_toma.mean() if por_toma.mean() > 0 else np.nan
                print(f"  {gesto:10s} ({c}): " + " · ".join(f"toma {k} {v:.0f}%" for k, v in por_toma.items())
                      + f" → varía {cv * 100:.0f}% ({'repetible' if cv < 0.15 else 'variable: revisar la banda o la orden'})")
    return todas


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Revisa una sesión guardada por la app")
    ap.add_argument("--carpeta")
    ap.add_argument("--paciente", default="P01")
    op = ap.parse_args()
    informe(op.carpeta or ultima(op.paciente))
