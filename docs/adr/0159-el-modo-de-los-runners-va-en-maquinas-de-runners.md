# ADR-0159 · El modo de los runners va en «Máquinas de runners»

- **Estado:** Aceptada. El 2026-12-28 el desarrollador aprobó juntar los dos botones y propuso pasar «Reiniciar WSL» y «Borrar distro» a «Opciones». Los nombres de las secciones nuevas y de «Borrar distro de runners» se eligieron al construirlo *(propuesta)*.
- **Fecha:** 2026-12-28
- **Alcance:** desktop: `services/catalog.py`, `services/tasks/runners.py`, `widgets/params_panel.py`

## Contexto

Cuándo corren los runners de este equipo se elegía en «Runners locales», que no servía si la máquina era otra, y la máquina, en «Máquinas de runners». Bajo «Linux», las casillas de reiniciar y borrar se dibujaban igual que las máquinas y se leían como una más.

## Decisión

1. Sale `runners_power`. Cada sistema tiene su modo debajo de su máquina, habilitado con la local marcada.
2. El modo que no cambia no se toca, y cambiarlo no prepara la máquina.
3. «Reiniciar WSL» y «Borrar distro de runners» van en «Opciones», junto a «Preparar de nuevo». Salen `AxisDef.under` y `AxisDef.absent_reason`, que nadie más usa.

## Consecuencias

- El nombre del botón de borrar dice de qué distro es, porque ya no está bajo «Linux».
