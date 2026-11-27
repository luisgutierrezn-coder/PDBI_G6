# MaKi · Progreso del paciente (métricas de mejora)

Esta es la parte de **procesamiento de datos para la mejora** de la app fusionada. Le toca a Luis.
No incluye la interfaz (Bonnie y Goran) ni la captura de los dispositivos y la cámara (Bonnie).
Lo que necesita de esas partes son los **archivos de cada toma**. Lo que entrega es un **JSON con la evolución**,
listo para dibujarlo en la pantalla de Progreso.

```
datos de la toma (EMG + cámara) ──► mejora.py ──► JSON de evolución ──► pantalla Progreso
                                        │
                     progreso.py + referencia_normal.json (variación normal en sanos)
```

## Qué hay en la carpeta

| Carpeta / archivo | Para qué |
|---|---|
| `progreso/mejora.py` | **El archivo principal.** De las tomas guardadas saca los indicadores, el nivel del paciente y la evolución frente a su línea base |
| `progreso/progreso.py` + `referencia_normal.json` | Margen de variación normal entre días, medido en 43 personas sanas (GrabMyo 1.1.0) |
| `progreso/leer_sesion_app.py` | Lee las carpetas de cada toma (`toma.json`, `datos.csv`) |
| `progreso/metricas.py` | Métricas de EMG. Usa la misma cadena de filtros que el firmware del ESP32 |
| `progreso/cinematica.py` | Parámetros de progreso de la cámara: rango por dedo, pinza, oposición, individuación, suavidad (SPARC), velocidad, reacción |
| `progreso/grabar_mano.py`, `servicio_mano.py` | Grabación de la mano con MediaPipe. Solo están porque la prueba de `cinematica.py` los importa. Si la captura de Bonnie entrega el mismo formato, no hacen falta |
| `progreso/probar_*.py` | Pruebas con pacientes inventados (no usan datos reales) |
| `referencia_sanos/` | Cómo se calculó `referencia_normal.json` desde GrabMyo. Solo hace falta para recalcularlo y necesita el dataset (10 GB, público en PhysioNet). Se corre con `metricas.py` copiado al lado, y el JSON nuevo se copia a `progreso/` |
| `ejemplo_dart/progreso.dart` | Versión en Dart de los indicadores, tal como estaba en el prototipo de la app. Solo como referencia para la interfaz |

## Instalar y probar

Con Python 3.10 o más nuevo:

```powershell
pip install -r requirements.txt
cd progreso
python probar_mejora.py
python probar_metricas.py
python probar_cinematica.py
```

Las tres pruebas deben mostrar solo líneas `ok`. Se comprobaron el 12-nov-2026: pasan las 15.

## Cómo funciona la mejora (resumen de `mejora.py`)

1. **Por toma**, con la ventana estable de 1 a 4 s de cada repetición:
   - **Activación** de cada músculo en su gesto (flexores → cerrar, extensores → abrir, muñeca → pinza). Se mide en mV
     y en **veces su referencia submáxima**, que se toma en la misma toma: botella de 500 ml, dedos estirados
     en el aire, tarjeta en pinza. Así no depende de dónde quedó el electrodo ni del estado de la piel.
   - **Cámara**: cierre del puño y apertura de la mano, en %.
   - **Eficiencia** = movimiento logrado ÷ activación (en veces la referencia).
   - **Co-contracción al abrir** = flexores ÷ extensores (menos es mejor).
2. **Nivel del paciente**, según su línea base (sesiones 1 a 3):
   - `bajo`: la cámara ve menos del 50 % de cierre o de apertura. Sin cámara: el músculo sube menos de 5× su reposo.
   - `medio_alto`: completa el gesto.
   - Si el terapeuta lo fija a mano, manda el terapeuta.
3. **Cómo se lee la activación** (Hesam-Shariati et al., Front Neurol 2017;8:340):
   - En nivel bajo, **activar más es mejora**.
   - En nivel medio o alto, la activación solo se informa ("subió" o "bajó"). Decide la **eficiencia**: el mismo movimiento con menos esfuerzo.
