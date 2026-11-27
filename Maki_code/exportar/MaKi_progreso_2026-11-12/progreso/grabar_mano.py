"""MaKi · Graba la mano con la cámara mientras guía los ejercicios, para calcular los parámetros de progreso.

Guarda cada cuadro (~30 por segundo) con su hora, el ejercicio y la fase que se pedía, los 14 ángulos y los
21 puntos 3D de MediaPipe. No guarda video. Después: python cinematica.py <archivo.csv>
    python grabar_mano.py                    (código P01, 5 repeticiones)
    python grabar_mano.py --codigo T01 --reps 3 --camara 0
Se ve una ventana con la mano y la orden. Esc para salir antes.
Archivos en %USERPROFILE%\\datos\\maki_mano (fuera de OneDrive). Solo códigos, nunca nombres.
"""
import argparse
import csv
import os
import time

import servicio_mano as s

CARPETA = os.path.join(os.environ.get("USERPROFILE", "."), "datos", "maki_mano")
ARTICULACIONES = ["pulgar_mcp", "pulgar_ip"] + [f"{d}_{a}" for d in ("indice", "medio", "anular", "menique")
                                                for a in ("mcp", "pip", "dip")]


def protocolo(reps):
    """Lista de (ejercicio, fase, repetición, segundos, orden en pantalla)."""
    pasos = [("preparar", "reposo", 0, 4, "Pon la mano frente a la camara, palma hacia ella")]
    for r in range(1, reps + 1):
        pasos += [("abrir_cerrar", "abrir", r, 3, "ABRE la mano del todo"),
                  ("abrir_cerrar", "cerrar", r, 3, "CIERRA el puno")]
    for r in range(1, reps + 1):
        pasos += [("pinza", "abrir", r, 3, "Mano abierta: SEPARA pulgar e indice"),
                  ("pinza", "sostener", r, 4, "JUNTA pulgar e indice y sosten")]
    for r in range(1, reps + 1):
        pasos += [("indice", "quieto", r, 2, "Mano abierta y quieta"),
                  ("indice", "doblar", r, 3, "DOBLA solo el indice")]
    for dedo in ("indice", "medio", "anular", "menique", "base_menique"):
        pasos.append(("oposicion", dedo, 1, 3, f"Toca con el pulgar: {dedo.replace('_', ' del ')}"))
    return pasos


def grabar(codigo, reps, camara):
    import cv2
    os.makedirs(CARPETA, exist_ok=True)
    ruta = os.path.join(CARPETA, f"{codigo}_{time.strftime('%Y-%m-%d_%H-%M-%S')}.csv")
    mano = s.Mano(camara)
    cap = mano._abrir()
    pasos = protocolo(reps)
    cabecera = (["t_s", "ejercicio", "fase", "repeticion", "mano"] + ARTICULACIONES
                + [f"{e}{i}" for i in range(21) for e in "xyz"])
    inicio = time.monotonic()
    k, fin_paso, filas, vistas = 0, inicio + pasos[0][3], 0, 0
    with open(ruta, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(cabecera)
        while k < len(pasos):
            ok, bgr = cap.read()
            if not ok:
                continue
            ahora = time.monotonic()
            if ahora >= fin_paso:
                k += 1
                if k == len(pasos):
                    break
                fin_paso = ahora + pasos[k][3]
            ejercicio, fase, rep, _, orden = pasos[k]
            lectura, dibujado = mano.procesar(bgr, int((ahora - inicio) * 1000))
            fila = [f"{ahora - inicio:.4f}", ejercicio, fase, rep, lectura["mano"] or ""]
            if mano.puntos:
                fila += [lectura["angulos"].get(a, "") for a in ARTICULACIONES]
                fila += [f"{c:.5f}" for p in mano.puntos for c in p]
                vistas += 1
            else:
                fila += [""] * (len(cabecera) - 5)
            w.writerow(fila)
            filas += 1
            cv2.putText(dibujado, orden, (10, dibujado.shape[0] - 40), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 0), 5)
            cv2.putText(dibujado, orden, (10, dibujado.shape[0] - 40), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
            cv2.putText(dibujado, f"{ejercicio} {rep}  quedan {fin_paso - ahora:.0f} s", (10, dibujado.shape[0] - 12),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (120, 220, 255), 2)
            cv2.imshow("MaKi - grabar mano (Esc para salir)", dibujado)
            if cv2.waitKey(1) == 27:
                break
    cap.release()
    cv2.destroyAllWindows()
    dur = time.monotonic() - inicio
    print(f"Guardado: {ruta}")
    print(f"{filas} cuadros en {dur:.0f} s = {filas / dur:.0f} por segundo · mano vista {vistas / max(filas, 1) * 100:.0f}% del tiempo")
    return ruta


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Graba la mano guiando los ejercicios")
    ap.add_argument("--codigo", default="P01")
    ap.add_argument("--reps", type=int, default=5)
    ap.add_argument("--camara", default="auto")
    op = ap.parse_args()
    grabar(op.codigo, op.reps, int(op.camara) if op.camara.isdigit() else op.camara)
