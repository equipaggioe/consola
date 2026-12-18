# ADR-0119 · Ver no detiene las animaciones ni oculta la RAM ni los discos

- **Estado:** Aceptada. El desarrollador lo pidió el 2026-12-17: quitar «Animaciones», «RAM
  disponible» y «Almacenamiento disponible» del menú Ver, con las animaciones siempre encendidas y
  la RAM y los discos siempre a la vista. Reemplaza el punto 4 del
  [ADR-0095](0095-tab-sigue-el-orden-de-lectura-ver-detiene-lo-que-se-mueve-y-los-cambios-se-anuncian.md).
- **Fecha:** 2026-12-17
- **Alcance:** desktop: `services/motion.py` (sale), `widgets/action_menu_bar.py`,
  `widgets/console_view.py`, `widgets/led_indicator.py`, `widgets/workspace_status_bar.py`,
  `tests/conftest.py`, `tests/test_accessibility.py`

## Contexto

El ADR-0095 puso «Animaciones» y «RAM disponible» en Ver para cumplir WCAG 2.2 §2.2.2, que
`transversal.md` de canone escribía: lo que se mueve o se actualiza solo se tenía que poder
detener. Canone quitó esa convención ([ADR-0305 de canone](../../../canone/adr/0305-lo-que-se-mueve-solo-no-tiene-que-poder-detenerse.md)).
La RAM y los discos, además, ya no se actualizaban solos: se consultan al entrar a la pestaña y con
un clic.

## Decisión

1. El cursor de la consola parpadea siempre, y el LED verde pulsa siempre que un endpoint está listo.
2. La barra de estado muestra siempre la RAM y los discos del VPS del repo, o de esta máquina en la
   pestaña de la marca.
3. Ver no tiene «Animaciones», «RAM disponible» ni «Almacenamiento disponible», y las claves
   `ui/animations`, `ui/ram` y `ui/storage` de `QSettings` ya no se leen.

## Consecuencias

- Al entrar a un repo con VPS, Consola siempre le pregunta por SSH su RAM y sus discos.
- `tests/conftest.py` no da `stop_motion`, y `tests/test_accessibility.py` es la copia nueva de
  canone, sin la medición de 2.2.2.
