"""Build group.

The version bump is one atomic capability for the three manifests
(`pubspec.yaml`, `package.json`, `pyproject.toml`), the upload is
another, and all that is each builder's own is the compile step. Only
the executable still bumps the version and publishes on the VPS: the
mobile app and the SPAs compile and nothing else (ADR-0059).
"""

from __future__ import annotations

import base64
import json
import platform
import re
import shutil
import tempfile
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QLocale
from PySide6.QtGui import QImage

from app.services import (
    canone,
    files,
    icons,
    palettes,
    process,
    ssh,
    targets,
    toolchain,
    versioning,
    vps,
)
from app.services.context import TaskContext
from app.services.errors import TaskError
from app.services.host import HOST
from app.services.registry import registry
from app.services.tasks import raster


def _target(ctx: TaskContext, kind: str, name: str = "") -> targets.Target:
    return targets.pick(ctx.root, (kind,), name)


def _mobile(ctx: TaskContext, name: str = "") -> targets.Target:
    """Return the repo's mobile app, whether Flutter or Flet.

    Both types are looked for together because the framework is not a
    choice of whoever presses the button: it is a property of the
    folder, and `compile_flutter` reads it by itself.
    """
    return targets.pick(ctx.root, targets.MOBILE_APP, name)


# --- cross-cutting atomic ---


def bump_version(ctx: TaskContext, directory: str = "", mode: str = "patch") -> tuple[str, str]:
    """Bump the version in the manifest, of any of the three types.

    It has its own button because bumping the version without compiling
    yet is a real operation: it happens on closing a change, before
    deciding whether to publish.
    """
    folder = ctx.path(directory) if directory else ctx.root
    manifest = versioning.find_manifest(folder)
    previous = versioning.read_version(manifest)
    new = versioning.bump(previous, mode)
    versioning.write_version(manifest, new)
    ctx.ok(f"{manifest.name}: {previous} -> {new}")
    return previous, new


def upload_artifact(
    ctx: TaskContext, local: Path, remote_rel: str = "", *, chmod: str = ""
) -> str:
    """Upload an artifact to the VPS, keeping its repo-relative path.

    Its own button: re-uploading a compiled APK after a network cut
    should not force recompiling it.

    `chmod` is for what executes on the other side: `scp` does not keep
    the execute bit, so a binary uploaded without this arrives useless.
    Other artifacts (an APK, an SPA's folder) are served, not executed,
    and do not need it.
    """
    if not local.exists():
        raise TaskError(
            QCoreApplication.translate("builders", "No existe el artefacto: {0}").format(local)
        )
    rel = remote_rel or local.relative_to(ctx.root).as_posix()
    remote = ssh.resolve_remote(ctx.config)
    destination = ssh.upload(ctx, remote, local, vps.remote_path(ctx.config, rel), chmod=chmod)
    ctx.ok(QCoreApplication.translate("builders", "Subido: {0}").format(destination))
    return destination


# --- Flutter and Flet steps ---


# The upload key that signs an Android app, as CI receives it in its
# secrets of the same names: the .jks goes in base64 (ADR-0103).
SIGNING_KEYS = (
    "UPLOAD_KEYSTORE",
    "UPLOAD_STORE_PASSWORD",
    "UPLOAD_KEY_ALIAS",
    "UPLOAD_KEY_PASSWORD",
)
_ANDROID = ("apk", "aab")


@contextmanager
def _signing(
    ctx: TaskContext, app_dir: Path, kind: str, platform_id: str
) -> Generator[dict[str, str]]:
    """Sign an Android build with the upload key of config.env, if any.

    Flutter reads `android/key.properties`, written only for the build
    and deleted after it; one the app already has stays and signs. Flet
    reads its `FLET_ANDROID_SIGNING_*` variables, which this yields.
    """
    if platform_id not in _ANDROID or not ctx.config.get("UPLOAD_KEYSTORE"):
        yield {}
        return
    values = {key: ctx.config.require(key) for key in SIGNING_KEYS}
    ctx.guard(values["UPLOAD_STORE_PASSWORD"])
    ctx.guard(values["UPLOAD_KEY_PASSWORD"])
    properties = app_dir / "android" / "key.properties"
    if kind == toolchain.FLUTTER and properties.exists():
        ctx.info(
            QCoreApplication.translate(
                "builders", "{0} ya tiene android/key.properties: firma con esa llave."
            ).format(app_dir.name)
        )
        yield {}
        return
    with tempfile.TemporaryDirectory() as folder:
        store = Path(folder) / "upload.jks"
        store.write_bytes(base64.b64decode(values["UPLOAD_KEYSTORE"], validate=True))
        if kind != toolchain.FLUTTER:
            yield {
                "FLET_ANDROID_SIGNING_KEY_STORE": str(store),
                "FLET_ANDROID_SIGNING_KEY_STORE_PASSWORD": values["UPLOAD_STORE_PASSWORD"],
                "FLET_ANDROID_SIGNING_KEY_ALIAS": values["UPLOAD_KEY_ALIAS"],
                "FLET_ANDROID_SIGNING_KEY_PASSWORD": values["UPLOAD_KEY_PASSWORD"],
            }
            return
        properties.write_text(
            f"storeFile={store.as_posix()}\n"
            f"storePassword={values['UPLOAD_STORE_PASSWORD']}\n"
            f"keyAlias={values['UPLOAD_KEY_ALIAS']}\n"
            f"keyPassword={values['UPLOAD_KEY_PASSWORD']}\n",
            encoding="utf-8",
        )
        try:
            yield {}
        finally:
            properties.unlink(missing_ok=True)


