# Plan: datos propios cifrados, que no son de ningún repo

> **Estado (verificado 2026-12-31).** Idea sin aprobar: no hay nada construido. Todo lo de este
> plan es propuesta y espera confirmación. Depende de conectar la
> [configuración cifrada](boveda.md), que crea la clave.

## Objetivo

Guardar en Consola, cifrados, datos que canone no usa: datos que no son secretos pero conviene tener
ordenados, y contraseñas que no son de la configuración de un repo.

## Cómo es hoy

| Hecho | Dónde |
|---|---|
| Las contraseñas de root y de sudo del VPS ya son campos de la configuración de cada repo, así que se cifran con ella | `ROOT_PASSWORD` y `SUDO_PASSWORD`, en `services/settings.py` |
| Consola solo escribe en la configuración las claves que conoce, y descarta cualquier otra | `envfile.render_config` |
| Cifrar, leer y escribir un archivo con la clave del llavero ya está construido | `services/vault.py` |

## Propuesta

- Un archivo cifrado más, del equipo y no de un repo, con la misma clave que los `config.age`.
- Una pantalla en Consola con entradas de nombre, valor y nota, agrupadas como se quiera. Un valor
  se marca como secreto y entonces se muestra oculto.
- Nada de ese archivo se entrega a los programas de los repos, a las cámaras ni a los servidores.
- Se puede abrir sin Consola con `age` y la copia de la clave, como los demás.

## Por decidir

| Pregunta | Propuesta |
|---|---|
| Qué entra | Datos de tus máquinas y servicios. Las contraseñas personales, no |
| Dónde queda el archivo | En una carpeta que eliges, como la de los respaldos, para poder copiarlo |
| Cómo se respalda | Entra en «Exportar configuración», sin descifrarlo |
| Si se hace junto con la vista de los secretos de todos los repos, de [boveda.md](boveda.md#por-decidir) | Sí: es la misma pantalla de buscar, mostrar y copiar |

El 2026-12-28 la configuración cifrada se acotó a las contraseñas de los repos, no a las
personales. Meter las personales aquí cambia ese alcance.

## Fases

| Fase | Cómo se comprueba |
|---|---|
| 1. El archivo: leer, escribir y no pisar el que no se abre | Pruebas con datos falsos, y abrirlo con `age` |
| 2. La pantalla: agregar, editar, borrar, buscar y copiar | Pruebas de la ventana, y a mano |
