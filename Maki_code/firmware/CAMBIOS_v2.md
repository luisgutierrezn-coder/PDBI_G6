# MaKi · emg_app_v2: cambios respecto a emg_app

_12-nov-2026. Basado en `MaKi_firmware_emg_2026-11-12/emg_app`. `red.h` y `secretos.h.ejemplo` no cambian. Aún no compilado en Arduino IDE: hay que compilarlo y probarlo en la placa._

Se carga igual que `emg_app`: abrir `emg_app_v2/emg_app_v2.ino`, placa **ESP32S3 Dev Module** con *PSRAM: OPI PSRAM*, y crear `secretos.h` a partir de `secretos.h.ejemplo`.

## 1. La cámara solo se enciende al medir

- Al arrancar, la placa prueba la cámara una vez (`aviso,sensor,<id>`) y la deja **apagada**.
- Se enciende sola con `MEDIR` y se apaga con `PARAR`. Durante `REPOSO` y `MVC` va siempre apagada, para que no meta ruido en la calibración.
- Se apaga del todo con `esp_camera_deinit()`: no captura, no gasta batería y no genera interrupciones.
- Encender y apagar la cámara lo hace una tarea propia en el **núcleo 0**. `loop()` (el EMG, en el núcleo 1) solo cambia una bandera y nunca se queda esperando a la cámara.

### Órdenes nuevas (solo en las S3-CAM)

| La app envía | Qué hace | Responde |
|---|---|---|
| `VIDEO ON` | Vista previa: enciende la cámara estando en ESPERA, para acomodar la mano antes de medir | `ok,VIDEO,1` |
| `VIDEO OFF` | Apaga la vista previa | `ok,VIDEO,0` |

`REPOSO`, `MVC` o `MEDIR` cancelan la vista previa. `CALIDAD <n>` ahora también vale mientras se mide.

### Cambio en los mensajes del video

| El ESP32 envía | Cuándo |
|---|---|
| `video,http://<IP>/stream` | Cuando la cámara **ya está encendida** (unos cientos de ms después de `MEDIR` o `VIDEO ON`), y tras `HOLA` si está encendida |
| `aviso,video,apagado` | Cuando la cámara se apaga, y tras `HOLA` si está apagada |
| `aviso,camara` | No se pudo encender la cámara; el EMG sigue funcionando |

**Para la app:** si la cámara está apagada, `/stream` termina enseguida; si se apaga mientras alguien mira, el stream se cierra. La app debe abrir (o reabrir) el video cada vez que recibe la línea `video,...`, no solo al conectarse.

## 2. Diagnóstico del muestreo EMG

Cada 5 s la placa envía:

```
aviso,emg,<muestras por segundo>,<retraso máximo en µs>,<muestras perdidas>
```

- Lo esperado: ~1000 muestras/s, retraso de decenas a pocos cientos de µs y 0 perdidas.
- Retrasos de varios ms o perdidas > 0 con el video encendido indican que la cámara o el Wi-Fi le quitan tiempo al EMG.
- La app puede mostrarlo o ignorarlo (las líneas `aviso,...` que no conoce se ignoran).

## 3. Marca de tiempo en cada cuadro de video

Cada cuadro del stream MJPEG lleva una cabecera más:

```
X-Timestamp: <ms desde el arranque de la placa>
```

Es el mismo reloj que el `<ms>` de las líneas `mv,<ms>,...`, así que en la laptop se puede alinear cada cuadro con su dato EMG de **esa misma placa** (cada placa tiene su propio reloj). `cv2.VideoCapture` ignora esta cabecera: para leerla hay que separar el stream a mano (por ejemplo, con `requests` leyendo hasta cada `--frame`).

## 4. Resolución

`TAMANO_VIDEO` al inicio de `camara.h`. Queda en `FRAMESIZE_QVGA` (la configuración original). Para probar VGA, cambiarlo a `FRAMESIZE_VGA` y comparar `aviso,video_fps` y `aviso,emg`.

## Prueba sugerida

Con los electrodos puestos y la placa a batería, comparar `CRUDO`, `REPOSO` y `aviso,emg` en tres condiciones:

1. Cámara apagada (ESPERA).
2. `VIDEO ON` con alguien viendo `/stream` en QVGA.
3. Lo mismo en VGA.

Si el reposo en mV sube con el video encendido, el problema es eléctrico (alimentación compartida), no de software.

## Por confirmar en la placa

- Que encender y apagar la cámara muchas veces seguidas no falle (`aviso,camara`). Probar unas 20 veces `VIDEO ON` / `VIDEO OFF`.
- Que `X-Timestamp` coincida con el reloj de `mv,<ms>`: el valor viene de `fb->timestamp` del driver de la cámara.