def compile_flutter(ctx: TaskContext, directory: str = "", platform_id: str = "apk") -> Path:
    """Compile the app for one platform.

    It is the only step that changes between Flutter and Flet, and
    between platforms.

    The API's URL enters through `--dart-define` from the configuration:
    the same source the debug launcher uses, so release and debug do not
    point to different servers by accident. Flet has no `--dart-define`
    of its own: it passes it to its underlying `flutter build` with
    `--flutter-build-args`.

    On web the app goes at its host's root, Flutter's default: each
    piece has its own (ADR-0065).

    There is no offline: the service worker Flutter generates
    unregisters itself (its `--pwa-strategy` is deprecated and caches
    nothing), so the app installs through its `manifest.json` but only
    works online.
    """
    app = _mobile(ctx, directory)
    kind = toolchain.detect_app_kind(app.path)
    destination = toolchain.BUILD_PLATFORMS[platform_id]
    api = ctx.config.require("API_URL")
    define = f"--dart-define=API_BASE_URL={api}"

    with _signing(ctx, app.path, kind, platform_id) as signing:
        if kind == toolchain.FLUTTER:
            ctx.run(
                [*toolchain.flutter_cmd(), "build", destination.flutter, "--release", define],
                cwd=app.path,
            )
        else:
            # The environment variable stays for the Python code that
            # reads it when packaging.
            ctx.run(
                [
                    *toolchain.flet_cmd(),
                    "build",
                    destination.flet,
                    f"--flutter-build-args={define}",
                ],
                cwd=app.path,
                env={"API_BASE_URL": api, **signing},
            )

    pattern = destination.output(kind)
    output = _newest(app.path, pattern)
    if output is None:
        raise TaskError(
            QCoreApplication.translate(
                "builders", "El build {0} termino pero no aparecio nada en {1}."
            ).format(destination.label, pattern)
        )
    output = _deliver(ctx, app.path, platform_id, output)
    ctx.ok(f"{destination.label}: {output} ({files.human_size(files.size_of(output), QLocale())})")
    return output


def _newest(base: Path, pattern: str) -> Path | None:
    found = list(base.glob(pattern))
    return max(found, key=lambda p: p.stat().st_mtime, default=None)


def _out_dir(ctx: TaskContext, app_dir: Path, platform_id: str) -> Path | None:
    """Return the `config.env` folder for the build, if any.

    Empty, the build stays where the framework leaves it. It is relative
    to the app's folder, like the default paths the field shows.
    """
    value = ctx.config.get(toolchain.out_key(platform_id))
    return app_dir / value if value else None


def _deliver(ctx: TaskContext, app_dir: Path, platform_id: str, output: Path) -> Path:
    """Copy the build to the configured folder, if any.

    It copies and does not ask the framework to compile there: Flutter
    only accepts `--output` on web, and this way all seven platforms
    work the same on both frameworks. An APK or IPA lands *inside* the
    folder; a web or desktop build, already a folder, *becomes* it.
    """
    folder = _out_dir(ctx, app_dir, platform_id)
    if folder is None:
        return output
    destination = folder / output.name if toolchain.BUILD_PLATFORMS[platform_id].suffix else folder
    files.copy(output, destination)
    return destination


# --- release manifest ---
#
# Which version is published is a fact of the artifact, not server
# configuration. The builder writes it, the only one who knows the
# version at the exact moment it stops being an intention.
#
# It is the usual convention for updates: Sparkle's appcast,
# electron-updater's `latest.yml`, Tauri's `latest.json`. Flutter itself
# emits `build/web/version.json`, which is this for one platform.
#
# It is no new source of truth: it derives from the subproject's
# manifest when publishing, so nothing has to stay in sync by hand.

RELEASES_DIR = "releases"


