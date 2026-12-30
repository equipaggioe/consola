# ADR-0165 · Consola abierta respalda una vez al día, y restaura en el VPS

- **Estado:** Aceptada. El desarrollador confirmó el 2026-12-29 los puntos 1 a 4, y pidió restaurar desde Consola. Se eligieron al construirlo *(propuesta)* los puntos 5 a 8.
- **Fecha:** 2026-12-29
- **Alcance:** desktop: `services/backups.py`, `services/backup_schedule.py`, `services/tasks/backups.py`, `services/protection.py`, `services/catalog.py`, `widgets/workspace_status_bar.py`

## Contexto

«Respaldos del VPS» ([ADR-0164](0164-los-respaldos-del-vps-van-en-un-boton-que-empieza-apagado.md)) solo respaldaba a mano, y restaurar era seguir los pasos de canone. El desarrollador quiere respaldos programados sin instalar un programa ni un timer en el sistema.

## Decisión

1. Un tercer modo, «Solo con Consola abierta»: respalda Consola misma, sin nada del sistema.
2. Una vez al día por repo: cuando el último respaldo tiene más de 24 horas. Al abrir Consola se piden los atrasados.
3. Solo los repos abiertos que ya tengan un respaldo. El primero se hace a mano, y prueba que el VPS deja entrar.
4. Si uno falla, lo dice y lo intenta otra vez una hora después.
5. El aviso va en la barra de estado, en todas las pestañas, y un clic abre el motivo.
6. Cuándo fue el último respaldo se lee de la carpeta de restic, sin guardarlo aparte.
7. «Restaurar en el VPS» es otra acción del mismo botón, en rojo. La frenan los seguros del VPS y de la base, y funciona también en «Apagado».
8. Restaura con `database.py restore` de canone (ADR-0348 de canone).

## Consecuencias

- Un día sin abrir Consola es un día sin respaldo.
- Restaurar pide que el VPS tenga el `database.py` nuevo: «Configurar VPS» con «Instalar infraestructura» una vez.
- Lo que entró al VPS después del respaldo se pierde al restaurarlo.

## Descartado

- **Una tarea del sistema:** respaldaría con Consola cerrada, pero es otra pieza que instalar, distinta en Windows y en NixOS.
- **Respaldar todos los repos con `VPS_IP`:** los que todavía no autorizaron a este equipo fallarían cada hora.
