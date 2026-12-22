"""The keys of this machine (`Setting.scope='machine'`).

The only place they edit: the repo's form leaves them out. This section
shows those the open tab may read, all of them with no tab, and saves
them where they live, QSettings
(`services/params_store.py::machine_env`). It starts hidden: it shows
from the Ver menu (`services/section_visibility.py`).
"""

from __future__ import annotations

from PySide6.QtCore import QCoreApplication, Qt, Signal, Slot
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app import theme
from app.services import own_runners, params_store, wsl_config
from app.services.envfile import Config
from app.services.host import HOST
from app.services.palettes import Palette
from app.services.settings import machine_settings, settings_by_group
from app.theme import Fonts, Spacing
from app.widgets.env_row import EnvRow


class MachinePanel(QWidget):
    """The form of the machine keys, with Reload and Save."""

    saved = Signal()

    def __init__(self, pal: Palette, label_width: int, parent: QWidget | None = None) -> None:
        """Build one row per machine key and the footer."""
        super().__init__(parent)
        self.pal = pal
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._body = QWidget()
        body = QVBoxLayout(self._body)
        body.setContentsMargins(16, 12, 16, 12)
        body.setSpacing(6)
        # Rows at the top with the same gap as «Configuración del repo»:
        # without it, a tall section spread them apart.
        body.setAlignment(Qt.AlignmentFlag.AlignTop)
        # The watermark is the key's default, as in «Configuración del
        # repo»: the value that is used if it stays empty
        # (`refresh_defaults`).
        self.rows = {
            s.key: EnvRow(s, "", pal, default_display=s.default, label_width=label_width)
            for s in machine_settings()
        }
        self.rows["WSL_RUNNER_DISTRO"].changed.connect(self.refresh_defaults)
        # What QSettings holds: whether the form differs from it.
        self._saved: dict[str, str] = {}
        for row in self.rows.values():
            row.changed.connect(self._sync_buttons)
        # One block per group under its title, as in «Configuración del
        # repo»: General, Runner de Linux, Runner de Windows.
        body.setSpacing(Spacing.XL)
        # Each row's block, to hide a title left with no rows.
        self._row_group: dict[str, QWidget] = {}
        for group, every in settings_by_group().items():
            keys = [s.key for s in every if s.key in self.rows]
            if not keys:
                continue
            block_widget = QWidget()
            block = QVBoxLayout(block_widget)
            block.setContentsMargins(0, 0, 0, 0)
            block.setSpacing(6)
            header = QLabel(QCoreApplication.translate("settings", group).upper())
            header.setFont(theme.caption())
            theme.HINT.on(pal).dress(header)
            block.addWidget(header)
            for key in keys:
                block.addWidget(self.rows[key])
                self._row_group[key] = block_widget
            body.addWidget(block_widget)
        root.addWidget(self._body)

        self.footer = QFrame()
        # Its natural height always (`setFixedHeight` below, once the
        # buttons are in): the section's height goes to the scroll
        # above. A Fixed size policy alone was not enough, the layout
        # still squeezed the buttons.
        bar = QHBoxLayout(self.footer)
        bar.setContentsMargins(16, 8, 16, 16)
        bar.setSpacing(8)
        bar.addStretch(1)
        self.reload_btn = QPushButton(QCoreApplication.translate("MachinePanel", "Recargar"))
        self.reload_btn.setToolTip(
            QCoreApplication.translate("MachinePanel", "Descarta los cambios sin guardar")
        )
        self.reload_btn.clicked.connect(self.reload)
        self.save_btn = QPushButton(QCoreApplication.translate("MachinePanel", "Guardar"))
        self.save_btn.setToolTip(
            QCoreApplication.translate(
                "MachinePanel", "Guarda las claves de este equipo, para todos los repos"
            )
        )
        self.save_btn.clicked.connect(self.save)
        for button in (self.reload_btn, self.save_btn):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            bar.addWidget(button)
        root.addWidget(self.footer)
        self.footer.setFixedHeight(self.footer.sizeHint().height())

        self._restyle()
        self.reload()

    @Slot()
    def reload(self) -> None:
        """Read the saved values into the form."""
        values = params_store.machine_env()
        for key, row in self.rows.items():
            row.blockSignals(True)
            row.set_value(values.get(key, ""))
            row.blockSignals(False)
        self._mark_saved()
        self.refresh_defaults()

    def _mark_saved(self) -> None:
        """Remember what each row holds as what QSettings has."""
        self._saved = {key: row.value() for key, row in self.rows.items()}
        self._sync_buttons()

    @Slot()
    def _sync_buttons(self) -> None:
        """Enable Reload and Save only while the form differs from it.

        Both together, as in «Configuración del repo»
        (`EnvPanel._sync_buttons`).
        """
        dirty = any(row.value() != self._saved.get(key, "") for key, row in self.rows.items())
        self.reload_btn.setEnabled(dirty)
        self.save_btn.setEnabled(dirty)

    @Slot()
    def refresh_defaults(self) -> None:
        """Show as watermark the values that depend on this machine.

        The folder the distro really uses: it depends on «Distro
        local», and on Windows on where WSL has that distro. Of one
        that does not exist yet nothing is known, and it stays empty.
        On Windows, the memory WSL takes with no cap, as a size
        (`wsl_config.default`).
        """
        distro = Config({key: row.value() for key, row in self.rows.items()}).get(
            "WSL_RUNNER_DISTRO"
        )
        self.rows["WSL_RUNNER_DIR"].set_default_display(own_runners.folder(distro))
        if HOST.system == "Windows":
            self.rows["WSL_MEMORY"].set_default_display(wsl_config.default())

    @Slot()
    def save(self) -> None:
        """Write the form's values to QSettings."""
        params_store.save_machine_env({key: row.value() for key, row in self.rows.items()})
        self._mark_saved()
        self.saved.emit()

    def filter_for(self, keys: set[str] | None) -> None:
        """Show only the keys the active action claims.

        The same rule as «Configuración del repo»
        (`EnvPanel.filter_for`): what it may read with what is checked
        now, so «Linux por SSH» shows only its keys. `None` = no filter,
        when no tab is open: this is the only place they edit.
        """
        shown: set[QWidget] = set()
        for key, row in self.rows.items():
            visible = keys is None or key in keys
            row.setVisible(visible)
            if visible:
                shown.add(self._row_group[key])
        for block in set(self._row_group.values()):
            block.setVisible(block in shown)

    def set_palette(self, pal: Palette) -> None:
        """Repaint with the palette of the repo."""
        self.pal = pal
        for row in self.rows.values():
            row.set_palette(pal)
        self._restyle()

    def _restyle(self) -> None:
        """Paint it like «Configuración del repo».

        The body is `panel` and the footer `surface`.
        """
        # The scroll's viewport fills with Base, the body's color.
        theme.SECTION_BODY.on(self.pal).dress(self)
        theme.SECTION_BODY.on(self.pal).dress(self.footer)
        for button in (self.reload_btn, self.save_btn):
            theme.ACCENT_BUTTON.on(self.pal).dress(button, fill=False)
            button.setFont(theme.font(Fonts.SIZE_XS))
