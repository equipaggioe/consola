# Plan — secciones informativas: «Corrida» y «Gráfico»

> **Estado (verificado 2026-12-16).** Construido: «Deducido» en la columna derecha
> (`ParamsPanel._build_deduced`), con los paquetes, que solo declaran «Configurar VPS» e «Instalar
> paquetes base» (`preview=PACKAGES`), y las opciones de un solo valor («Fijas»). Las claves vacías
> que corren con su valor por defecto no salen ahí: su campo lo muestra como marca de agua. En la
> cabecera de «CONSOLA», los filtros «Errores N», «Avisos N» y «Comandos N» (`TabView`). La columna
> izquierda tiene «CONSOLA» y «EXPLORADOR» en un separador vertical (`TabView.fit_sections`,
> `section_visibility.CONSOLE_SECTIONS`).
>
> Lo que la tarea ya entrega y este plan aprovecha: `ctx.step` escribe una línea `--- <etiqueta>`
> en el log, sin aviso estructurado; `ctx.note` imprime con `✱` porque la bitácora no existe;
> `ctx.progress` no llega a ningún lado (H1 del [30](../arquitectura/30_riesgos_y_pendientes.md));
> «Health check» y «Ver eventos» devuelven un `dict` con su resumen, que hoy solo se escribe en el
> log como `clave: valor`.
>
> Nada de este plan está construido. Las decisiones marcadas *(propuesta)* no están confirmadas.
> Donde este plan y el código no coincidan, manda [`docs/arquitectura/`](../arquitectura/README.md).

## 1. Qué resuelve

| Hoy | Con este plan |
|---|---|
| Antes de ejecutar, la columna izquierda está vacía | «Corrida» muestra qué va a correr |
| El avance de una compuesta se lee buscando las líneas `---` en el log | Cada paso tiene su estado, su duración y sus errores y avisos |
| Lo que dejó la tarea es texto en el log | «Corrida» lo lista al terminar, con «Abrir carpeta» |
| Un resumen como el de «Health check» se lee como líneas `clave: valor` | «Gráfico» lo dibuja |

## 2. «Corrida»

Una sección de la columna izquierda (`AccordionSection`), en el mismo separador que «CONSOLA» y
«EXPLORADOR». Se oculta vacía y entra en «Secciones visibles» de Ver (`CONSOLE_SECTIONS`).

| Momento | Qué muestra |
|---|---|
| Antes de ejecutar | Los pasos marcados en Parámetros, en el orden en que corren; los paquetes (`preview`); las opciones fijas; los datos de §2.2 |
| Corriendo | Cada paso con su LED (pendiente, corriendo, bien, con error), su duración, la cuenta de errores y avisos y, si la tarea lo da, la barra de `ctx.progress`. Un clic en un paso lleva la consola a su encabezado |
| Al terminar | El resultado, la duración total y los archivos que dejó la tarea, con «Abrir carpeta» |

Una acción sin pasos muestra el plan, si tiene algo, y el resumen.

### 2.1 Lo que hace falta del lado de las tareas

| Pieza | Cambio |
|---|---|
| `TaskContext.step` | Además de la línea del log, avisa que empezó ese paso (id y hora). El fin de un paso es el comienzo del siguiente o el fin de la tarea. Las 41 llamadas de `services/tasks/` no cambian |
| Cuenta por paso | Los errores y avisos que pasan por `ctx.log` se suman al paso abierto |
| `TaskContext.progress` | `TaskRunner` le da un `progress_sink`, que hoy no le da (H1) |
| `TaskContext.artifact(path)` *(nuevo)* | La tarea declara un archivo o carpeta que dejó |
| Paso que no corre | Un paso desmarcado no aparece; uno que la tarea no llega a abrir porque falló antes queda «sin correr» |

### 2.2 Datos que se agregan al plan de la corrida

| Dato | De dónde sale | Qué acciones lo usan | Recomendada *(propuesta)* |
|---|---|---|---|
| Nombre de la app y dueño | `canone.origin`, que lee `git remote get-url origin` | Muchas del VPS; no está declarado por acción | Solo en las que lo usan, declarado en la capacidad como hoy `preview` |
| Carpeta de despliegue | `vps.deploy_root`: `<VPS_DEPLOY_DIR>/<repo>`, sin consultar nada | «Subir artefacto al VPS» y «Compilar ejecutable» con el paso «Subir» (`builders.upload_artifact`). El segundo deja de subir al VPS según lo decidido en el [30](../arquitectura/30_riesgos_y_pendientes.md) | En esas dos |
| Memoria de Valkey | `VALKEY_MEMORY`, o `VALKEY_PERCENT` de la RAM del VPS | «Configurar VPS» (`vps_setup`) | `VALKEY_MEMORY` si está escrita; si no, el porcentaje y la cifra con la RAM total que ya leyó la barra de estado, sin otra consulta. Sin verificar que el panel pueda leer esa cifra |

## 3. Historial

En el [30](../arquitectura/30_riesgos_y_pendientes.md) está decidido que la bitácora, el historial
y los presets van en un SQLite de la máquina (`services/store.py`). Este plan solo propone cómo se
muestra.

| # | Decisión | Recomendada *(propuesta)* | Alternativa |
|---|---|---|---|
| H1 | Dónde | Una sección propia, «Historial», en la columna izquierda | Dentro de «Corrida» |
| H2 | Qué guarda cada corrida | Fecha, duración, resultado, parámetros, la duración de cada paso y las notas de `ctx.note` | Solo fecha y resultado |
| H3 | Cuántas | Las últimas 50 por acción y repo | Sin límite |

## 4. «Gráfico»