4. **Evolución**:
   - Valor de la sesión = mediana de sus tomas completas. Línea base = sesiones 1 a 3.
   - Margen = 1.96 × σ × √(1 + 1/n). σ es el mayor entre el ruido de sanos (GrabMyo) y el de las tomas del propio paciente.
   - **"mejora"** o **"retroceso"** solo si sale del margen **dos sesiones seguidas**. Con una sola sesión fuera es "posible mejora".

Umbrales por confirmar con pacientes: el 50 % de movimiento y las 5× el reposo (`MOVIMIENTO_MIN_PCT` y `SENAL_MIN_VECES` en `mejora.py`).

## Lo que necesita de la app (entrada)

Una carpeta por paciente, con código anónimo (P01, P02…; **nunca el nombre ni el DNI**):

```
<datos>/<paciente>/<sesión>/sesion.json
<datos>/<paciente>/<sesión>/toma_NN_fuerza/toma.json
                                          /datos.csv
                                          /angulos.csv      (opcional: si hubo cámara)
```

- `toma.json`: `{"modo": "fuerza", "completa": true, "canales": ["flexores","extensores","muneca"], "protocolo": [{"inicio_s":5,"fin_s":10,"gesto":"reposo","repeticion":1}, …], "calibracion": {…}}`.
  Los gestos que se usan son `reposo`, `ref_flexores`, `ref_extensores`, `ref_pinza`, `cerrar`, `abrir` y `pinza`.
- `datos.csv`: `t_s,placa,gesto,repeticion,flexores,extensores,muneca,sueltos` (EMG en mV, ~50 datos/s).
- `angulos.csv`: `t_s,gesto,repeticion,mano,cierre_pct` (al menos estas columnas).

`probar_mejora.py`, en la función `toma()`, arma una toma de ejemplo completa con este formato.
Por defecto `<datos>` es `%USERPROFILE%\datos\maki_sesiones_app`. Se cambia con `CARPETA` en `leer_sesion_app.py`.

## Lo que entrega (salida)

```powershell
python mejora.py --paciente P01 --json                 # el nivel lo calcula solo
python mejora.py --paciente P01 --nivel bajo --json    # el terapeuta fija el nivel
```

Devuelve un JSON así:

```json
{ "sesiones": ["2026-11-05_19-30-12", "…"],
  "nivel": "medio_alto", "nivel_por_que": "completa el gesto: 88% de cierre y 91% de apertura",
  "indicadores": {
    "eficiencia_cerrar": { "nombre": "Eficiencia al cerrar", "unidad": "% por vez de la referencia",
      "serie": [30.1, 29.5, 31.0, 44.2, 47.9], "sentido": 1, "linea_base": 30.2,
      "franja": [24.0, 38.0], "margen_origen": "sus propias tomas (orientativo)",
      "cambio": "+59%", "estado": "mejora" } } }
```

- `serie`: un valor por sesión (`null` si esa sesión no lo midió).
- `franja`: la zona normal para dibujar en el gráfico.
- `estado`: uno de `mejora`, `posible mejora`, `retroceso`, `posible retroceso`, `sin cambio claro`, `subió`, `bajó`,
  `armando línea base` (todavía no hay más de 3 sesiones) o `sin margen`.
- `sentido`: `1` mayor es mejor, `-1` menor es mejor, `0` solo se informa.

Para unirlo a la app hay dos caminos:
- Llamar a `python mejora.py --paciente P01 --json` y leer lo que imprime.
- Desde Python (por ejemplo en FastAPI): `import mejora; nombres, s = mejora.sesiones_del_paciente("P01"); mejora.evolucion(s)`.

## Pendiente

- Eficiencia, retardo músculo–movimiento y patrón correcto necesitan el EMG y la cámara **en el mismo archivo y con el mismo reloj**.
- Los márgenes de la cámara (`cinematica.py`) todavía no existen: hay que medirlos en sanos en días distintos.
- El modelo que estima el puntaje FMA (entrenado con PhysioMio) no está incluido: ese dataset tiene acuerdo de uso y no se puede compartir.
