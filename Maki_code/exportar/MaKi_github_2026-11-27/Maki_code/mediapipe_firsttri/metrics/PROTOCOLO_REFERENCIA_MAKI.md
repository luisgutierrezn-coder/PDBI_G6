# Protocolo: cuánto varía MaKi entre días en personas sanas

**Para qué sirve.** La franja de "variación normal" de la pantalla de Progreso dice cuánto puede cambiar un
indicador sin que haya un cambio real. Hoy sale de **GrabMyo**, que usó otro equipo, y de **pisos puestos a ojo**
para la cámara. Con este protocolo se mide con el propio MaKi, y `calcular_referencia_maki.py` la reemplaza.

## Quiénes

- Voluntarios **sanos**: de 2 a 5 compañeros. Mientras más, mejor; con 1 solo también sirve, pero la franja queda más ancha.
- En la app, registra a cada uno como paciente con un nombre neutro, por ejemplo `Voluntario 01`. No hace falta el nombre real.

## Cuándo

- **De 3 a 5 días distintos**, idealmente con 1 día o más entre medio, más o menos a la misma hora.
- **Una sola sesión por día.** Varias sesiones el mismo día no sirven: no cambian los electrodos ni la piel, y la
  variación sale más chica de lo real. El script cuenta solo la última sesión de cada día.
- **El primer día**, haz antes una sesión de **práctica** completa. Como es anterior a la sesión medida, el script la deja fuera solo.

## Cada día

1. **Electrodos nuevos**, en el mismo lugar: el primer día marca su posición en la piel con plumón y repásala cada día.
   Usa siempre el mismo brazo y la misma postura (sentado, codo apoyado).
2. "**Revisar electrodos**" en la app, y después la **calibración**. Tiene que salir con buena señal (MVC 20 veces el reposo o
   más). Si sale débil, recoloca y repite.
3. La sesión, con los ejercicios de siempre (**puño** y **pinza**; la pinza con EMG solo si está el electrodo de muñeca).
   - **Puño: aprieta fuerte** en cada repetición, siempre igual. Si haces solo la forma del puño, la activación
     queda en 2–3 veces el reposo y la co-contracción y el "movimiento por mV" no se calculan.
   - Misma cámara, a la misma distancia, y la mano entera a la vista.
4. Anota en un papel lo raro: un electrodo que se despegó, cansancio, otra hora. Así se puede explicar un valor que salga muy distinto.

## Calcular

Desde `Maki_code/mediapipe_firsttri`, con el venv del servidor:

```
python -m metrics.calcular_referencia_maki --listar
python -m metrics.calcular_referencia_maki --pacientes <id> <id> ...
python -m metrics.calcular_referencia_maki --pacientes <id> <id> ... --escribir
```

- `--listar` muestra los pacientes con cuántas sesiones y cuántos días distintos tiene cada uno. **Pon solo voluntarios sanos.**
- Sin `--escribir`, solo muestra la tabla: la franja con MaKi frente a la referencia de hoy, y la variación del
  mismo día (solo informativa).
- Con `--escribir`, guarda `referencia_maki.json` (sin nombres ni ids). El servidor lo lee en cada cálculo, así que no hace falta reiniciarlo.
- Un indicador entra solo si hay 3 días o más por persona y 4 grados de libertad o más (por ejemplo, 2 personas × 3 días,
  o 1 persona × 5 días). Con pocos datos se usa el **límite superior al 90 %** de la variación: la franja empieza ancha
  y se angosta a medida que se mide más.

## Prueba de cambio conocido (opcional)

Sirve para ver si la franja deja ver un cambio de verdad. Registra **otro paciente**, por ejemplo `Voluntario 01 · cambio`.

1. Haz 3 sesiones normales, apretando fuerte.
2. Haz una 4.ª sesión apretando **a la mitad**.

La activación del puño debería salir "por debajo de la variación normal". Si sale "dentro", la franja todavía es demasiado ancha para
ver un cambio de ese tamaño.
