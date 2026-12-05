# MaKi · Firmware de las placas (v3)

_28-nov-2026. Versión que está en las placas: v3 + el arreglo de `PARAR` (abajo). Reemplaza a `exportar/MaKi_firmware_emg_2026-11-12`, que es la versión vieja (sin Bluetooth ni `VIDEO ON/OFF`)._

## Archivos

| Archivo | Qué hace |
|---|---|
| `emg_app/emg_app.ino` | Programa principal: lee el EMG a 1 kHz, lo filtra (pasa-altos 20 Hz + notch 60 Hz), calcula el RMS, calibra (reposo y MVC) y obedece las órdenes de la app |
| `emg_app/red.h` | Wi-Fi: órdenes y datos por TCP (puerto 8766, con código), búsqueda por UDP (8767), red guardada en la placa |
| `emg_app/ble_wifi.h` | Configuración del Wi-Fi por Bluetooth cuando la placa no tiene red o no logra conectarse |
| `emg_app/camara.h` | Cámara (solo S3-CAM): video MJPEG en `http://<IP>/stream`, encendida solo al medir o en vista previa |
| `emg_app/secretos.h.ejemplo` | Plantilla **opcional**: red por defecto y código. Copiarla como `secretos.h` (que **nunca** se sube) |
| `protocolo-app.md` | Órdenes y respuestas básicas (del 5-nov; lo nuevo está en este LEEME y en `CAMBIOS_v2.md`) |
| `CAMBIOS_v2.md` | Detalle de la cámara apagada fuera de MEDIR, `VIDEO ON/OFF`, `aviso,emg` y `X-Timestamp` |

## Cómo cargarlo

Arduino IDE con el paquete **esp32** de Espressif (probado con 3.3.12). Abrir `emg_app/emg_app.ino`.

- **ESP32-S3-CAM:** placa *ESP32S3 Dev Module*, **PSRAM: OPI PSRAM**. Sale como PLACA 1 (flexores GPIO 1, extensores GPIO 2). En la segunda S3-CAM (muñeca) cambiar `#define PLACA 1` por `2`. Con la partición por defecto ocupa el 94 % del espacio: si algún cambio no cabe, usar *Partition Scheme: Huge APP*.
- **ESP32 clásico (sin cámara):** placa *ESP32 Dev Module* y **Partition Scheme: Huge APP (3MB No OTA)**. Con la partición por defecto no cabe (Bluetooth + Wi-Fi), y da el error *text section exceeds available space*. Sale como PLACA 3 (GPIO 34, 35 y 33).
- `secretos.h` no hace falta: la red se configura desde la app por Bluetooth.

## Conexión a la red

1. Al encender, la placa intenta la red guardada en su memoria.
2. Si no tiene red, o no conecta en 15 s, enciende el Bluetooth y aparece como `MaKi-<canal>`.
3. La app escribe en la característica RED: `MAKI\n<código>\n<red>\n<clave>\nFIN\n`. La placa revisa el código, guarda la red y responde en ESTADO: `conectando,<red>`, luego `ok,<IP>` o `error,...`.
4. Ya conectada, apaga el Bluetooth y la app se conecta por TCP al puerto 8766 enviando `MAKI <código>`.

Código por defecto: `246810` (se cambia en `secretos.h` con `#define CODIGO_MAKI "..."`).

## Órdenes nuevas desde el 12-nov

| Orden | Qué hace | Cuándo vale |
|---|---|---|
| `VIDEO ON` / `VIDEO OFF` | Enciende o apaga la vista previa de la cámara | Solo en ESPERA |
| `TAMANO QVGA` / `VGA` / `SVGA` | Cambia la resolución del video | Siempre (S3-CAM) |
| `CALIDAD <10–40>` | Calidad JPEG (10 = mejor, más pesado) | Siempre (S3-CAM) |
| `CRUDO` | Nivel de salida de cada módulo (~1500 mV = bien) | Siempre |
| `WIFI <red>,<clave>` | Guarda una red (para pruebas por USB) | Solo en ESPERA |
| `WIFI OLVIDAR` | Borra la red guardada y reinicia (vuelve el Bluetooth) | Solo en ESPERA |

La cámara está **apagada** durante REPOSO y MVC, para no meter ruido en la calibración, y **encendida** durante MEDIR o con `VIDEO ON`.

## Arreglo del 28-nov

`PARAR` ahora también apaga la vista previa. Antes, si la app se desconectaba con `VIDEO ON` activo, la cámara seguía transmitiendo para nadie y gastando batería.

Compilado el 28-nov sin `secretos.h` (paquete esp32 3.3.12): ESP32-S3 ✅ · ESP32 con Huge APP ✅. Falta subirlo a la placa y probarlo.

## Por confirmar en la placa

- La detección de electrodo suelto (`SAT_BLOQUE = 50`) se ajustó en el Arduino UNO. En el ESP32, con el electrodo al aire, satura solo el 25–38 % del tiempo y no se activa.
- El notch quita los 60 Hz, pero no sus armónicos (120 y 180 Hz).
- Encender y apagar la cámara muchas veces seguidas (`VIDEO ON`/`OFF` unas 20 veces) sin `aviso,camara`.