Una sección de la columna izquierda que dibuja el resultado de las acciones que lo declaran. La
acción entrega datos, no texto, y la sección elige el dibujo por tipo.

### 4.1 Candidatos

«Datos» dice si ya existen en Consola; donde no está comprobado, lo dice.

| Acción | Gráfico | Datos |
|---|---|---|
| Health check | Semáforo de servicio y API; barras de disco y memoria; carga | `vps.health` devuelve `service`, `api`, `uptime`, carga, disco y memoria. Comprobado, aunque disco y memoria llegan como texto de `df -h` y `free -h`: habría que pedirlos en bytes |
| Ver eventos | Hace cuánto del último evento, del último crítico y del último respaldo, en color si pasa un umbral; barra de disco | `canone.events_summary` lee `lastEventAt`, `lastCriticalAt`, `lastBackupAt`, `diskFreeBytes` y `diskTotalBytes`. Comprobado. No hay cuenta de eventos por hora: para una línea de tiempo, `/api/health/events` tendría que darla |
| Estado de los runners | Por máquina, ranuras ocupadas y libres y jobs en espera; por repo, runner en línea u ocupado | `runners_status` lo arma con `registered_runners` y `queued_runs`. Sin verificar la forma exacta |
| Compilar SPA / app Flutter / ejecutable | Peso de cada archivo de salida frente a un límite, y el cambio desde la compilación anterior | La carpeta de salida (`compile_spa` la devuelve). El límite y la compilación anterior no existen: la anterior saldría del historial (§3) |
| Verificar con canone | Incumplimientos por convención y por repo | Sin verificar: `verificar.py` escribe texto y habría que ver si da una salida estructurada |
| Respaldar base / Explorar datos | Tamaño de cada tabla y de cada respaldo en el tiempo | Sin verificar: `pg_total_relation_size` y los archivos de respaldo |
| Revelar capturas | Miniaturas de las pantallas que cambiaron frente a la corrida anterior | El manifiesto `capturas.json` con el hash de cada imagen ([capturas.md](capturas.md)). Comprobado que existe; no qué guarda de la corrida anterior |
| Cualquier compuesta | Duración de cada paso a lo largo de las corridas | El historial (§3) |

### 4.2 Decisiones *(propuesta)*

| # | Decisión | Recomendada | Alternativa |
|---|---|---|---|
| G1 | Cómo entrega los datos la tarea | Un método nuevo, `ctx.figure(kind, data)`, que la sección recibe por su propio canal, como el endpoint | El valor que devuelve la tarea, que hoy ya es un `dict` en dos de ellas pero no en las demás |
| G2 | Cómo dice la acción que tiene gráfico | `Capability.figure`, como `preview` | Sin declarar: la sección aparece cuando llega un dato |
| G3 | Qué se ve al abrir la pestaña | La última lectura, con su fecha, sacada del historial | Vacía hasta correr |
| G4 | Por dónde empezar | «Health check» y «Ver eventos»: los datos ya existen y se miran seguido | «Estado de los runners» |
| G5 | Cómo se dibuja | Con widgets de Qt pintados con `theme.py` (barras y LED como los de la barra de estado), sin una biblioteca de gráficos | Qt Charts |

## 5. Decisiones de «Corrida» *(propuesta)*

| # | Decisión | Recomendada | Alternativa |
|---|---|---|---|
| C1 | Orden en la columna izquierda | «Corrida», «CONSOLA», «Gráfico», «Historial», «EXPLORADOR» | Otro |
| C2 | «Deducido» de la columna derecha | Desaparece: su contenido pasa entero a «Corrida» | Se queda y se repite |
| C3 | Archivos que deja la tarea | En «Corrida», al terminar, con `ctx.artifact` | Una sección propia |
| C4 | PID, puerto y tiempo arriba de un proceso vivo | En la cabecera de «CONSOLA», junto al endpoint, que ya está ahí. El PID hoy no se publica | En «Corrida» |
| C5 | Nombre | «Corrida» | «Plan», que deja de ser cierto al ejecutar |

## 6. Etapas

| # | Etapa | Entregable verificable |
|---|---|---|
| 1 | «Corrida» con el plan, y «Deducido» fuera de la derecha | Abrir «Configurar VPS» muestra sus pasos y paquetes a la izquierda, sin correr nada |
| 2 | Aviso estructurado de `ctx.step`, avance por paso y `progress_sink` | Correr una compuesta pinta cada paso con su LED y su duración; «Instalar SDK de Android» muestra la barra de la descarga |
| 3 | `ctx.artifact` y resumen final | «Compilar SPA» termina mostrando la carpeta de salida con «Abrir carpeta» |
| 4 | «Gráfico» con «Health check» y «Ver eventos» | Correr «Health check» dibuja el semáforo y las barras |
| 5 | `services/store.py` y «Historial» | Reabrir Consola muestra las últimas corridas de la acción y la última lectura de «Gráfico» |
| 6 | Los demás datos de §2.2 y candidatos de §4.1 | Uno por uno, cuando se confirmen |

## 7. Riesgos

| Riesgo | Mitigación |
|---|---|
| Una tarea que no llama a `ctx.step` en cada paso deja el avance mal repartido | La etapa 2 revisa las compuestas una por una |
| Las secciones nuevas rompen el orden de Tab o el contraste | Entran en `tests/test_accessibility.py`; cada LED y cada barra dicen su valor en palabras |
| A 960 × 500, cinco secciones en la columna izquierda dejan poca consola | Se ocultan vacías; la parte de cada una se guarda como hoy `layout_store.console_share`, y una plegada deja solo su cabecera |
| Un gráfico que parsea texto se rompe con el próximo cambio de la herramienta | Solo se dibuja lo que la tarea entrega como datos (G1), nunca lo que se lee del log |
