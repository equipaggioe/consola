# ADR-0141 · Renovar todos los secretos es marcar la lista y «Reemplazar»

- **Estado:** Aceptada el 2026-12-26 por el desarrollador. El punto 2 lo reemplaza el
  [ADR-0142](0142-todo-secreto-se-puede-renovar-y-dice-que-rompe.md)
- **Fecha:** 2026-12-26
- **Alcance:** `services/catalog.py`, `services/registry.py`, `services/settings.py`,
  `services/tasks/vps_setup.py`, `widgets/params_panel.py`. Reemplaza los puntos 3 y 4 del
  [ADR-0139](0139-consola-pide-a-equipaggio-las-credenciales-que-el-da-y-renueva-todas-con-una-casilla.md)

## Contexto

«Renovar todos los secretos» hacía lo mismo que marcar toda la lista y «Reemplazar los que ya tienen
valor», y un clic en el título de la lista ya la marca entera. Además, el campo de la clave de API de
Equipaggio solo aparecía con un secreto de Equipaggio marcado, y nada decía dónde escribirla.

## Decisión

1. Se quita la casilla «Renovar todos los secretos», y con ella `AxisDef.off_with`, que solo usaba
   ella.
2. La lista se llama «Secretos a generar o renovar».
3. `EQUIPAGGIO_API_KEY` se ve en «Configuración del equipo» siempre que «Cargar credenciales» está
   abierta. Sigue siendo obligatoria solo con `equipaggio_key` marcada.

## Consecuencias

- Renovar todo son dos clics: el título de la lista y «Reemplazar».
- La clave se ve también en un repo que no es cliente de Equipaggio, donde no hace falta.

## Descartado

- **Quitar «Reemplazar»:** no se podría renovar un solo secreto.
- **Un selector con «Solo los vacíos», «Reemplazar los marcados» y «Renovar todos»:** la tercera
  opción repite la segunda.
