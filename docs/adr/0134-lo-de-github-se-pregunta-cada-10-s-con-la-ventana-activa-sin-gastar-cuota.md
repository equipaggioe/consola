# ADR-0134 · Lo de GitHub se pregunta cada 10 s con la ventana activa, sin gastar cuota

- **Estado:** Aceptada. El desarrollador eligió el 2026-12-21 la recomendación: preguntar al volver
  a la ventana, al cambiar de repo y al terminar una acción que sube a GitHub, y cada 10 s mientras
  la ventana está activa, con `If-None-Match`, para todo lo que la barra le pide a GitHub. Los
  puntos marcados *(propuesta)* se eligieron al construirlo, sin preguntar. Reemplaza el punto 5
  del [ADR-0120](0120-la-barra-de-estado-dice-donde-corren-los-jobs-del-repo.md) y el punto 4 del
  [ADR-0125](0125-el-avance-de-un-job-sale-de-sus-corridas-anteriores-en-el-mismo-runner.md).
- **Fecha:** 2026-12-21
- **Alcance:** desktop: `api/github.py`, `api/http.py`, `services/runner_status.py`,
  `services/job_progress.py`, `widgets/workspace_status_bar.py`

## Contexto

La barra preguntaba los runners al entrar al repo, con un clic o al terminar un botón, y el avance
de los jobs cada 15 s solo mientras corría alguno. Un job que arrancaba fuera de Consola no
aparecía hasta el próximo clic. Preguntar seguido con `gh` gasta cuota y un proceso por consulta.

Comprobado el 2026-12-21: las ocho consultas de la barra (la cuenta, sus repos, las variables, los
runners, la cola y los runs en curso del repo, los workflows y la facturación) devuelven una
`ETag`, y repetidas con `If-None-Match` contestan 304 sin subir `X-RateLimit-Used`. Tres vueltas
seguidas de la barra dejaron igual `resources.core.used` de `rate_limit`.

## Decisión

1. Los runners, la cola, los minutos y el avance de los jobs se preguntan al entrar al repo, al
   volver a la ventana, con un clic, al terminar una acción que sube a GitHub, y cada 10 s
   mientras la ventana está activa.
2. Cada consulta manda la `ETag` de la respuesta anterior en `If-None-Match`; un 304 da la
   respuesta guardada.
3. *(propuesta)* Las consultas van a la API por la red de la app (`api/github.py`), con el token
   de `gh auth token`, pedido una vez por sesión: `gh` no da la `ETag` de `gh run list` ni de
   `gh variable list`, y sería un proceso por consulta.
4. *(propuesta)* No se pregunta con la ventana minimizada o detrás de otra, ni mientras corre una
   consulta.
5. *(propuesta)* El avance se pregunta tras cada respuesta de los runners, no con su propio reloj.
6. *(propuesta)* «Consultando runners» sale solo la primera vez; después queda la respuesta
   anterior hasta que llega la nueva.
7. *(propuesta)* La máquina por SSH de un runner desconectado se vuelve a preguntar a lo sumo cada
   60 s: un `ssh` que no contesta tarda 25 s.

## Consecuencias

- Mientras se mira la ventana, la barra queda a lo sumo 10 s atrás, y al volver a ella se pone al
  día.
- Lo que no cambió no gasta cuota; lo que cambió gasta una consulta.
- El token de `gh` queda en la memoria de Consola mientras corre.

## Descartado

- **Preguntar cada 60 s sin jobs:** el texto igual queda viejo hasta un minuto.
- **Un webhook de GitHub:** Consola no tiene una URL pública; haría falta que el VPS lo reciba y
  se lo pase.
