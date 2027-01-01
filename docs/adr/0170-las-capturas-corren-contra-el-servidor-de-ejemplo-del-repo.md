# ADR-0170 · Las capturas corren contra el servidor de ejemplo del repo, y no contra uno ficticio

- **Estado:** Aceptada. El desarrollador confirmó el 2026-12-31 construir el servidor desechable y adaptar los tres repos con cámara. Se eligió al construirlo *(propuesta)*: los puntos 3 a 6, y el nombre «Servidor de ejemplo»
- **Fecha:** 2026-12-31
- **Alcance:** desktop: `services/sample_server.py`, `services/tasks/images.py`, `services/tasks/testing.py`, `assets/camera/`, y la cámara de cada repo; reemplaza a [ADR-0050](0050-las-capturas-no-tocan-la-base.md) y a [ADR-0053](0053-el-servidor-ficticio-tambien-mapea-las-escrituras.md)

## Contexto

El ADR-0050 hizo que los clientes hablaran con un servidor ficticio, para no cargar datos en la base de trabajo ni depender de lo que hubiera en ella. El 2026-12-31 había tres cámaras y tres formas: Navetta y Vettore con sus respuestas escritas a mano, 760 líneas entre rutas y datos, y Banditore contra su servidor real, en una base que creaba en el PostgreSQL de trabajo con la contraseña del administrador. La de Banditore ya no corría: le faltaban campos de `Settings`, y el servidor no arranca con un superusuario.

Para darle esa contraseña sin que leyera `config.env` se había construido que cada cámara declarara las claves que necesita. Resolvía el síntoma: una cámara no tiene por qué recibir ningún secreto.

## Decisión

1. Las capturas corren contra el servidor de ejemplo del repo: `server.py` de canone (su ADR-0360) lo levanta en la distro de pruebas, con una base propia, credenciales inventadas y los datos de `mock_data/`, y lo borra al terminar.
2. Consola lo levanta antes de la cámara y lo detiene después, también si falla. La cámara no recibe ninguna clave de la configuración.
3. El mismo programa tiene su botón, «Servidor de ejemplo», para probar una app en un teléfono. «Mandar notificaciones de verdad» le pasa la cuenta de Firebase por la entrada.
4. El servidor escucha siempre en el 8000, al que apunta el Vite de un repo de canone, y se reinicia por el 8001. Con uno de los dos ocupado, corta.
5. El kit lo devuelve a sus datos antes de cada tema e idioma (`resetServer`), y una prueba de Flutter, cuando ya arrancó.
6. Lo que otra persona hace mientras se captura, como el conductor que empieza el viaje que espera un pasajero, lo hace la cámara por la API.

## Consecuencias

- Una captura muestra lo que hace el servidor: si una ruta cambia, la cámara falla o la pantalla cambia.
- Los datos de las capturas y los de ejemplo del servidor son los mismos.
- Las capturas piden la distro de pruebas: la de WSL en Windows, y el contenedor en Linux, al que se le montan la carpeta del repo y la de canone mientras corre el servidor.
- Una corrida tarda entre 20 y 45 segundos más, lo que tarda en levantarse el servidor.
- Dos corridas no dan la misma imagen si la pantalla muestra la hora. La comparación de hashes del manifiesto dice que cambió.
- Lo que el servidor no puede leer, como los mensajes de Vettore, lo sigue escribiendo la cámara en cada cliente.

## Descartado

- **Seguir con el servidor ficticio:** no pide una base, pero cada repo repite a mano las respuestas de su servidor.
- **Que la cámara declare las claves que necesita:** le da la contraseña del administrador a un programa del repo para algo que Consola y canone ya saben hacer.
- **Que cada cámara levante su servidor:** son tres copias de lo mismo, y la de Banditore se separó sin que nadie lo notara.
