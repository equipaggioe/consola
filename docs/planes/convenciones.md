# Plan — ver y editar las convenciones de canone

> **Estado (verificado 2026-12-15).** Sin construir. Confirmado por el usuario: que viva en Consola,
> para qué sirve (§1), las funciones de §3 y §4, y que no lleve historial. Lo marcado *(propuesta)*
> no está confirmado. Viene de un pendiente de canone que se borró al pasar aquí.
>
> Donde este plan y el código no coincidan, manda [`docs/arquitectura/`](../arquitectura/README.md).

---

## 1. Para qué

Canone lo redacta el asistente y el usuario lo revisa. La ventana sirve para esa revisión: que las
convenciones sean más fáciles de razonar. Las listas largas abruman al usuario, así que la ventana
muestra solo lo que él elige: filtra y selecciona, sin cambiar el formato de las páginas.

Reduce lo que hay que tener en la cabeza a la vez: muestra el mapa antes que el detalle, una
decisión a la vez, y deja a la vista lo que habría que recordar.

No es un historial: el porqué de un cambio está en los ADR de canone y el cambio, en git.

## 2. Lo que hay en canone (verificado 2026-12-15)

| Qué | Estado |
| :--- | :--- |
| Volumen | ~1.900 viñetas en las 16 páginas de `plataformas/`, más las de `principios.md`, `repositorio.md`, `documentacion.md` y `stack.md` |
| Formato | Lo fija `plataformas/README.md` de canone: secciones `##`, un párrafo `Estándar:` o `Contrato:` antes de las viñetas, y el origen como enlace a `fuentes/` con el título de la sección (*Table Basics*), no la línea |
| Formatos de `fuentes/` | md (64), txt (18), rst (11), mdx (7), sgml (6), html (6), qdoc (4) y otros (5) |

## 3. Qué hace

La viñeta se muestra siempre con su texto original.

| Función | Cómo *(propuesta)* |
| :--- | :--- |
| Filtrar | Por página, sección, fuente, adoptada o propia (si lleva origen), con `Contrato:`, y por texto. Todo sale del Markdown, sin marcar nada a mano |
| Seleccionar | Se marcan convenciones y se ve solo la selección |
| Renglón de la fuente | Busca el título del origen en la copia de `fuentes/` y muestra ese fragmento |
| Relaciones | Salen de los enlaces: a otras páginas, `Contrato:`, «Se lee con», `plantilla/`, los ADR de canone que la nombran y la comprobación de `verificar.py` que la cubre |
| Editar | Reescribe solo la línea de la viñeta en su `.md` y corre `verificar.py`. El commit lo hace el usuario |
| Ordenar | Mueve la viñeta dentro de su sección o a otra |

## 4. Vistas para no abrumar

| Vista | Qué muestra | Qué resuelve |
| :--- | :--- | :--- |
| **Esquema plegado** | Solo los títulos de sección, con su número de viñetas; se abre una a la vez. Es la pantalla principal | El mapa antes que el detalle |
| **Modo foco** | Una convención sola, con su sección, el fragmento de su fuente y sus relaciones al lado, y botones para la anterior y la siguiente | Una decisión a la vez |
| **Filtro por término** | Al hacer clic en un nombre de código (`tenant_id`, `install.py`), todas las convenciones que lo mencionan, de cualquier página | Razonar por concepto, no por página |
| **Por objetivo** | Se elige un objetivo, como «escribir código de FastAPI», y se ve solo lo que manda leer «Aplicación» del README de canone, con su «Se lee con» | Lo que aplica, sin lo demás |
| **Lado a lado** | La misma sección en dos páginas, como la distribución en `flutter.md` y en `android.md` | Comparar sin ir de un archivo a otro |
| **Marcas propias** | Revisada, dudosa, por discutir. Las guarda Consola, no canone *(propuesta: dónde)* | Revisar canone por partes sin perder el lugar |
| **Cambió desde mi revisión** | Solo las viñetas nuevas y las que el asistente reescribió después de que el usuario las marcó como revisadas. Sale de git y de las marcas; no es un historial | La cola de trabajo del usuario después de cada sesión del asistente |
| **Copiar la selección** | Las convenciones seleccionadas o marcadas, como Markdown con su página y sección, listas para pegar en una conversación con el asistente | Devolverle al asistente lo que hay que corregir, solo eso |
| **Posibles solapamientos** | Convenciones de secciones distintas que nombran los mismos términos | Detectar lo que rompe «dos convenciones no deben regular lo mismo» (`plataformas/README.md` de canone). Es una heurística: va a dar falsos positivos |

## 5. Dónde vive

- Una ventana de Consola que aparece solo cuando el repositorio abierto es canone: la forma del repo
  decide qué se ofrece ([01](../arquitectura/01_contexto.md) §1).
- El lector de las páginas va en `services/`, sin interfaz, como `services/canone.py` *(propuesta)*.
- **Pide cambiar el [01](../arquitectura/01_contexto.md) §2**, que dice que Consola no edita el
  código de los repos que administra: canone pasa a ser la excepción, y se escribe ahí antes de
  construir.

Descartado: la interfaz en canone, porque canone no es una aplicación (su README) y una interfaz le
suma dependencias; y un repositorio aparte, que pide su propio CI, release y `docs/` para una
herramienta de una sola persona.

## 6. Por verificar

- Cuántos orígenes encuentran su sección en el archivo de `fuentes/`, por formato.
- Que reescribir una viñeta o moverla deje el resto del archivo igual, byte por byte.
- Que el lector reconozca todas las viñetas: hay viñetas de varias líneas y tablas dentro de las secciones.
- Cómo se ata una marca propia a su viñeta sin id: si la viñeta se reescribe, la marca se pierde, y
  eso es lo que alimenta «Cambió desde mi revisión»; falta comprobar que no se pierda también al mover
  la viñeta de lugar.