def _release_manifest(
    ctx: TaskContext, app: str, platform_id: str, artifact: Path, manifest: Path
) -> Path:
    """Write `releases/<app>/<platform>.json`: what is published.

    `sha256` goes only when the artifact is a file: a web build is a
    tree, and a hash per file is not what anyone will verify. Without
    it, the rest of the manifest still serves.
    """
    version = versioning.read_version(manifest)
    data: dict[str, str | int] = {
        "app": app,
        "platform": platform_id,
        "version": version.split("+", 1)[0],
    }
    if "+" in version:
        data["build"] = int(version.split("+", 1)[1])
    data["artifact"] = artifact.name
    if artifact.is_file():
        data["sha256"] = files.digest(artifact)
    data["published_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    destination = ctx.root / RELEASES_DIR / app / f"{platform_id}.json"
    files.write_text(destination, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    ctx.ok(
        QCoreApplication.translate("builders", "Release {0}/{1}: {2}").format(
            app, platform_id, data["version"]
        )
    )
    return destination


def _publish_release(
    ctx: TaskContext, app: str, platform_id: str, artifact: Path, manifest: Path
) -> None:
    """Write the release manifest and upload it with the artifact."""
    upload_artifact(ctx, _release_manifest(ctx, app, platform_id, artifact, manifest))


# --- Vite steps ---


def install_node_modules(ctx: TaskContext, directory: str = "") -> None:
    """Run `pnpm install`, as canone's sveltekit.md asks (ADR-0072)."""
    spa = _target(ctx, targets.SPA_VITE, directory)
    ctx.run([*toolchain.pnpm_cmd(), "install"], cwd=spa.path)


def compile_spa(ctx: TaskContext, directory: str = "") -> Path:
    """Run `pnpm run build`.

    The SPA goes at its host's root, so Consola leaves nothing inside:
    the build is the repo's as is (ADR-0065).
    """
    spa = _target(ctx, targets.SPA_VITE, directory)
    ctx.run([*toolchain.pnpm_cmd(), "run", "build"], cwd=spa.path)
    output = _spa_output(spa)
    ctx.ok(
        QCoreApplication.translate("builders", "Build de {0}: {1} ({2})").format(
            spa.name, output, files.human_size(files.size_of(output), QLocale())
        )
    )
    return output


def _spa_output(spa: targets.Target) -> Path:
    """Return the folder the build left.

    That is `dist/` in bare Vite and `build/` in SvelteKit's adapters.
    It looks at the disk and not `vite.config.*` because the output may
    be declared by a plugin.
    """
    for candidate in ("dist", "build"):
        output = spa.path / candidate
        if output.is_dir():
            return output
    raise TaskError(
        QCoreApplication.translate("builders", "{0} no tiene carpeta dist/ ni build/.").format(
            spa.name
        )
    )


# `sv create` lays out the skeleton, with TypeScript, Prettier, ESLint
# and adapter-static. Then the template of canone goes on top, plus the
# `ssr = false` of a static SPA (ADR-0072).
_SV = "sv@1.2.0"
_SPA_TEMPLATE = (".gitignore", ".prettierrc", "uno.config.ts", "vite.config.ts")
# Where `_create_spa` writes `paths.base` in the template's
# vite.config.ts.
_SPA_PATHS = "paths: { relative: false }"

_SPA_FILES = {
    "src/routes/+layout.ts": """\
export const ssr = false;
""",
    "src/routes/+layout.svelte": """\
<script lang="ts">
	import 'virtual:uno.css';
	import favicon from '#lib/assets/favicon.svg';

	let { children } = $props();
</script>

<svelte:head>
	<link rel="icon" href={favicon} />
</svelte:head>

{@render children()}
""",
    "src/routes/+page.svelte": """\
<main class="min-h-screen grid place-items-center">
	<h1 class="text-2xl font-semibold">{NAME}</h1>
</main>
""",
}


def _generate_colors(ctx: TaskContext, template: Path) -> None:
    """Generate the `src/lib/colors.ts` that `uno.config.ts` imports.

    It comes from the repo's tokens.

    A repo without them takes the canone starting point (transversal.md
    of canone, «Tema»).
    """
    generator = ctx.root / "scripts" / "tokens.py"
    if not generator.is_file():
        generator.parent.mkdir(exist_ok=True)
        shutil.copyfile(template / "scripts" / "tokens.py", generator)
    tokens = ctx.root / "brand" / "tokens"
    if not tokens.is_dir():
        shutil.copytree(template / "brand" / "tokens", tokens)
    ctx.run([*toolchain.python_cmd(), str(generator)], cwd=ctx.root)


def _set_base(vite: Path, base: str) -> None:
    """Write `paths.base` into the `vite.config.ts` of canone.

    The web and the panel go on their path of the domain (sveltekit.md
    of canone, «Entrega»). A template without the `paths` this expects
    stops: the SPA would build for the root, and Caddy would serve it
    broken.
    """
    text = vite.read_text(encoding="utf-8")
    if text.count(_SPA_PATHS) != 1:
        raise TaskError(
            QCoreApplication.translate(
                "builders", "{0} no trae {1}: no se puede fijar paths.base en {2}."
            ).format(vite.name, _SPA_PATHS, base)
        )
    paths = _SPA_PATHS.replace(" }", f", base: '{base}' }}")
    vite.write_text(text.replace(_SPA_PATHS, paths), encoding="utf-8", newline="\n")


# repositorio.md of canone: a piece's folder says where it runs, with a
# word of the domain after a hyphen when two run in the same place:
# `web`, `web-vendor`. These are the places of each kind of skeleton.
# The Qt app goes only in `desktop/`, where CI's job and verificar.py of
# canone look for it, and so does no Flutter app: verificar.py would
# take it for the Qt one.
_PLACES = {
    "sveltekit": ("web", "panel", "landing"),
    "qt": ("desktop",),
    "flet": ("mobile", "desktop"),
    "flutter": ("mobile",),
}
_FOLDER = re.compile(r"([a-z]+)(-[a-z][a-z0-9]*)?")


def create_skeleton(ctx: TaskContext, kind: str = "sveltekit", folder: str = "") -> Path:
    """Create a piece's skeleton in the repo from canone's template.

    `kind` is the platform: a SvelteKit SPA, or a Qt, Flet or Flutter
    app. `folder` is the piece's folder, named as repositorio.md of
    canone says (`_PLACES`); empty, the kind's default
    (`canone.SKELETON_FOLDERS`). The skeleton opens and passes its own
    tests; what it does is the product's.
    """
    creators = {
        "sveltekit": _create_spa,
        "qt": _create_qt,
        "flet": _create_flet,
        "flutter": _create_flutter,
    }
    create = creators.get(kind)
    if create is None:
        raise TaskError(
            QCoreApplication.translate("builders", "No hay plantilla de pieza para {0}.").format(
                kind
            )
        )
    folder = folder.strip() or canone.SKELETON_FOLDERS[kind]
    _check_folder(kind, folder)
    destination = ctx.path(folder)
    if destination.exists():
        raise TaskError(
            QCoreApplication.translate("builders", "Ya existe {0}.").format(destination)
        )
    return create(ctx, destination)


def _check_folder(kind: str, folder: str) -> None:
    """Stop unless repositorio.md of canone allows `folder`."""
    places = _PLACES[kind]
    match = _FOLDER.fullmatch(folder)
    if match is not None and match[1] in places and (kind != "qt" or not match[2]):
        return
    if kind == "qt":
        raise TaskError(
            QCoreApplication.translate(
                "builders",
                "La app de Qt va en desktop/: ahí la buscan el CI y verificar.py de canone.",
            )
        )
    raise TaskError(
        QCoreApplication.translate(
            "builders",
            "«{0}» no sirve de carpeta: dice dónde corre la pieza ({1}), y si hay dos en "
            "el mismo lugar, una palabra del dominio después de un guion, como {2}-admin.",
        ).format(folder, ", ".join(places), places[0])
    )


def _create_spa(ctx: TaskContext, destination: Path) -> Path:
    """Create a blank SPA in the repo.

    SvelteKit, TypeScript, runes, UnoCSS.

    It stays ready for the other Vite buttons: `serve_vite` and
    `build_vite` discover it by its `vite.config.ts`.
    """
    name = destination.name
    template = canone.spa_template(ctx.config)
    pnpm = toolchain.pnpm_cmd()

    ctx.run(
        [
            *pnpm,
            "dlx",
            _SV,
            "create",
            name,
            "--template",
            "minimal",
            "--types",
            "ts",
            "--add",
            "prettier",
            "eslint",
            "sveltekit-adapter=adapter:static",
            "--install",
            "pnpm",
        ],
        cwd=ctx.root,
    )
    ctx.run([*pnpm, "add", "--save-dev", "unocss"], cwd=destination)
    version = ctx.capture([*pnpm, "--version"])
    ctx.run([*pnpm, "pkg", "set", f"packageManager=pnpm@{version}"], cwd=destination)

    (destination / "prettier.config.js").unlink()
    for file in _SPA_TEMPLATE:
        shutil.copyfile(template / file, destination / file)
    base = canone.BASES.get(name)
    if base:
        _set_base(destination / "vite.config.ts", base)
    for rel, content in _SPA_FILES.items():
        (destination / rel).write_text(
            content.replace("{NAME}", name), encoding="utf-8", newline="\n"
        )
    ctx.run([*pnpm, "exec", "prettier", "--write", "."], cwd=destination)
    _generate_colors(ctx, template.parent)

    ctx.ok(QCoreApplication.translate("builders", "SPA creada en {0}").format(destination))
    ctx.note(QCoreApplication.translate("builders", "Nueva SPA {0}").format(name))
    return destination


# The words of canone's template that stand for what each repo names:
# the product, the piece and the reverse domain of the bundle id.
_PRODUCT = "PRODUCTO"
_PIECE = "PIEZA"
_REVERSE_DOMAIN = "DOMINIO-INVERSO"
# The words that the template leaves for the product to fill: who
# publishes it, and its team and profile of Apple (flet.md of canone,
# «Entrega»).
_UNFILLED = (_REVERSE_DOMAIN, "EMPRESA", "EQUIPO", "PERFIL")
# What a template folder holds that is not the template.
_NOT_TEMPLATE = {".ruff_cache", "__pycache__", ".pytest_cache", ".venv", ".dart_tool"}
# The files of the template whose text may hold those words.
_TEXT = {
    ".arb",
    ".dart",
    ".iss",
    ".kts",
    ".plist",
    ".po",
    ".py",
    ".sh",
    ".spec",
    ".toml",
    ".xml",
    ".yaml",
}


def _copy_template(
    source: Path, destination: Path, words: dict[str, str], moved: dict[str, str] | None = None
) -> list[Path]:
    """Copy a folder of the template, each word replaced by its value.

    The words change in the text of the files and in their paths.
    `moved` puts a file of the template in another place of the piece.
    Return the files written.
    """
    written = []
    for path in _template_files(source):
        relative = path.relative_to(source)
        name = (moved or {}).get(relative.as_posix(), relative.as_posix())
        for word, value in words.items():
            name = name.replace(word, value)
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        if path.suffix in _TEXT:
            text = path.read_text(encoding="utf-8")
            for word, value in words.items():
                text = text.replace(word, value)
            target.write_text(text, encoding="utf-8", newline="\n")
        else:
            shutil.copyfile(path, target)
        written.append(target)
    return written


def _template_files(source: Path) -> list[Path]:
    """Return the files of a template folder, the ones canone keeps.

    In git, what canone tracks: an editor that opens canone leaves a
    `pubspec.lock`, an `android/local.properties` or a `build/` there,
    and they are no template. A copy outside git loses only the caches
    of `_NOT_TEMPLATE`.
    """
    try:
        listed = process.capture(["git", "ls-files", "-z", "--", "."], cwd=source, timeout=30)
    except TaskError:
        return [
            path
            for path in sorted(source.rglob("*"))
            if path.is_file() and not _NOT_TEMPLATE & set(path.relative_to(source).parts)
        ]
    return [source / name for name in sorted(listed.split("\0")) if name]


def _unfilled(written: list[Path]) -> list[str]:
    """Return the words of `_UNFILLED` that the files still hold."""
    texts = [path.read_text(encoding="utf-8") for path in written if path.suffix in _TEXT]
    return [word for word in _UNFILLED if any(word in text for text in texts)]


def _reverse_domain(ctx: TaskContext) -> str:
    """Return the repo's `DOMAIN` reversed, for a bundle id, or nothing.

    `app.example.com` gives `com.example.app`. A bundle id takes no
    hyphen: it becomes `_`.
    """
    domain = ctx.config.get("DOMAIN").strip().lower()
    if not domain:
        return ""
    return ".".join(reversed(domain.replace("-", "_").split(".")))


def _placeholder_icon(path: Path) -> None:
    """Write a 1024 × 1024 icon of one color, to be replaced.

    The template asks for `icon.png`, which is the product's: it cannot
    bring it.
    """
    image = QImage(1024, 1024, QImage.Format.Format_ARGB32)
    # Consola's own container color, opaque: a gray that reads as «to
    # be replaced» and is no product's.
    fill = palettes.NEUTRAL.colors["primary_container"].removeprefix("#")
    image.fill(0xFF000000 | int(fill, 16))
    path.parent.mkdir(parents=True, exist_ok=True)
    if not image.save(str(path)):
        raise TaskError(
            QCoreApplication.translate("builders", "No se pudo escribir {0}.").format(path)
        )


def _warn_icon(ctx: TaskContext, icon: Path) -> None:
    ctx.warn(
        QCoreApplication.translate(
            "builders", "{0} es un icono provisional: reemplázalo por el del producto."
        ).format(icon)
    )


def _wire_models(ctx: TaskContext, piece: Path, command: list[str]) -> None:
    """Generate the models of the server's API, as CI does.

    Only in a repo with `server/openapi.json`: CI generates them from it
    before checking anything, and the code they import counts as used.
    """
    if (ctx.root / "server" / "openapi.json").is_file():
        ctx.run(command, cwd=piece)


def _create_qt(ctx: TaskContext, destination: Path) -> Path:
    """Create `desktop/`, the Qt app, from `plantilla/qt/` of canone.

    It leaves it as CI builds it: locked, with its colors, its texts,
    its compiled translations and its resources, so it runs and its
    tests pass. The icon is a placeholder, and it is said.
    """
    plantilla = canone.template(ctx.config)
    product = ctx.root.name.lower()
    # theme.py goes in `src/app/` (qt.md of canone, «Proyecto»).
    _copy_template(
        plantilla / "qt", destination, {_PRODUCT: product}, {"theme.py": "src/app/theme.py"}
    )
    shutil.copyfile(plantilla / "python" / ".gitignore", destination / ".gitignore")
    app = destination / "src" / "app"
    _placeholder_icon(app / "icon.png")
    _generate_colors(ctx, plantilla)

    uv = toolchain.uv_cmd()
    ctx.run([*uv, "lock"], cwd=destination)
    ctx.run([*uv, "sync", "--locked"], cwd=destination)
    _wire_models(ctx, destination, [*uv, "run", "datamodel-codegen"])
    sources = sorted(
        path.relative_to(destination).as_posix()
        for path in app.rglob("*.py")
        if path.name != "rc_resources.py"
    )
    translations = app / "translations"
    for ts in sorted(translations.glob("*.ts")):
        relative = ts.relative_to(destination).as_posix()
        ctx.run([*uv, "run", "pyside6-lupdate", *sources, "-ts", relative], cwd=destination)
        compiled = relative.removesuffix(".ts") + ".qm"
        ctx.run([*uv, "run", "pyside6-lrelease", relative, "-qm", compiled], cwd=destination)
        # Nuitka ships Qt's own translations only with QtWebEngine:
        # they go into resources.qrc with the app's (qt.md of canone).
        ctx.run([*uv, "run", "python", "-c", _QTBASE, ts.stem, str(translations)], cwd=destination)
    ctx.run(
        [*uv, "run", "pyside6-rcc", "src/app/resources.qrc", "-o", "src/app/rc_resources.py"],
        cwd=destination,
    )
    ctx.run([*uv, "run", "ruff", "format"], cwd=destination)
    ctx.ok(QCoreApplication.translate("builders", "App de Qt creada en {0}").format(destination))
    _warn_icon(ctx, app / "icon.png")
    ctx.note(QCoreApplication.translate("builders", "Nueva app de Qt en desktop/"))
    return destination


def _create_flet(ctx: TaskContext, destination: Path) -> Path:
    """Create a Flet app from `plantilla/flet/` of canone.

    Like the Qt one: locked, with its colors and its compiled catalogs,
    so it runs and its tests pass. What the template leaves for the
    product to fill, and the placeholder icon, are said.
    """
    plantilla = canone.template(ctx.config)
    folder = destination.name
    words = {_PRODUCT: ctx.root.name.lower(), _PIECE: folder}
    domain = _reverse_domain(ctx)
    if domain:
        # The bundle id takes no hyphen, and the folder may have one.
        words = {f"{_REVERSE_DOMAIN}.{_PIECE}": f"{domain}.{folder.replace('-', '_')}", **words}
    # theme.py goes in `src/` (flet.md of canone, «Proyecto»).
    written = _copy_template(plantilla / "flet", destination, words, {"theme.py": "src/theme.py"})
    shutil.copyfile(plantilla / "python" / ".gitignore", destination / ".gitignore")
    icon = destination / "src" / "assets" / "icon.png"
    _placeholder_icon(icon)
    _generate_colors(ctx, plantilla)

    uv = toolchain.uv_cmd()
    ctx.run([*uv, "lock"], cwd=destination)
    ctx.run([*uv, "sync", "--locked"], cwd=destination)
    _wire_models(ctx, destination, [*uv, "run", "datamodel-codegen"])
    # gettext reads only the .mo, which git does not keep (flet.md).
    ctx.run([*uv, "run", "pybabel", "compile", "-d", "src/locales", "-D", folder], cwd=destination)
    ctx.run([*uv, "run", "ruff", "format"], cwd=destination)
    ctx.ok(QCoreApplication.translate("builders", "App de Flet creada en {0}").format(destination))
    _warn_icon(ctx, icon)
    unfilled = _unfilled(written)
    if unfilled:
        ctx.warn(
            QCoreApplication.translate(
                "builders", "Faltan los datos del producto que la plantilla deja en {0}: {1}."
            ).format(destination.name, ", ".join(unfilled))
        )
    ctx.note(QCoreApplication.translate("builders", "Nueva app de Flet en {0}/").format(folder))
    return destination


# What `flutter create` leaves that the skeleton does not keep: its
# counter app's test and its README.
_FLUTTER_EXTRA = ("test/widget_test.dart", "README.md")
# flutter.md of canone, «Proyecto»: Gradle comes from Android's
# canonical wrapper.
_WRAPPER = "gradle/wrapper/gradle-wrapper.properties"


# The bundle id of the app in the project of Xcode, not of its tests.
_BUNDLE_ID = re.compile(r"PRODUCT_BUNDLE_IDENTIFIER = ([\w.-]+);")


def _ios_bundle_id(app: Path) -> str:
    """Return the bundle id that `flutter create` gave the iOS app."""
    project = (app / "ios" / "Runner.xcodeproj" / "project.pbxproj").read_text(encoding="utf-8")
    ids = [found for found in _BUNDLE_ID.findall(project) if not found.endswith("Tests")]
    if not ids:
        raise TaskError(
            QCoreApplication.translate("builders", "{0} no tiene el bundle id de iOS.").format(
                app / "ios" / "Runner.xcodeproj"
            )
        )
    return ids[0]


def _create_flutter(ctx: TaskContext, destination: Path) -> Path:
    """Create a Flutter app: `flutter create` and `plantilla/flutter/`.

    `flutter create` lays out Android and iOS, and the template goes on
    top. Then it is left as CI checks it: with its packages, its colors
    and what CI generates, so it analyzes and its tests pass.
    """
    plantilla = canone.template(ctx.config)
    folder = destination.name
    package = folder.replace("-", "_")
    domain = _reverse_domain(ctx)
    flutter = toolchain.flutter_cmd()
    dart = toolchain.dart_cmd()
    create = [*flutter, "create", "--project-name", package, "--platforms", "android,ios"]
    if domain:
        create += ["--org", domain]
    ctx.run([*create, folder], cwd=ctx.root)
    for extra in _FLUTTER_EXTRA:
        (destination / extra).unlink(missing_ok=True)
    words = {
        # The bundle id of iOS, which `flutter create` writes in camel
        # case: `ios/ExportOptions.plist` names it.
        f"{_REVERSE_DOMAIN}.{_PIECE}": _ios_bundle_id(destination),
        _PRODUCT: ctx.root.name.lower(),
        _PIECE: package,
    }
    written = _copy_template(plantilla / "flutter", destination, words)
    shutil.copyfile(plantilla / "android" / _WRAPPER, destination / "android" / _WRAPPER)
    _generate_colors(ctx, plantilla)

    ctx.run([*flutter, "pub", "get"], cwd=destination)
    _wire_models(ctx, destination, [*dart, "run", "swagger_parser"])
    # build_runner 2.17 dropped --delete-conflicting-outputs: it only
    # warns that it ignores it.
    ctx.run([*dart, "run", "build_runner", "build"], cwd=destination)
    ctx.run([*flutter, "gen-l10n"], cwd=destination)
    ctx.run([*dart, "format", "lib", "test"], cwd=destination)
    ctx.ok(
        QCoreApplication.translate("builders", "App de Flutter creada en {0}").format(destination)
    )
    if not domain:
        ctx.warn(
            QCoreApplication.translate(
                "builders",
                "El repo no tiene DOMAIN: el id de la app es com.example.{0}, y hay que "
                "cambiarlo en Android y en iOS antes de publicar.",
            ).format(package)
        )
    unfilled = _unfilled(written)
    if unfilled:
        ctx.warn(
            QCoreApplication.translate(
                "builders", "Faltan los datos del producto que la plantilla deja en {0}: {1}."
            ).format(destination.name, ", ".join(unfilled))
        )
    ctx.note(QCoreApplication.translate("builders", "Nueva app de Flutter en {0}/").format(folder))
    return destination


# Copies `qtbase_<locale>.qm` of the venv's PySide6 to the folder given.
_QTBASE = (
    "import shutil, sys; from PySide6.QtCore import QLibraryInfo as L; "
    "name = sys.argv[1].replace('-', '_'); "
    "shutil.copy(f'{L.path(L.LibraryPath.TranslationsPath)}/qtbase_{name}.qm', sys.argv[2])"
)


# --- binary steps ---

# Entrypoints tried when the field stays empty, in order. `src/main.py`
# goes first because the App Python launcher already prefers it
# (`services/targets.py::python_entrypoint`): the executable to download
# is the same app launched in development, and asking for the path would
# be asking to confirm what the folder already answers.
_ENTRYPOINTS = ("src/main.py", "main.py", "app/main.py")

# An entrypoint called this does not name the program but the startup
# file: `src/main.py` would give an executable called «main». Then the
# name comes from the app's folder, the project's name.
_GENERIC_NAMES = ("main", "__main__", "app", "cli", "run")


def resolve_entrypoint(ctx: TaskContext, entrypoint: str = "") -> Path:
    """Return the Python file PyInstaller will package.

    Written by hand it always wins: any path of the repo is accepted
    (`server/main.py`, `tools/cli.py`). Empty, it deduces: the repo's
    only `python-app` and its `src/main.py`, and if the repo has none, a
    `main.py` at the root.

    There is no `app` axis with discovered apps, unlike the other two
    builders: an empty discovered axis blocks the button in amber, and a
    repo that packages from its root has no `python-app` to discover, so
    it could not compile its own executable.
    """
    if entrypoint:
        source = ctx.path(entrypoint)
        if not source.is_file():
            raise TaskError(
                QCoreApplication.translate(
                    "builders", "No existe el punto de entrada: {0}"
                ).format(source)
            )
        return source

    apps = targets.by_kind(ctx.root, targets.PYTHON_APP)
    if len(apps) > 1:
        choose = ", ".join(a.name for a in apps)
        raise TaskError(
            QCoreApplication.translate(
                "builders",
                "Hay mas de una app Python en {0}: {1}. Escribe el punto de entrada de "
                "la que quieras empaquetar.",
            ).format(ctx.root.name, choose)
        )

    base = apps[0].path if apps else ctx.root
    for candidate in _ENTRYPOINTS:
        source = base / candidate
        if source.is_file():
            return source
    raise TaskError(
        QCoreApplication.translate(
            "builders", "No se encontro un punto de entrada en {0} ({1}). Escribe cual es."
        ).format(base.name, ", ".join(_ENTRYPOINTS))
    )


def _binary_app(root: Path, source: Path) -> Path:
    """Return the folder of the app the entrypoint belongs to.

    It is where the versioned manifest lives and where PyInstaller
    leaves `dist/` and `build/`. It looks upward from the entrypoint
    until finding a manifest: `entrypoint.parent`, which for
    `src/main.py` is `src/`, would create a `pyproject.toml` parallel to
    the app's, with its own version nobody else read.
    """
    folder = source.parent
    while folder != folder.parent:
        if any((folder / name).is_file() for name in versioning.MANIFEST_NAMES):
            return folder
        if folder == root:
            break
        folder = folder.parent
    return root


def _ensure_manifest(ctx: TaskContext, app_dir: Path) -> Path:
    """Return the app's version manifest, created at 0.0.0 if absent.

    A loose script that starts being distributed need not bring a
    `pyproject.toml` written beforehand, and without a manifest there is
    no version to bump or publish next to the binary.
    """
    try:
        return versioning.find_manifest(app_dir)
    except TaskError:
        pass
    name = re.sub(r"[^0-9A-Za-z._-]+", "-", app_dir.name).strip("-").lower() or "python-app"
    manifest = app_dir / "pyproject.toml"
    files.write_text(manifest, f'[project]\nname = "{name}"\nversion = "0.0.0"\n')
    ctx.warn(
        QCoreApplication.translate(
            "builders", "{0} no tenia manifiesto: se creo {1} en 0.0.0."
        ).format(app_dir.name, manifest.name)
    )
    return manifest


def _binary_label(app_dir: Path, source: Path, name: str) -> str:
    """Return the executable's name, tagged with its platform.

    PyInstaller does not cross-compile: the binary serves the system
    Consola runs on, and without the tag Windows's and Linux's overwrite
    each other at the same VPS path. The name carries no version on
    purpose: the download URL stays stable, and whoever wants the
    version reads the manifest published next to it.
    """
    base = name.strip()
    if not base:
        base = app_dir.name if source.stem in _GENERIC_NAMES else source.stem
    return f"{base}-{HOST.system.lower()}-{platform.machine().lower()}"


def _binary_output(app_dir: Path, label: str, onefile: bool) -> Path:
    """Return where PyInstaller's output lands.

    A file with `--onefile`, a folder without it. It serves to read what
    was just compiled and to find what was already there.
    """
    suffix = HOST.executable_suffix if onefile else ""
    return app_dir / "dist" / f"{label}{suffix}"


def compile_binary(
    ctx: TaskContext,
    entrypoint: str = "",
    name: str = "",
    *,
    onefile: bool = True,
    windowed: bool = False,
) -> Path:
    """Package an executable with PyInstaller.

    It runs with the app's folder as working directory, not the repo's
    root: so `dist/` and `build/` stay next to the manifest just
    versioned.

    `--specpath build` sends the generated `.spec` inside `build/`. It
    is a derived file, and at the app's root it showed as an uncommitted
    change after each compile; in `build/` «Limpiar artefactos» already
    covers it.

    No `--clean`: it deletes PyInstaller's cache and reanalyzes all
    dependencies each run. It is the same economy by which
    `install_node_modules` does not delete `node_modules`: the cache
    exists for repeated builds, and the artifact cleaning button is
    there for a truly clean one.
    """
    source = resolve_entrypoint(ctx, entrypoint)
    app_dir = _binary_app(ctx.root, source)
    label = _binary_label(app_dir, source, name)
    pyinstaller = toolchain.pyinstaller_cmd(app_dir)

    argv = [
        *pyinstaller,
        "--noconfirm",
        "--name",
        label,
        "--specpath",
        "build",
        *(["--onefile"] if onefile else []),
    ]
    if windowed:
        # No console: on Windows a window app also opens a black cmd
        # behind it if packaged without this.
        argv.append("--windowed")
    (app_dir / "build").mkdir(parents=True, exist_ok=True)
    if ctx.config.get("BRAND_ICON"):
        # The executable's icon is the repo's logo, like its other apps'
        # (ADR-0056). It goes to `build/`, which is derived: «Limpiar
        # artefactos» covers it and it shows as no change of the repo.
        logo = icons.brand_file(ctx.root, ctx.config.get("BRAND_ICON"), "BRAND_ICON")
        ico = app_dir / "build" / "icon.ico"
        ico.write_bytes(raster.svg_to_ico(logo))
        argv += ["--icon", str(ico)]
    ctx.run([*argv, str(source)], cwd=app_dir)

    artifact = _binary_output(app_dir, label, onefile)
    if not artifact.exists():
        raise TaskError(
            QCoreApplication.translate(
                "builders", "PyInstaller no dejo el binario esperado en {0}."
            ).format(artifact)
        )
    ctx.ok(
        QCoreApplication.translate("builders", "Binario: {0} ({1})").format(
            artifact, files.human_size(files.size_of(artifact), QLocale())
        )
    )
    return artifact


def checksum_artifact(ctx: TaskContext, artifact: Path) -> Path:
    """Write the artifact's SHA-256 next to it, in `sha256sum` format.

    A downloaded executable cannot be looked into: the hash is all that
    lets one check that what was downloaded is what was published. It
    saves as `<binary>.sha256` so `sha256sum -c` verifies it unedited.
    """
    if artifact.is_dir():
        # With `--onefile` off there is no file to sign but a whole
        # tree; a hash per file is not what anyone will verify by hand.
        raise TaskError(
            QCoreApplication.translate(
                "builders", "El checksum solo aplica al empaquetado en un archivo."
            )
        )
    fingerprint = files.digest(artifact)
    destination = artifact.with_name(f"{artifact.name}.sha256")
    files.write_text(destination, f"{fingerprint}  {artifact.name}\n")
    ctx.ok(QCoreApplication.translate("builders", "SHA-256: {0}").format(fingerprint))
    return destination


def _maybe_checksum(ctx: TaskContext, artifact: Path) -> Path | None:
    """Run the checked step's checksum.

    Skipped with a notice if not applicable.

    Folder packaging has no file to sign, and there the step is no error
    but a combination that means nothing. Failing after packaging, the
    only expensive part of the flow, would throw away the build for a
    checkbox.
    """
    if artifact.is_dir():
        ctx.warn(
            QCoreApplication.translate(
                "builders",
                "Checksum omitido: el empaquetado en carpeta no es un archivo que firmar.",
            )
        )
        return None
    return checksum_artifact(ctx, artifact)


def _publish_binary(
    ctx: TaskContext, app: str, artifact: Path, manifest: Path, checksum: Path | None
) -> None:
    """Upload the binary, its manifest and its checksum if generated.

    They go together or not at all. The executable does not say which
    version it is, and on the VPS the manifest is all that identifies
    it.

    The binary uploads with execute permission: `scp` does not keep it,
    and the other side would get an executable that cannot execute.
    """
    # `chmod -R` for folder packaging: there the executable is a file
    # inside, and the folder's bit is no use to it.
    upload_artifact(ctx, artifact, chmod="-R 755" if artifact.is_dir() else "755")
    upload_artifact(ctx, manifest)
    if checksum is not None:
        upload_artifact(ctx, checksum)
    _publish_release(ctx, app, HOST.system.lower(), artifact, manifest)


# --- composites ---


def build_flutter(
    ctx: TaskContext,
    directory: str = "",
    platforms: Sequence[str] = ("apk",),
) -> list[Path]:
    """Compile the app for each checked platform.

    Without the bump or the VPS upload: the version comes from the tag
    and the APK is not published on the VPS (ADR-0059). One button for
    Flutter and Flet: `directory` names *which* app of the repo, not
    what it is written in, and the framework comes from the folder.

    There is no `pub get` step: `flutter build` resolves dependencies by
    itself.
    """
    app = _mobile(ctx, directory)
    names = ", ".join(toolchain.BUILD_PLATFORMS[p].label for p in platforms)
    outputs: list[Path] = []
    for target_platform in platforms:
        ctx.raise_if_cancelled()
        outputs.append(compile_flutter(ctx, app.name, target_platform))
    ctx.note(QCoreApplication.translate("builders", "Build {0} ({1})").format(app.name, names))
    return outputs


def build_vite(ctx: TaskContext, directories: Sequence[str] = ()) -> list[Path]:
    """Run pnpm install and build for each chosen SPA.

    Its axis is `many`: a repo has one mobile app but tends to have
    three SPAs (`panel`, `backoffice`, `landing`), and compiling them is
    a task that ends, so the checked ones loop here, N builds in a row
    in one log, and not one tab each like the dev server launcher
    (ADR-0010).

    An empty list means «the only SPA there is», like `build_flutter`'s
    empty `directory`: in a repo with one, the axis does not even draw.
    """
    chosen = [_target(ctx, targets.SPA_VITE, name) for name in (directories or [""])]
    outputs: list[Path] = []
    for index, spa in enumerate(chosen, start=1):
        ctx.raise_if_cancelled()
        if len(chosen) > 1:
            ctx.step(
                QCoreApplication.translate("builders", "{0} ({1} de {2})").format(
                    spa.name, index, len(chosen)
                )
            )
        install_node_modules(ctx, spa.name)
        outputs.append(compile_spa(ctx, spa.name))
        ctx.note(QCoreApplication.translate("builders", "Build Vite {0}").format(spa.name))
    return outputs


def build_binary(
    ctx: TaskContext,
    entrypoint: str = "",
    name: str = "",
    bump_mode: str = "patch",
    packaging: str = "single_file",
    runs_in: str = "console",
    *,
    bump: bool = True,
    build: bool = True,
    checksum: bool = True,
    upload: bool = False,
) -> Path | None:
    """Composite: manifest bump, PyInstaller, checksum, upload.

    The same skeleton as `build_flutter` and `build_vite`, with the same
    re-upload mode: without `build` nothing compiles and the executable
    already in `dist/` uploads, to resume a cut `scp` without paying for
    another whole packaging.

    If the build fails, the version returns to what it was: the repo
    does not stay marked with a number never published.
    """
    # Two alternatives each, not booleans: a file or a folder, a
    # console or a window.
    onefile = packaging == "single_file"
    windowed = runs_in == "window"
    source = resolve_entrypoint(ctx, entrypoint)
    app_dir = _binary_app(ctx.root, source)
    manifest = _ensure_manifest(ctx, app_dir)
    rel = "" if app_dir == ctx.root else app_dir.relative_to(ctx.root).as_posix()

    if not build:
        if not upload:
            raise TaskError(
                QCoreApplication.translate(
                    "builders", "Sin compilar y sin subir no queda nada por hacer."
                )
            )
        if bump:
            ctx.warn(
                QCoreApplication.translate(
                    "builders",
                    "Bump ignorado: el binario que hay en disco se empaqueto con la version "
                    "que ya tiene el manifiesto, y subirla cambiada lo anunciaria como otra "
                    "cosa.",
                )
            )
        artifact = _binary_output(app_dir, _binary_label(app_dir, source, name), onefile)
        if not artifact.exists():
            raise TaskError(
                QCoreApplication.translate(
                    "builders", "No hay ningun binario compilado en {0}."
                ).format(artifact)
            )
        signature = _maybe_checksum(ctx, artifact) if checksum else None
        ctx.step("upload")
        _publish_binary(ctx, app_dir.name, artifact, manifest, signature)
        ctx.note(
            QCoreApplication.translate("builders", "Re-subida binario {0} {1}").format(
                artifact.name, versioning.read_version(manifest)
            )
        )
        return artifact

    with files.reversible(manifest):
        if bump:
            ctx.step("bump")
            bump_version(ctx, rel, bump_mode)
        ctx.step("build")
        artifact = compile_binary(ctx, str(source), name, onefile=onefile, windowed=windowed)

    signature = None
    if checksum:
        ctx.step("checksum")
        signature = _maybe_checksum(ctx, artifact)

    if upload:
        ctx.step("upload")
        _publish_binary(ctx, app_dir.name, artifact, manifest, signature)

    ctx.note(
        QCoreApplication.translate("builders", "Build binario {0} {1}").format(
            artifact.name, versioning.read_version(manifest)
        )
    )
    return artifact


def bind_all() -> None:
    """Register the group's functions in the catalog."""
    registry.bind("build_flutter", build_flutter)
    registry.bind("build_vite", build_vite)
    registry.bind("create_skeleton", create_skeleton)
    registry.bind("build_binary", build_binary)
    registry.bind("bump_version", bump_version)
    registry.bind("upload_to_vps", upload_artifact)
