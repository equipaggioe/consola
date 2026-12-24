# ADR-0137 · «Jobs propios» crea la variable que falta

- **Estado:** Aceptada. El 2026-12-24 el desarrollador aceptó que «Jobs propios» deje marcar la casilla de un job sin variable y la cree al ejecutar. Se eligió al construirlo *(propuesta)*: que una casilla sin marcar también cree la suya, en GitHub; de dónde sale el sistema de cada job, y que la de un instalador de escritorio que el repo no publica no se cree. El mismo día probó un solo aviso arriba de las casillas y eligió que lo diga cada una, en el color de aviso.
- **Fecha:** 2026-12-24
- **Alcance:** desktop: `services/canone.py`, `services/tasks/runners.py`

## Contexto

Cada job lee su `runs-on` de una variable `RUNNER_<JOB>` del repositorio, sin valor por defecto: si falta, la corrida falla. «Jobs propios» solo cambiaba las que ya existían y deshabilitaba la casilla de las demás, así que en un repo nuevo, como vettore, todas salían deshabilitadas y cada variable se creaba a mano en GitHub.

## Decisión

1. La casilla de una variable que falta abre desmarcada. Después de su texto dice, en el color de aviso, que se crea al ejecutar.
2. Al correr, la tarea crea cada una que falta: con el runner propio si está marcada y puede ir a él, y con la máquina de GitHub si no.
3. El sistema sale del workflow: macOS si el job construye para iOS o macOS, el de la matriz de escritorio si es de ella, y Linux en los demás.
4. La de un sistema de la matriz de escritorio se crea solo si `RELEASE_DESKTOP_<SISTEMA>` es `true`: `verificar.py` de canone rechaza una `RUNNER_` que no es de ningún job que se publica.

## Consecuencias

- Una corrida de «Jobs propios» deja a un repo nuevo con todas sus `RUNNER_`.
- Las `RELEASE_<PIEZA>_<PLATAFORMA>` se siguen creando a mano.
- Un job que el repo agrega y que necesita Windows fuera de la matriz se crea como Linux: su variable se corrige a mano en GitHub.

## Descartado

- **Un solo aviso arriba de las casillas, con cuántas faltan:** se construyó y al desarrollador no le gustó cómo quedaba.
- **Una casilla para crearlas:** sin su variable el job falla, así que desmarcarla no sirve, y permitiría elegir el runner propio para un job sin crear la variable que lo manda ahí.
- **Dejar que falte la variable de las casillas sin marcar:** la corrida seguiría fallando.
