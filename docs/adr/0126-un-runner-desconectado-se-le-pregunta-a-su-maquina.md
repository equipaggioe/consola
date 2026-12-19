# ADR-0126 · A un runner desconectado se le pregunta a su máquina

- **Estado:** Aceptada. El desarrollador la pidió el 2026-12-18: que la barra diga si la máquina
  no está activa, con una consulta propia y no solo con lo que dice GitHub.
- **Fecha:** 2026-12-18
- **Alcance:** desktop: `services/runner_status.py`, `services/tasks/runners.py`,
  `widgets/workspace_status_bar.py`

## Contexto

GitHub solo dice que un runner está `offline`. El 2026-12-18 el runner del VPS salió `offline`
porque la máquina se quedó sin memoria durante un build de Gradle (`systemd-journald: Under memory
pressure` y después nada en el journal), y `ssh` respondía «Connection timed out during banner
exchange». Con lo que dice GitHub no se distingue entre una máquina apagada o colgada, un servicio
detenido y un runner que todavía no se conecta tras reiniciar.

## Decisión

1. Cuando GitHub dice que el runner propio de un sistema no está conectado y su máquina de
   «Máquinas de runners» es por SSH, el mismo hilo que pregunta a GitHub entra a la máquina con
   un `ssh` de hasta 25 s.
2. En Linux lee el estado del servicio `actions.runner.<owner>-<repo>.*`, la RAM disponible, la
   carga del último minuto y los procesadores. En Windows por SSH, solo si responde.
3. *(propuesta)* La barra agrega «· no responde» si `ssh` no entra y «· runner detenido» si el
   servicio no corre o no existe, en color de aviso.
4. *(propuesta)* Las máquinas de esta PC (WSL y Windows local) no se consultan: el tooltip ya da
   el modo de «Runners de esta PC».

## Consecuencias

- Con el runner desconectado, cada consulta de la barra tarda hasta 25 s más.
