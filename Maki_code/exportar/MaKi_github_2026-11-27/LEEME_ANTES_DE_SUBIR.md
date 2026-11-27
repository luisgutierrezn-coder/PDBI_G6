# Cambios de MaKi para subir a GitHub (2026-11-27)

Son **17 archivos** (6 de la app y 11 del servidor) con la misma estructura de carpetas que el repo `PDBI_G6`.
Están hechos sobre la última versión de `main` (commit `3c92be0`, "Actualiza app y servidor para hand recognition").

## Cómo subirlo (desde la página de GitHub)

1. Abre el repo en GitHub, en la rama `main`.
2. **Add file → Upload files**.
3. Arrastra **solo la carpeta `Maki_code`** de esta carpeta, no este LEEME. GitHub respeta las subcarpetas y
   reemplaza los archivos que tienen el mismo nombre.
4. Abajo, en el mensaje del commit, pon por ejemplo:
   `EMG con control de calidad y franja sin veredicto, cámara en 3D, eliminar pacientes finalizados`
5. Marca **"Create a new branch for this commit and start a pull request"** y ponle de nombre a la rama `emg-camara`.
   Así tus compañeros lo revisan antes de unirlo a `main`. Si el grupo prefiere, también se puede subir directo a `main`.
6. **Commit changes → Create pull request.**

GitHub deja subir hasta 100 archivos por vez desde la web, así que 17 entran sin problema.

## Qué tienen que hacer tus compañeros después

- **Bajar los cambios:** `git pull` (o `git fetch` y `git checkout emg-camara` si se quedó en una rama aparte).
- **App:** `flutter pub get` y volver a compilar. Al abrir, la base de datos pasa sola a la versión 6: se agrega una
  columna (`fecha_fin_tratamiento`) y no se borra nada.
- **Servidor:** no hay librerías nuevas (usa numpy y scipy, que ya estaban). Hay que reiniciarlo. Para revisar que todo
  funcione, desde `Maki_code/mediapipe_firsttri`:
  `python -m metrics.probar_emg` y `python -m metrics.probar_camara`. Las dos tienen que terminar en "todas las pruebas pasan".
- **Ojo:** la app no se reconecta sola al servidor. Si reinician el servidor, también hay que cerrar y abrir la app;
  si no, los botones de cámara no responden.

## Qué cambió

### App (`fluteriando_firstri/lib`)

| Archivo | Cambio |
|---|---|
| `screens/patient_screen.dart`, `models/patient.dart`, `screens/home_screen.dart` | Cada paciente muestra "En tratamiento" o "Tratamiento finalizado". En el menú ⋮ se puede finalizar, reabrir o eliminar (solo si está finalizado). También hay un botón "Eliminar finalizados (N)". Siempre pide confirmación y borra al paciente con todas sus sesiones. |
| `services/database_service.dart` | La base pasa a la versión 6 y tiene `finalizarTratamiento`, `reabrirTratamiento`, `deletePatient` y `contarDatosPaciente`. |
| `screens/progress_screen.dart`, `services/device_service.dart` | EMG sin veredicto: muestra "dentro / por encima / por debajo de la variación normal" y los avisos de cada sesión. Agrega la fuerza máxima de cada músculo (sale de la calibración) y una sección nueva de cámara. |

### Servidor (`mediapipe_firsttri`)

| Archivo | Cambio |
|---|---|
| `hand_tracking.py` | Los ángulos de los dedos se calculan en 3D (`hand_world_landmarks`), así no dependen de cómo se ponga la mano frente a la cámara. Además, orientación de la palma. |
| `camera_manager.py` | Arreglo: el servidor se caía al detener la cámara de la ESP32-S3. |
| `server.py` | Rutas nuevas y arreglos: `/progreso/camara` (nueva); `/progreso/emg` ahora recibe la calibración y avisos; se arregló "Identificador de cámara no válido" en la vista previa (era el orden de las rutas); se quitó el "Mano detectada" repetido. |
| `metrics/emg_metrics.py` | Control de calidad: una sesión vale si la MVC es al menos 20 veces el reposo. La pinza solo se mide con el electrodo de muñeca. La co-contracción y el movimiento por mV solo se calculan si la activación llega a 3 veces el reposo. |
| `metrics/emg_progreso.py` | Línea base con las 3 primeras sesiones válidas y franja de variación normal, sin decir "mejora" ni "retroceso": eso lo decide el terapeuta. Si existe `referencia_maki.json` usa esa franja; si no, GrabMyo. |
| `metrics/camara_progreso.py` (nuevo) | Evolución de lo que mide la cámara (cierre, pinza, compensación…), con la misma lógica. |
| `metrics/calcular_referencia_maki.py` + `PROTOCOLO_REFERENCIA_MAKI.md` (nuevos) | Calcula la franja con el propio MaKi midiendo voluntarios sanos en 3–5 días. El protocolo explica cómo medir. |
| `metrics/referencia_maki.json` (nuevo) | Franja **provisional**: sale de 5 sesiones de 1 voluntario sano en un mismo día, con +25 % de margen. Solo tiene números, sin nombres. Se reemplaza al correr el script con datos de varios días. |
| `metrics/probar_emg.py`, `metrics/probar_camara.py` (nuevos) | Pruebas con datos inventados. |

## Qué NO va en esta carpeta (a propósito)

- Los archivos que Flutter genera solo en cada computadora (`generated_plugin_registrant.*`, `generated_plugins.cmake`,
  `GeneratedPluginRegistrant.swift`, `pubspec.lock`). Cambian de una PC a otra; mejor no pisar los del repo.
- La base de datos de la app (`%APPDATA%\MaKi\maki_database.db`): los pacientes se quedan en cada laptop.
- El firmware de la ESP32: no está en este repo, y su `secretos.h` (clave del Wi-Fi) nunca se sube.
