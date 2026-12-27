# ADR-0145 · El mapa de repos lo da `verificar.py`, y se pregunta al mostrarlo

- **Estado:** Aceptada. El punto 2 lo reemplaza el [ADR-0146](0146-el-mapa-abre-cada-seccion-en-sus-convenciones.md). El 2026-12-26 el desarrollador aceptó la vista de los repositorios y que se verifique al abrir el mapa. Se eligió al construirlo *(propuesta)*: que el mapa tome el lugar del lector en la misma sección, que los repos sean los abiertos en pestañas, y que «le faltan a varios» sea a tres o más.
- **Fecha:** 2026-12-26
- **Alcance:** desktop: `services/compliance.py`, `widgets/compliance_view.py`, `models/compliance_model.py`, `widgets/conventions_view.py`, `widgets/tab_view.py`, `services/tasks/utils.py`

## Contexto

El desarrollador quiere ver qué repos siguen cada convención, a cuáles les falta y cuáles se la saltan. Son miles de casillas, y cambian con cada edición de un repo.

## Decisión

1. El estado sale de `verificar.py --json` de canone (ADR-0337 de canone). Consola lo muestra y no decide ninguno.
2. El detalle llega a la sección y no a cada convención, porque es lo que canone sabe decir.
3. Se verifica al abrir el mapa y al volver a él, con los archivos como están. No corre por tiempo ni se guarda, como pide el [ADR-0121](0121-el-estado-se-pregunta-cada-vez-y-solo-se-cachea-el-catalogo.md).
4. «Sin comprobar» se muestra como tal, y «la sigue» dice «en lo comprobado».
5. «Verificar con canone» muestra lo mismo de un solo repo.

## Consecuencias

- La mayoría de las casillas dice «sin comprobar»: es lo que hay, y dice qué convendría comprobar.
- Con veinte repos, cada apertura del mapa corre veinte veces `verificar.py`, de a cuatro.
- «Verificar con canone» corre `verificar.py` dos veces: una para la consola y otra para la tabla.

## Descartado

- **Verificar cada cierto tiempo:** gasta procesador cuando nadie mira.
- **Guardar el último resultado:** mostraría como actual algo que ya cambió.
