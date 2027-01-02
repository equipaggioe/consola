# ADR-0172 · La paginación de Windows se amplía desde Consola, y la barra la muestra

- **Estado:** Aceptada. El 2027-01-02 el desarrollador pidió el botón, que los tamaños se pudieran configurar sin un valor de entrada, una casilla por disco con el tamaño recomendado, y la paginación sola en la barra. Se eligió al construirlo *(propuesta)*: los puntos 4 a 6 y el color de aviso del 7
- **Fecha:** 2027-01-02
- **Alcance:** desktop: `services/page_file.py`, `services/catalog.py`, `services/tasks/workstation.py`, `services/host.py`, `services/sysinfo.py`, `widgets/workspace_status_bar.py`

## Contexto

Windows no entrega entre todos los programas más memoria que la RAM más la paginación. La automática va solo en el disco de Windows y crece hasta un octavo de él: con 16 GB de RAM y un disco de 128, el límite son unos 32 GB. Al agotarse se cerraron las ventanas de VS Code, y la barra, que solo decía la RAM, no lo mostraba.

## Decisión

1. «Paginación de Windows» (`set_page_file`), en «Equipo» y solo en Windows, pone la paginación también en otros discos, o vuelve a la automática.
2. Cada disco es una casilla que dice el tamaño recomendado. Su espacio se ve en la barra.
3. El tamaño inicial y el máximo de cada disco los escribe el usuario, sin valor de entrada.
4. *(propuesta)* El tamaño recomendado es el de la RAM, sin pasar de la mitad del espacio del disco. Un `pagefile.sys` que ya está ahí cuenta como espacio, también si Windows dejó de usarlo.
5. *(propuesta)* Un disco sin marcar se queda sin paginación, y el de Windows conserva la suya con el tamaño que él le da.
6. *(propuesta)* Consola escribe `PagingFiles` en el registro, comprueba que quedó y no reinicia el equipo.
7. La barra muestra «Paginación» sola, después de la RAM de este equipo y con sus reglas: en la pestaña de la marca, leída al entrar y con un clic ([ADR-0119](0119-ver-no-detiene-las-animaciones-ni-oculta-la-ram-ni-los-discos.md), [ADR-0129](0129-la-barra-va-de-los-candados-a-las-herramientas-los-runners-y-el-vps.md)). *(propuesta)* Va en color de aviso cuando queda por pedir el 15 % o menos de la RAM más la paginación, aunque la cifra diga que hay libre.

## Consecuencias

- El cambio pide el administrador y vale después de reiniciar.
- En la pestaña de un repo no se ve que la memoria se acaba: ahí la barra habla del VPS.

## Descartado

- **Una cifra con la RAM y la paginación juntas:** repetía la RAM dentro de otra.
- **Leerla sola cada 10 s y mostrarla en un repo solo cuando queda poca:** se separaba de cómo se leen y se muestran la RAM y los discos.
