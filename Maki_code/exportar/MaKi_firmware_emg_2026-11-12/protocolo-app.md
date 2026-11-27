# MaKi · Comunicación entre la app y el ESP32

_Borrador 2026-10-30, al día el 2026-11-05. Firmware: `firmware/emg_app`. Ejemplos que ya hacen de app: `analisis/app_prueba.py` (consola) y `analisis/grafica_emg.py` (ventana con varias placas, sesión guiada, guardado y comparación con la línea base)._

La app da las órdenes y muestra las animaciones. El ESP32 mide y responde. Ninguno hace nada por su cuenta.

- **Placas:** 2 ESP32-S3-CAM, cada una con cámara. Una lleva flexores y extensores; la otra, muñeca. La app abre **una conexión por placa** y cada una le dice sus canales en `hola`.
- **Conexión del prototipo:** USB (puerto serie), 115200 baudios. La app corre en la laptop.
- **Video:** ya va por Wi-Fi, en formato MJPEG. Órdenes y datos del EMG siguen por USB.
- **Conexión final:** órdenes y EMG también por Wi-Fi, con los mismos mensajes (por confirmar y por programar). Irán en una conexión propia, porque `/stream` mantiene ocupado el servidor mientras envía video.
- **Formato:** texto, una línea por mensaje, terminada en `\n`. Las respuestas van separadas por comas.
- **Seguridad:** antes de empezar, la app debe recordar que la laptop tiene que estar **desenchufada**.

## Órdenes

| La app envía | Qué hace el ESP32 | Tarda |
|---|---|---|
| `HOLA` | Dice quién es y qué canales tiene | Al instante |
| `REPOSO` | Mide el reposo de todos los canales | 8 s (5 s para asentarse + 3 s) |
| `MVC <canal>` | Mide el máximo de ese canal | 5 s |
| `CALIDAD <n>` | Cambia la calidad del video: 10 = mejor imagen y más pesada, 40 = más liviana | Al instante |
| `MEDIR` | Envía datos en vivo, 50 veces por segundo | Hasta recibir `PARAR` |
| `PARAR` | Detiene lo que esté haciendo | Al instante |

## Respuestas

| El ESP32 envía | Significado | Qué hace la app |
|---|---|---|
| `hola,maki,flexores,extensores` | Conectado, con esos canales | Guarda la lista de esa placa. La otra dice `hola,maki,muneca`; la placa de prueba, `hola,maki,emg` |
| `ok,REPOSO` | Recibió la orden y se está asentando | "Mano floja, no te muevas" |
| `inicio,REPOSO` | Empezó la medición de 3 s | Sigue igual |
| `reposo,<canal>,<reposo_mV>,<umbral_mV>` | Resultado de un canal | Guarda los valores |
| `fin,REPOSO` | Terminó | Pasa a la primera animación |
| `inicio,MVC,<canal>` | Empezaron los 5 s | **Muestra la animación ahora** |
| `mvc,<canal>,<mvc_mV>,<veces_el_reposo>,<calidad>` | Resultado | Ver la tabla de calidad |
| `fin,MVC` | Terminó | Sigue con el próximo canal |
| `ok,MEDIR` | Empieza el envío en vivo | Abre la vista en vivo |
| `mv,<ms>,<mV canal 1>,...,<sueltos>` | Un dato; los canales van en el orden de `hola` | Actualiza la vista |
| `ok,PARAR` | Quedó detenido | Sigue |
| `video,http://<IP>/stream` | Enlace del video de esa placa. Llega al conectarse al Wi-Fi y después de cada `HOLA` | Abre el video en ese enlace |
| `aviso,camara` / `aviso,servidor_video` | Falló el video, pero el EMG sigue funcionando | Avisa al operario |
| `aviso,video_fps,<cuadros/s>,<kB por cuadro>,<ms cámara>,<ms envío>,<señal dBm>` | Rendimiento del video, cada 5 s mientras alguien lo ve | Puede mostrarlo o ignorarlo |
| `aviso,sensor,<id>` | Modelo de la cámara (`0x0026` = OV2640, `0x3660` = OV3660) | Puede ignorarlo |
| `ok,CALIDAD,<n>` / `error,calidad` | Aplicó la calidad pedida, o no era válida | Sigue |
| `error,suelto,<canal>` | Electrodo suelto en ese canal: se canceló | "Revisa la banda" de ese canal y repite el paso |
| `error,ocupado` | Sigue en otra medición | Espera o envía `PARAR` |
| `error,falta_reposo` | Pidió `MVC` antes de `REPOSO` | Envía `REPOSO` primero |
| `error,canal` / `error,orden` | Canal u orden que no existe | Es un error de programación |

Cualquier línea que no reconozca (por ejemplo, el texto de arranque del ESP32) se ignora.

### Calidad de la MVC

