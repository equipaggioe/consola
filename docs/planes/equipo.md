# Plan — preparar el equipo igual en Windows y en NixOS

> **Estado (verificado 2026-12-30).** El desarrollador aprobó los cuatro pasos de §1. Se muda a
> NixOS en febrero de 2027.
>
> **Construido:** `setup.ps1` y `setup.nix` de canone
> ([plantilla/equipo/](https://github.com/equipaggioe/canone/tree/main/plantilla/equipo)) y «Preparar
> este equipo» en Windows ([ADR-0163](../adr/0163-un-solo-boton-prepara-este-equipo-con-el-programa-de-canone.md)).
>
> **Fases 1 y 2:** terminadas en canone (ADR-0352 y ADR-0354). Sus pruebas pasaron en GitHub
> (`fe7dddc`).
>
> **Fase 3:** terminada en Consola (`980884b`, ADR-0167) y en canone (`19c40ef`, ADR-0355). El botón
> corrió en un NixOS en la prueba de canone, y pasó.
>
> **Fase 4:** escrita (ADR-0168, y `debootstrap` en `setup.nix` de canone).
>
> **Falta:** la fase 5 de §3.

## 1. Los cuatro pasos

| Paso | Windows | NixOS |
|---|---|---|
| 1. Instalar el sistema | Instalador de Windows | Instalador de NixOS con el repo `nixos` del desarrollador |
| 2. Preparar, a mano y una sola vez | Correr `setup.ps1` desde la carpeta de canone | Correr `setup.sh` desde la carpeta de canone |
| 3. Abrir Consola | `uv sync` y `uv run python -m app.main` en `desktop/`, y elegir en ella la carpeta de canone y los repos | Igual |
| 4. Actualizar | Botón «Preparar este equipo» | El mismo botón |

- **Los repos no se descargan.** Están en un disco SATA aparte (`E:` en Windows), que guarda lo que
  sobrevive a un formateo: canone, Consola, `nixos` y los demás, con sus `.consola/config.env`. Al
  instalar el sistema, ese disco no se toca. Internet hace falta para NixOS y las herramientas.
- El paso 2 instala **todas** las herramientas, incluidas las que Consola necesita para abrir.
- El botón corre el mismo programa del paso 2, con la carpeta de canone como esté: es la que edita el
  desarrollador, así que no trae nada de GitHub.
- Qué repos están abiertos y la carpeta de canone los guarda Consola en cada equipo, no en el disco.
- Los `.venv` y los `node_modules` de un sistema no sirven en el otro: se vuelven a crear.
- El repo `nixos` no nombra a canone. Un equipo que no es para desarrollar hace solo el paso 1.
- En NixOS, el botón además aplica los cambios del repo `nixos`. La versión de NixOS la decide
  ese repo.
- En el equipo de desarrollo se actualiza con el botón. `nixos-rebuild switch` sin decirle un repo
  conserva las herramientas (§2). Con `--flake <repo nixos>` las quita, hasta volver a correr el
  programa.

## 2. Cómo se hace en NixOS sin tocar el repo `nixos`

`setup.sh` escribe en el equipo un segundo flake, que amplía el del desarrollador con
`extendModules`, y corre `nixos-rebuild switch` sobre él:

```nix
{
  inputs.base.url = "path:<carpeta del repo nixos>";
  inputs.equipo = { url = "path:<carpeta de canone>/plantilla/equipo"; flake = false; };
  outputs = { base, equipo, ... }: {
    nixosConfigurations.<equipo> = base.nixosConfigurations.<equipo>.extendModules {
      modules = [ "${equipo}/setup.nix" { canone.user = "<cuenta>"; } ];
    };
  };
}
```

- Vive en `/etc/nixos/`, donde `nixos-rebuild` busca por defecto. La primera vez, `setup.sh install`
  recibe la carpeta del repo `nixos`, en el disco de los repos; después la lee de ahí.
- *(propuesta)* Si en `/etc/nixos/` ya hay un `flake.nix` que no escribió `setup.sh`, se detiene sin
  tocarlo.
- *(propuesta)* El nombre del equipo es el del sistema, y la cuenta, la que corrió `sudo`.
- `path:` copia la carpeta entera al almacén de Nix, que lee cualquier cuenta, también lo que git
  ignora. Por eso apunta a `plantilla/equipo` y no a todo canone.
- El repo `nixos` puede ser una carpeta sin git ni GitHub: `path:` no los usa.
- Actualizar es `nix flake update` en esa carpeta y `nixos-rebuild switch`. Sin el primero, un cambio
  del repo `nixos` no se aplica, y Nix no avisa.

Comprobado el 2026-12-30 con Nix 2.36.1, una copia del repo `nixos` y datos de hardware inventados.
Se evaluó la configuración completa, sin construirla ni arrancarla:

| Qué | Resultado |
|---|---|
| Ampliar el flake del repo `nixos` sin tocarlo | Funciona con NixOS 26.05 y 26.11 |
| Qué versión de NixOS queda | La del `flake.lock` del repo `nixos`. Sin ese archivo, que hoy falta, la más nueva de su rama |
| `root` lee un repo de otra cuenta | Con `path:`, sí. Con `git+file:` falla |
| VS Code en 26.11 | Entra la 1.150.0, con `nixpkgs.config.allowUnfree` |

La fase 2 lo construyó y lo arrancó en un NixOS 26.11 simulado: `setup.sh` dejó las 15 herramientas en
`ok`, también al repetirlo y después de un `nixos-rebuild switch` sin `--flake`, aplicó un cambio del
repo y no tocó un `flake.nix` ajeno.

Por probar:

- Que las variables de `setup.nix` lleguen a Consola en una sesión de escritorio. En una de terminal,
  llegan.

### El disco de los repos en NixOS

- Necesita siempre la misma ruta, porque el segundo flake la nombra. El repo `nixos` ya monta un disco
  de datos en `/mnt/data` (`modules/storage.nix`).
- Ese archivo lo espera en ext4, y el disco es NTFS. Hay que cambiarlo ahí, o pasar el disco a ext4
  (§5).
- Comprobado en la fase 2, en un disco NTFS con el controlador `ntfs3` de Linux: funcionan git,
  `uv sync`, `pnpm`, compilar una app de Flutter para Android y abrir Consola sin pantalla.
- El disco se monta a nombre de la cuenta (`uid` y `gid`). Lo que `root` crea ahí queda de `root`, y la
  cuenta no lo puede cambiar.

## 3. Qué falta, en orden

| Fase | Repo | Qué | Está lista cuando |
|---|---|---|---|
| 1, hecha | canone | `setup.ps1 install` sin `-Tools` instala todo, también VS Code | El job `windows` de `equipo.yml` instala así |
| 2, hecha | canone | `setup.sh` con `status` e `install` (§2), su prueba, la sección «NixOS» de `equipo.md` y un ADR | El job `nixos` de `equipo.yml` amplía un flake de prueba que no nombra a canone, todo queda en `ok`, y Consola abre ahí sin pantalla (`QT_QPA_PLATFORM=offscreen`), desde un disco NTFS |
| 3, hecha | consola | El botón en NixOS (`services/workstation.py`). El estado sale de `setup.sh status`, que compara con las versiones de la carpeta de canone, y se instala con `setup.sh`, como root (`services/elevation.py`). La casilla dice «VS Code» | El botón muestra el estado y aplica en NixOS |
| 4, escrita | consola | `services/host.py` toma PostgreSQL del `PATH`, su puerto del socket, y Konsole como terminal. La distro de runners y la de pruebas se crean con sus archivos en `/etc/systemd/system.control` | Hecho el 2026-12-31: en un NixOS simulado, los comandos de Consola crearon la distro, que volvió al reiniciar, y la borraron. Falta abrir la terminal en un escritorio |
| 5 | los tres | Los cuatro pasos de punta a punta en NixOS. Dónde está sin decidir (§5) | Antes de la mudanza |

- Las pruebas grandes (NixOS, Android) corren en GitHub, no en el equipo: el disco no alcanza.
  Probar en GitHub pide commit y push, que el desarrollador pide aparte.
- El paso 1 en NixOS depende de lo pendiente del repo `nixos`: `hardware-configuration.nix` y los
  valores sin llenar de `host.nix`, `flake.lock` y el formato del disco de los repos. No es
  parte de este plan.
- Un clon nuevo de Consola no abre con `uv sync` y nada más: falta compilar `rc_resources.py`, que git
  no guarda. En el disco de los repos ya está.

## 4. Decidido además el 2026-12-30

| Qué | Por qué | Fase |
|---|---|---|
| VS Code entra en `setup.ps1` y en `setup.nix` | Es de desarrollo, y hoy se instala a mano | 1 y 2 |
| En NixOS, el botón tiene las mismas casillas que en Windows (2026-12-31). Reemplaza a mostrarlas sin poder elegir | Qué herramientas tiene el equipo sí se puede elegir, aunque NixOS las aplique juntas | 3 |
| El repo `nixos` pasa de NixOS 26.05 a 26.11 | canone está probado en 26.11 | 5, antes de la prueba |

- VS Code no es software libre: `setup.nix` tiene que permitirlo en NixOS.
- *(propuesta)* `setup.ps1` baja una versión fija de VS Code, con su SHA-256, y acepta cualquiera que
  ya esté: se actualiza solo, y su instalador se detiene si VS Code está abierto.

## 5. Sin decidir

| Qué | Propuesta |
|---|---|
| Dónde se prueba la fase 5 | Lo automático, en GitHub. Lo visual, en el equipo real, el día de la mudanza: una máquina virtual pide unos 25 GB, y en `E:` quedan 15 |
| Formato del disco de los repos | Seguir en NTFS mientras haya un Windows que lo use: los proyectos funcionan ahí (§2). Windows no abre ext4 por sí solo, y pasarlo a ext4 obliga a vaciarlo: unos 880 GB |
| Dónde se encuentran los programas del paso 2 | Siguen en `plantilla/equipo/` de canone, y el `README.md` de Consola lleva los comandos para copiar, en «Preparar un equipo nuevo» |
| Los `.vscode/settings.json` de los repos apuntan a `.venv/Scripts/python.exe`, que solo existe en Windows | Una convención de canone para una ruta que sirva en los dos sistemas |
