# ADR-0125 · El avance de un job sale de sus corridas anteriores en el mismo runner

- **Estado:** Aceptada. El punto 4 lo reemplaza el
  [ADR-0134](0134-lo-de-github-se-pregunta-cada-10-s-con-la-ventana-activa-sin-gastar-cuota.md). El desarrollador eligió el 2026-12-18 la opción «historial por paso»
  entre tres: solo el paso, el historial del job entero y el historial por paso, con la consulta
  cada 15 s mientras corre.
- **Fecha:** 2026-12-18
- **Alcance:** desktop: `services/job_progress.py`, `widgets/workspace_status_bar.py`

## Contexto

GitHub no da el porcentaje de un job ni lo que le falta: da sus pasos, con su estado y sus
tiempos (`actions/runs/{id}/jobs`). Medido el 2026-12-18 en `equipaggio` y `percorso`, el mismo
job tarda en el VPS entre 1.1 y 3.3 veces lo que en GitHub: un historial que mezcle runners no
estima nada.

## Decisión

1. Lo hecho es la suma de las medianas de los pasos terminados más lo que lleva el paso en curso,
   hasta su mediana, sobre la suma de las medianas de todos sus pasos; lo que falta, el resto.
2. Las medianas salen de las últimas 10 corridas exitosas del workflow, del mismo job en el mismo
   runner. Los runners de GitHub cuentan como uno solo.
3. Sin corridas en ese runner, la barra dice solo el paso: «paso 4 de 9».
4. Mientras corre un job, la barra vuelve a preguntar cada 15 s. Es la excepción a que la barra
   pregunta solo cuando se le pide.
5. *(propuesta)* El porcentaje no pasa de 99 %: un paso más lento que su mediana deja de sumar, y
   el tooltip dice «Este paso ya tarda más de lo usual».
6. *(propuesta)* Con varios jobs en curso, la barra muestra el primero y «(+N)»; el tooltip los da
   todos.

## Consecuencias

- La primera consulta de un workflow pide los jobs de hasta 10 runs; las siguientes, solo los de
  los runs nuevos, porque los de uno terminado quedan en memoria la sesión.
- Un job que nunca terminó bien en ese runner, como uno recién pasado al VPS, no tiene porcentaje
  hasta su primera corrida exitosa.