| Calidad | Significado | Qué hace la app |
|---|---|---|
| `ok` | El máximo es al menos 20× el reposo | Sigue |
| `debil` | Se movió, pero menos de 20× | Sigue y avisa: "% aproximados, revisa el contacto" |
| `repetir` | No pasó del umbral | Repite la animación de ese canal |

## Calibración completa

Ejemplo con la placa de flexores y extensores. `REPOSO` y `MEDIR` se envían a las dos placas; `MVC` solo a la que tiene ese canal.

```text
App                                 ESP32
HOLA                          ->
                              <-    hola,maki,flexores,extensores
REPOSO                        ->
"Mano floja"                  <-    ok,REPOSO
                              <-    inicio,REPOSO
                              <-    reposo,flexores,4.0,8.0     (uno por canal)
                              <-    fin,REPOSO
MVC flexores                  ->
Animación de cerrar la mano   <-    inicio,MVC,flexores
                              <-    mvc,flexores,442.5,110.6,ok
                              <-    fin,MVC
(igual: extensores)
MEDIR                         ->
Vista en vivo                 <-    ok,MEDIR
                              <-    mv,10234,6.20,5.10,0        (50 veces por segundo)
PARAR                         ->
                              <-    ok,PARAR
```

| Canal | Gesto de la animación |
|---|---|
| `flexores` | Cerrar el puño al máximo |
| `extensores` | Abrir la mano y estirar los dedos al máximo |
| `muneca` | Pinza con pulgar e índice |

## Sesión guiada (como `grafica_emg.py --sesion`)

Después de calibrar todas las placas y enviar `MEDIR` a cada una, la app lleva el reloj. Primero 5 s de preparación; luego, por cada gesto (reposo, cerrar, abrir y pinza, si hay muñeca), 5 repeticiones de 5 s con 5 s de descanso. Cada dato se etiqueta con la hora de la laptop, así que las dos placas quedan en el mismo reloj aunque cada una tenga el suyo. Al final, la sesión se guarda y se compara con las 3 primeras de esa persona (`recibir.cerrar_sesion`).

## Fuerza en %

El ESP32 envía mV. La app calcula el porcentaje con lo que guardó en la calibración de ese canal:

```text
fuerza_% = max(mV - reposo, 0) / (mvc - reposo) × 100
```

## Por Wi-Fi o desde otra PC (red)

Hay dos formas, y para la app son iguales (puerto TCP **8766**, mismas líneas de arriba en los dos sentidos):

- **La placa por Wi-Fi** (`firmware/emg_app/red.h`). Funciona si existe `secretos.h` con `ssid` y `password`,
  de una red de 2.4 GHz. Al conectarse, la placa escribe por el USB `red,<IP>,8766,<RSSI dBm>`. El código es
  `CODIGO_MAKI` (por defecto `246810`; se cambia con `#define CODIGO_MAKI "..."` en `secretos.h`). Así la placa
  solo necesita alimentación: una batería USB o cualquier PC.
- **Una PC que comparte su placa USB**: MaKi → "Compartir una placa". Muestra su IP y un código de 6 dígitos.

Para encontrarlas, la app manda por UDP `MAKI_BUSCAR` al puerto **8767** (a toda la red) y contestan
`MAKI,placa,<nombre>` (la placa) o `MAKI,pc,<nombre>` (una PC que comparte). Antes de las órdenes, la app saluda
con el código:

| La app manda | El puente contesta |
|---|---|
| `MAKI <código>` (código correcto) | `puente,ok,<nombre de la placa>`; desde ahí, las órdenes y respuestas de siempre |
| `MAKI <código>` (código incorrecto) | `puente,clave` y corta |
| (ya hay otra app conectada) | `puente,ocupado` y corta |

Solo hay una app a la vez, y tiene 5 s para mandar el código. Si se desconecta, la placa vuelve a ESPERA (`PARAR`).
Si la red retiene datos (el Wi-Fi los entrega en ráfagas de 100–300 ms), la placa no se frena: guarda hasta ~4 KB
(unos 2 s) y los manda después; si se pasa, tira lo viejo. La app fecha cada dato con el `<ms>` de la placa,
pasado a su propio reloj con el desfase más chico visto. Así los datos quedan cada 20 ms aunque lleguen juntos,
y la gráfica se dibuja con un pequeño retraso que se ajusta solo (`lib/placa.dart`). Con el
Wi-Fi prendido, el ADC2 del ESP32 no lee: los canales van en pines ADC1 (32–39; hoy 34, 35 y 33).

## Por confirmar
- Los pines del S3-CAM: la cámara deja libres GPIO 1, 2 y 3. Falta confirmar en la placa que nada más use GPIO 1 y 2.
- Si la cámara y el Wi-Fi meten ruido al EMG o le quitan muestras: hay que medirlo con las dos cosas prendidas.
- Cada placa tiene su reloj: los tiempos `<ms>` de una placa no se comparan directo con los de la otra.
- Los archivos de sesión y el cálculo de progreso siguen en Python (`recibir.py`, `progreso.py`). Falta decidir si la app los llama o si se pasan a Flutter.
