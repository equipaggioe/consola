# Plan — ver y editar las convenciones de canone

> **Estado (verificado 2026-12-27).** Construidas las cinco fases: 1, leer; 2, el mapa de repositorios; 2b, registrar lo
> revisado; 3, comparar; y 4, editar y mover. Están descritas en [12](../arquitectura/12_interfaz.md) §10 y en los ADR
> [0144](../adr/0144-la-marca-leida-es-del-lector-y-se-guarda-fuera-de-canone.md) a
> [0148](../adr/0148-una-convencion-se-cambia-desde-consola-y-el-commit-es-del-usuario.md). Queda lo de §2 y §3, todo
> *(propuesta)*: nada de eso está confirmado.
>
> Donde este plan y el código no coincidan, manda [`docs/arquitectura/`](../arquitectura/README.md).

---

## 1. Para qué

Canone lo redacta el asistente y el usuario lo revisa. La ventana sirve para esa revisión: que las
convenciones sean más fáciles de razonar. Las listas largas abruman al usuario, así que la ventana
muestra solo lo que él elige: filtra y selecciona, sin cambiar el formato de las páginas.

No es un historial: el porqué de un cambio está en los ADR de canone y el cambio, en git.

## 2. Lo que se podría sumar

| Qué | Detalle |
| :--- | :--- |
| **Alcance de un cambio** | A qué repos aplica lo nuevo o reescrito, para saber qué trabajo trae una sesión del asistente. Lo «Sin leer» y «Releer» ya dicen qué cambió, y el mapa, dónde rige; falta verlo junto |
| **Las candidatas a comprobarse** | Juntar lo que las revisiones dicen en `comprobable` |
| **Lo que hacen los programas de canone sin prueba** | Las que canone prueba ya no se listan en cada repo. Quedan las demás de `despliegue.md`, y muchas tampoco son del repo |

## 3. Por verificar

- Cuánto acierta la IA al revisar un repo y cuántos tokens gasta por página: se prueba con convenciones que
  `verificar.py` ya comprueba, para comparar.
- Cuánto aciertan las «Parecidas»: con canone del 2026-12-27, 191 de 2.258 convenciones tienen alguna. Se miró una
  muestra de unas veinte, y varias no decían lo mismo.
