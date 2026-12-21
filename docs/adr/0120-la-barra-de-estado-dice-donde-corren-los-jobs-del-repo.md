# ADR-0120 · La barra de estado dice dónde corren los jobs del repo

- **Estado:** Aceptada. El punto 4 lo reemplaza el
  [ADR-0122](0122-la-barra-dice-los-minutos-libres-de-lo-que-incluye-el-plan.md). El lugar del punto 1,
  «tras los candados», lo reemplaza el
  [ADR-0129](0129-la-barra-va-de-los-candados-a-las-herramientas-los-runners-y-el-vps.md). El punto 5 lo
  reemplaza el [ADR-0134](0134-lo-de-github-se-pregunta-cada-10-s-con-la-ventana-activa-sin-gastar-cuota.md). El desarrollador la pidió el 2026-12-17: «Linux: SSH 3/5», con los números
  aunque vayan todos al runner propio, «Local» para esta PC, si el runner está conectado, los jobs
  en cola, el modo de esta PC y los minutos de GitHub. El modo va en el tooltip del LED, como se le
  propuso.
- **Fecha:** 2026-12-17
- **Alcance:** desktop: `services/runner_status.py`, `widgets/workspace_status_bar.py`,
  `widgets/tab_panel.py`, `windows/main_window.py`

## Contexto

Dónde corre cada job del repo se veía solo abriendo «Jobs propios», y si el runner estaba
conectado, solo con «Estado de runners». Un job que espera un runner apagado no se notaba hasta
mirar GitHub.

## Decisión

1. Tras los candados, un botón por sistema con jobs: «Linux: SSH 3/5» cuenta los jobs de Linux en
   el runner propio y todos los de Linux; «SSH» o «Local» es la máquina de «Máquinas de runners».
   Sin ninguno en el runner propio, «Linux: GitHub».
2. Su LED es lo que GitHub dice del runner del repo con la etiqueta del sistema: pulsa mientras
   corre un job, encendido si está conectado y libre, rojo si no. El modo de «Runners de esta PC»
   no es otro indicador: va en el tooltip cuando el runner de esta PC no está conectado.
3. «En cola: N» cuando hay runs del repo esperando en GitHub.
4. «Actions: N min», los minutos de GitHub Actions del mes de toda la cuenta, según la API de
   facturación de GitHub; en el tooltip, por sistema, los del repo, cuánto valen y cuánto queda a
   pagar. Si la facturación no contesta, los runners se muestran igual y el botón dice por qué.
5. Se pregunta a GitHub al entrar al repo, con un clic y al terminar un botón del grupo Runners;
   nunca solo.

## Consecuencias

- Entrar a un repo con variables `RUNNER_` hace seis llamadas a `gh`.
- Los minutos necesitan el permiso `user` del token de `gh`
  (`gh auth refresh -h github.com -s user`): sin él, la API de facturación responde 404. Comprobado
  el 2026-12-17 con `users/<login>/settings/billing/usage`, antes y después de agregarlo. El
  resumen del mes no dice de qué repo es cada minuto: el detalle del mes, sumado por repo, sí, y
  da el mismo total.

## Descartado

- **Un indicador aparte para el modo de esta PC:** con «Solo con Consola abierta» repite lo que dice
  el LED, y con una máquina por SSH no existe.
