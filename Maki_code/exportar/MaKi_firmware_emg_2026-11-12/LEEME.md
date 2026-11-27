# MaKi · Firmware de los electrodos (EMG)

`emg_app` es el firmware que usa la app.
- Lee hasta 3 módulos EMG a 1 kHz por canal y los filtra: pasa-altos de 20 Hz y notch de 60 Hz.
- Calcula el RMS y detecta cuando un electrodo está suelto.
- Hace la calibración por músculo: reposo y máximo (MVC).
- Envía los datos en vivo, 50 por segundo.

La placa no hace nada sola: **obedece las órdenes de la app**. Están todas en `protocolo-app.md`.

## Qué placa y qué pines

La configuración se elige sola según el chip (`PLACA` al inicio de `emg_app.ino`):

| Placa | Canales | Pines |
|---|---|---|
| **ESP32 clásico** (la que se usa ahora, por USB) → `PLACA 3` | flexores · extensores · muñeca | GPIO 34 · 35 · **33** |
| ESP32-S3-CAM con flexores y extensores → `PLACA 1` | flexores · extensores | GPIO 1 · 2 |
| ESP32-S3-CAM de la muñeca → `PLACA 2` (cambiarlo a mano) | muñeca | GPIO 1 |
| ESP32 con 1 solo módulo que se mueve de músculo → `PLACA 0` | emg | GPIO 34 |

Conexión de cada módulo: **rojo → 3V3 · negro → GND · amarillo (señal) → el pin de la tabla**.
La muñeca va en el GPIO 33, no en el 32: en el 32 esa entrada leía siempre lo mismo.

> **Seguridad:** con los electrodos puestos en alguien, la PC donde está conectada la placa debe estar
> **desenchufada** (solo con batería). Lo más seguro es alimentar la placa con una batería USB y usar Wi-Fi.

## Cargarlo

1. Arduino IDE 2 con el paquete **esp32 de Espressif** (probado con la versión 3.3.12).
2. Abrir `emg_app/emg_app.ino` (los `.h` de la misma carpeta se abren solos).
3. Placa:
   - ESP32 clásico: **ESP32 Dev Module**.
   - S3-CAM: **ESP32S3 Dev Module** con *PSRAM: OPI PSRAM*.
4. Subir. Para probar sin la app: Serial Monitor a **115200**, fin de línea "Nueva línea", escribir `HOLA` y Enter.
   La placa responde `hola,maki,flexores,extensores,muneca`.

**Wi-Fi (opcional):** copiar `secretos.h.ejemplo` como `secretos.h` y poner la red (debe ser de 2.4 GHz).
- Sin `secretos.h`, la placa funciona solo por USB.
- La S3-CAM sí lo necesita, por el video.
- `secretos.h` **no se comparte ni se sube al repositorio** (ya está en `.gitignore`).
- Por Wi-Fi, la app se conecta al puerto 8766 con el código `MAKI 246810`, que se cambia con `CODIGO_MAKI`. También puede buscar la placa por UDP en el 8767.

Se comprobó el 12-nov-2026: compila sin errores para el ESP32 clásico (solo USB) y para el ESP32-S3 (con Wi-Fi y cámara).

## Uso desde la app (resumen de `protocolo-app.md`)

```
app → HOLA                  placa → hola,maki,flexores,extensores,muneca
app → REPOSO                placa → ok,REPOSO · inicio,REPOSO · reposo,<canal>,<mV>,<umbral> … · fin,REPOSO
app → MVC flexores          placa → inicio,MVC,flexores · mvc,flexores,<mV>,<veces>,<ok|debil|repetir> · fin,MVC
      (lo mismo con extensores y muneca)
app → MEDIR                 placa → ok,MEDIR · mv,<ms>,<mV flex>,<mV ext>,<mV muñeca>,<sueltos> (50 por segundo)
app → PARAR                 placa → ok,PARAR
```

- Errores: `error,suelto,<canal>` (revisar la banda y repetir), `error,ocupado`, `error,falta_reposo`.
- Calidad de la MVC: `ok` si el máximo es al menos 20× el reposo; `debil` si es menos; `repetir` si el músculo no se activó.
- Con la S3-CAM, la placa además envía `video,http://<IP>/stream`. **La cámara es la parte de Bonnie.** `camara.h` solo está aquí porque `emg_app` lo necesita para compilar en la S3.

Lo que la app guarda de estos datos (`datos.csv` y `toma.json` de cada toma) es la entrada del paquete de progreso (`MaKi_progreso`).

## Pendiente

- Probar los 3 electrodos puestos en una persona con este firmware: con la placa sola dieron un reposo de 10–17 mV, y lo esperado con los electrodos puestos es menos de 15 mV.
- El límite de electrodo suelto en el ESP32 (`SAT_BAJO_MV`, `SAT_ALTO_MV`) está por confirmar.
