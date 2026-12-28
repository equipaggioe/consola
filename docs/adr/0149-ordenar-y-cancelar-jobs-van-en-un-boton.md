# ADR-0149 · Ordenar y cancelar jobs van en un botón

- **Estado:** Aceptada. El 2026-12-27 el desarrollador pidió poder cambiar el orden de los jobs de los runners propios en «Cancelar jobs», y cambiarle el nombre. Se eligió al construirlo *(propuesta)*: el nombre «Ordenar o cancelar jobs», adelantar los marcados en vez de arrastrar la lista, y que abra en adelantar.
- **Fecha:** 2026-12-27
- **Alcance:** desktop: `services/catalog.py`, `services/tasks/runners.py`

## Contexto

GitHub no deja cambiar el orden de su cola. El orden que se puede cambiar es el de los jobs que esperan un lugar en una máquina propia, y para GitHub esos ya corren.

## Decisión

1. Las dos listas sirven para las dos acciones, y «Acción» elige cuál.
2. Adelantar lo hace `first` de canone en cada máquina elegida: Consola no escribe en la máquina.
3. El panel abre en adelantar, que no pierde nada, y no recuerda la acción.
4. El botón deja de estar entre los destructivos: solo lo es «Cancelar», en rojo.

## Consecuencias

- Para un orden completo se adelanta más de una vez: lo último adelantado va primero.

## Descartado

- **Arrastrar las filas:** el panel no sabe qué jobs esperan lugar sin entrar a cada máquina al abrirse, y mostraría como ordenables los que no lo son.
- **Un botón aparte:** repetiría las dos listas y su consulta.
