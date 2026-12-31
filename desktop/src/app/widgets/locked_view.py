"""What a repo shows when its configuration does not open."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QCoreApplication, Qt, Signal, Slot
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from app import theme
from app.dialogs.key_dialog import KeyDialog
from app.services import envfile, palettes
from app.services.palettes import Palette
from app.services.projects import Project
from app.services.vault import NoKeyError, OtherKeyError, VaultError
from app.theme import Fonts, Spacing

_WIDTH = 560


class LockedView(QWidget):
    """Why it does not open, and what can be done about it.

    It takes the place of the repo's workspace: with no configuration
    there is no form to save over the file, and no task that runs as if
    it were empty.
    """

    # It opens now, or another reason has to be shown.
    changed = Signal()

    def __init__(self, project: Project, error: VaultError, parent: QWidget | None = None) -> None:
        """Build it with what can be done with that error."""
        super().__init__(parent)
        self.project = project
        self.pal = palettes.get(project.theme)
        self._file = Path(envfile.config_path(project.path))
        self.missing = isinstance(error, NoKeyError)
        self.dialog: KeyDialog | None = None

        # A column in the middle: with an alignment, a layout does not
        # give a text of several lines the height it needs.
        across = QHBoxLayout(self)
        across.addStretch()
        column = QWidget()
        column.setFixedWidth(_WIDTH)
        across.addWidget(column)
        across.addStretch()
        lay = QVBoxLayout(column)
        lay.setSpacing(Spacing.LG)
        lay.addStretch()
        title = QLabel(
            QCoreApplication.translate("LockedView", "No se abre la configuración de {0}").format(
                project.name
            )
        )
        title.setFont(theme.font(Fonts.SIZE_LG, QFont.Weight.DemiBold))
        self.reason = QLabel(str(error))
        self.reason.setTextFormat(Qt.TextFormat.PlainText)
        self.hint = QLabel(self._hint(error))
        self.hint.setTextFormat(Qt.TextFormat.PlainText)
        for label in (title, self.reason, self.hint):
            label.setWordWrap(True)
            lay.addWidget(label)
        self.hint.setVisible(bool(self.hint.text()))

        self.bring_btn = self._button(
            QCoreApplication.translate("LockedView", "Traer la clave de su copia…"), "primary"
        )
        self.bring_btn.clicked.connect(self.bring)
        self.bring_btn.setVisible(isinstance(error, (NoKeyError, OtherKeyError)))
        self.create_btn = self._button(
            QCoreApplication.translate("LockedView", "Crear una clave nueva…")
        )
        self.create_btn.clicked.connect(self.create_key)
        self.create_btn.setVisible(self.missing)
        self.retry_btn = self._button(QCoreApplication.translate("LockedView", "Reintentar"))
        self.retry_btn.clicked.connect(self.changed)
        row = QHBoxLayout()
        row.setSpacing(Spacing.SM)
        for button in (self.bring_btn, self.create_btn, self.retry_btn):
            row.addWidget(button)
        row.addStretch()
        lay.addLayout(row)
        lay.addStretch()
        self.set_palette(self.pal)

    def _hint(self, error: VaultError) -> str:
        """Return what to know before choosing, or empty."""
        if isinstance(error, OtherKeyError):
            return QCoreApplication.translate(
                "LockedView",
                "Traer la clave que lo abre reemplaza la de este equipo, que deja de abrir los "
                "demás repos: vuelve con su propia copia.",
            )
        if not self.missing:
            return ""
        if self._file.exists():
            return QCoreApplication.translate(
                "LockedView",
                "Este repo ya tiene {0}: una clave nueva no lo abre. Lo abre la que lo cifró, "
                "que vuelve de su copia.",
            ).format(self._file.name)
        return QCoreApplication.translate(
            "LockedView",
            "Si es la primera vez que usas Consola, crea la clave. Si ya la tienes de otro "
            "equipo, tráela de su copia.",
        )

    def _button(self, text: str, variant: str = "") -> QPushButton:
        button = QPushButton(text)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFont(theme.font(Fonts.SIZE_XS))
        if variant:
            button.setProperty(theme.VARIANT, variant)
        return button

    def set_palette(self, pal: Palette) -> None:
        """Repaint with the palette of the repo."""
        self.pal = pal
        theme.WINDOW.on(pal).dress(self)
        theme.ERROR_TEXT.on(pal).dress(self.reason)
        theme.HINT.on(pal).dress(self.hint)
        for button in (self.bring_btn, self.create_btn, self.retry_btn):
            theme.BUTTON.on(pal).dress(button, fill=False)

    # --- the key ---
    @Slot()
    def bring(self) -> None:
        """Ask for the copy of the key and its password."""
        self._ask(new=False)

    @Slot()
    def create_key(self) -> None:
        """Ask for the master password of a new key."""
        self._ask(new=True)

    def _ask(self, *, new: bool) -> None:
        # Only a key that does not open this file is replaced.
        opens = None if self.missing else self._file
        self.dialog = KeyDialog(self.pal, new=new, opens=opens, parent=self)
        self.dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.dialog.accepted.connect(self.changed)
        self.dialog.open()
