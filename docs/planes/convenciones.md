# Plan — ver y editar las convenciones de canone

> **Estado (verificado 2026-12-27).** Construidas las fases 1, leer, y 2, el mapa de repositorios. Están
> descritas en [12](../arquitectura/12_interfaz.md) §10, [ADR-0144](../adr/0144-la-marca-leida-es-del-lector-y-se-guarda-fuera-de-canone.md),
> [ADR-0145](../adr/0145-el-mapa-de-repos-lo-da-verificar-y-se-pregunta-al-mostrarlo.md) y [ADR-0146](../adr/0146-el-mapa-abre-cada-seccion-en-sus-convenciones.md). Faltan las fases 2b a 4
> (§6). Confirmado por el usuario: las funciones de §3, que no lleve historial y el orden de las fases,
> con editar al final. Lo marcado *(propuesta)* no está confirmado; de §5 está confirmado el mecanismo,
> no el detalle.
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

## 2. Lo que hay en canone (medido 2026-12-26)

| Qué | Estado |
| :--- | :--- |
| Volumen | 2.258 convenciones en 19 páginas: 2.130 viñetas, 67 párrafos, 28 ítems numerados, 21 tablas y 12 estructuras |
| Lo comprobado | 568 filas de «Cumplimiento», que citan 676 convenciones. En posta, el repo con más comprobado, 90 secciones se siguen y 130 le aplican sin que nadie las compruebe |

## 3. Lo que falta

| Función | Cómo *(propuesta)* |
| :--- | :--- |
| Editar | Reescribe solo la línea de la viñeta en su `.md` y corre `verificar.py`. El commit lo hace el usuario |
| Ordenar | Mueve la viñeta dentro de su sección o a otra |
| **Dudosa y por discutir** | Dos marcas más del usuario, aparte de «Leída»: una convención puede estar leída y por discutir. Se guardan igual |
| **Por objetivo** | Se elige un objetivo, como «escribir código de FastAPI», y se ve solo lo que manda leer «Aplicación» del README de canone, con su «Se lee con» |
| **Lado a lado** | La misma sección en dos páginas, como la distribución en `flutter.md` y en `android.md` |
| **Posibles solapamientos** | Convenciones de secciones distintas que nombran los mismos términos. Es una heurística: va a dar falsos positivos |

## 4. Lo que quedó de los repositorios

- **Alcance de un cambio:** a qué repos aplica lo nuevo o reescrito, para saber qué trabajo trae una
  sesión del asistente. Lo «Sin leer» y «Releer» ya dicen qué cambió, y el mapa, dónde rige; falta verlo
  junto *(propuesta)*.

## 5. Lo que ninguna herramienta comprueba

Una IA revisa el código del repo desde una conversación cualquiera, y anota lo que encuentra con un
script de canone. El script no revisa nada: valida y guarda. El usuario también puede marcar a mano, con
un clic en Consola. Confirmado por el usuario el 2026-12-26, y que quede solo en este equipo; el detalle
es *(propuesta)*. Es una opinión con fecha: puede estar mal, y envejece con cada commit.

| Regla | Qué evita |
| :--- | :--- |
| Se muestra aparte: «Según la IA, la sigue», con otra marca que la de una herramienta | Tomarlo por comprobado |
| Cada dictamen lleva su evidencia: archivo, línea y el texto citado. El script busca esa cita en el archivo, y si no está rechaza el registro | Una evidencia inventada |
| Guarda el texto de la convención, el commit del repo y los archivos que miró. Si cambian la convención o esos archivos, pasa a «Por revisar de nuevo»; otro commit no la vence | Un dictamen viejo que parece actual |
| La IA no puede decir «Se aparta»: eso lo dice un ADR | Que una falta quede justificada sola |
| `verificar.py` le gana siempre | Dos respuestas para lo mismo |
| Una convención que no se pudo determinar se anota así | Que parezca que nadie la revisó |

### Cómo se implementa

Lo normal es pedir la revisión de un repo entero, que no cabe en una sola pasada:

1. **El script da la lista de lo que falta**: las convenciones que le aplican al repo, que
   `verificar.py` no comprueba y que no tienen un registro vigente, por página. Así la IA no repite lo
   automático, y otra conversación sigue donde quedó la anterior.
2. **La IA revisa una página y registra todos sus hallazgos juntos**, en un JSON: la convención, el
   estado, la evidencia, los archivos que miró y si se podría comprobar con una herramienta.
3. **El script valida y guarda** en una carpeta del repo que git ignora.
4. **`verificar.py --json` entrega los dos tipos juntos**, y Consola lee solo eso. Lo registrado nunca
   hace fallar el CI.
5. **Canone dice en una línea** que la revisión de un repo contra sus convenciones se registra así.

Lo que la IA marca como comprobable es la lista de candidatas para `verificar.py`: una comprobación no
gasta tokens ni envejece.

## 6. Fases

| Fase | Qué trae | Qué necesita |
| :--- | :--- | :--- |
| 2b. Registrar hallazgos | Lo de §5 | El script de canone |
| 3. Comparar | Lado a lado, por objetivo, solapamientos, dudosa y por discutir | Nada |
| 4. Editar y ordenar | Lo de §3 | Cambiar el [01](../arquitectura/01_contexto.md) §2, que dice que Consola no edita el código de los repos que administra: canone pasa a ser la excepción |

## 7. Por verificar

- Que reescribir una viñeta o moverla deje el resto del archivo igual, byte por byte.
- Cuánto acierta la IA y cuántos tokens gasta por página: se prueba primero con convenciones que
  `verificar.py` ya comprueba, para comparar.

## 8. Por decidir

1. Dónde guarda el script lo registrado. En canone no: el usuario lo descartó el 2026-12-26, y canone no
   guarda datos de las aplicaciones. `.consola/` es de Consola.
