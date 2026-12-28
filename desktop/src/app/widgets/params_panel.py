"""The parameters panel of one action."""

from __future__ import annotations

import json
from dataclasses import replace
from functools import partial
from typing import Any, override

from PySide6.QtCore import QCoreApplication, QEvent, Qt, QThread, Signal, Slot
from PySide6.QtGui import QEnterEvent, QFont, QIntValidator, QMouseEvent, QPalette
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QCompleter,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QStyledItemDelegate,
    QVBoxLayout,
    QWidget,
)

from app import theme
from app.services import envfile, favorites, fields, palettes, params_store
from app.services.axes_loader import ERRORS, LIVE, MARKS, NEEDS, PREVIEW, AxesLoader, BoxCheck
from app.services.catalog import (
    PREVIEW_HINTS,
    PREVIEW_TITLES,
    QUEUED_RUNS,
    RUNNING_RUNS,
    for_project,
    plan_lines,
)
from app.services.palettes import Palette
from app.services.projects import Project
from app.services.registry import AxisDef, Capability, Step, registry
from app.services.settings import Setting, names, relevant_keys_for, required_keys_for
from app.theme import Colors, Fonts, Metrics, tint
from app.widgets.dimmer import Dimmer
from app.widgets.elided_label import ElidedLabel
from app.widgets.favorite_star import FavoriteStar
from app.widgets.grow_field import GrowField
from app.widgets.line_field import LineField


def _only_with(name: str) -> str:
    """Return why a control is off: «Solo con «Crear tag».»."""
    return QCoreApplication.translate("ParamsPanel", "Solo con «{0}».").format(name)


class _SectionLabel(QLabel):
    """A section's small label."""

    def __init__(self, text: str, parent: QWidget | None = None) -> None:
        """Build the label."""
        super().__init__(text.upper(), parent)
        self.setFont(theme.caption())
        theme.ink(self, Colors.ON_SURFACE_VARIANT)


class _GroupTitle(_SectionLabel):
    """The title of a list of boxes: a click checks or unchecks them.

    With no box of its own. While it can, under the cursor its text
    goes in Highlight, as a menu item, and the cursor is a hand.
    """

    clicked = Signal()

    def __init__(self, text: str, parent: QWidget | None = None) -> None:
        """Build the title, not clickable until `set_active`."""
        super().__init__(text, parent)
        self.active = False

    def set_active(self, active: bool) -> None:
        """Let it be clicked, or not: then it is a plain title."""
        self.active = active
        self.setCursor(Qt.CursorShape.PointingHandCursor if active else Qt.CursorShape.ArrowCursor)
        if not active:
            theme.ink(self, Colors.ON_SURFACE_VARIANT)

    @override
    def enterEvent(self, event: QEnterEvent) -> None:
        if self.active:
            theme.ink(self, self.palette().color(QPalette.ColorRole.Highlight).name())
        super().enterEvent(event)

    @override
    def leaveEvent(self, event: QEvent) -> None:
        theme.ink(self, Colors.ON_SURFACE_VARIANT)
        super().leaveEvent(event)

    @override
    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        inside = self.rect().contains(event.position().toPoint())
        if self.active and inside and event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(event)


# Minimum width of a closed list, in characters. It is not the real
# width but all the combo requires, so it then stretches with the row
# instead of pushing it (`_pick_combo`).
_COMBO_MIN_CHARS = 8

# The catalog queries and the checks of the boxes still running. Not
# children of the panel: closing the tab while one asks a machine would
# destroy a running thread, and Qt aborts the process. Closing several
# tabs at once while the SDK was still listing its images closed
# Consola. Each leaves when it ends.
_RUNNING: set[QThread] = set()


def _keep(thread: QThread) -> None:
    """Hold the thread until it ends, then let it go."""
    _RUNNING.add(thread)
    thread.finished.connect(lambda: _RUNNING.discard(thread))
    thread.finished.connect(thread.deleteLater)


class ParamsPanel(QWidget):
    """The parameters of ONE run: variants, steps and options.

    It lives inside the action's tab, so its state survives changing
    tabs and coming back, and from there one can run again.
    """

    execute_requested = Signal(dict)
    # what is saved changed: check what can run at once
    params_changed = Signal()
    # stop something running (an emulator's serial)
    stop_requested = Signal(str)
    # the footer's Clear: empty the tab's log
    clear_requested = Signal()
    # the footer's star marked or unmarked the action; already saved
    favorite_changed = Signal()

    def __init__(
        self,
        capability: Capability,
        project: Project | None,
        label_width: int,
        repo_fields: tuple[Setting, ...],
        parent: QWidget | None = None,
    ) -> None:
        """Build the panel from the capability and what is saved.

        `project` is None in the Consola tab, which opens the machine
        buttons and has no repo (ADR-0107). `label_width` and
        `repo_fields` come from «Configuración del repo»
        (`EnvPanel.label_width`, `EnvPanel.fields`).
        """
        super().__init__(parent)
        # The repo's folder, or None without one: what the services
        # take to look at it and to save in it.
        self.root = None if project is None else project.path
        # Discovered axes resolve against THIS repo, not the catalog:
        # the list of apps comes from looking at the folders (ADR-0006).
        # A copy of the axes of its own: discovered and machine axes
        # fill on this capability, and the global catalog stays
        # untouched.
        base = for_project(capability, self.root)
        self.capability = replace(base, axes=[replace(a) for a in base.axes])
        self.pal = palettes.NEUTRAL if project is None else palettes.get(project.theme)
        self.label_width = label_width
        self.repo_fields = repo_fields
        # On the copy resolved for THIS repo, not the catalog's: it is
        # the one already left without the steps that do not exist here
        # (migrations in a repo without them).
        self.steps: list[Step] = registry.resolve_steps(self.capability)
        self._env: dict[str, str] = {}

        # axis -> value -> check
        self._checks: dict[str, dict[str, QCheckBox]] = {}
        # axis -> its «Todos»
        self._group_titles: dict[str, _GroupTitle] = {}
        # axis -> value -> check (exclusive)
        self._options: dict[str, dict[str, QCheckBox]] = {}
        # axis -> written value; axis -> long list with search; axis ->
        # feature -> its short list. It is the same `pick` axis as
        # above, drawn in several lists trimming each other
        # (`services/registry.py::Facet`); its value is still the whole
        # id, so it travels in the payload's same `picks` bucket.
        self._fields: dict[str, QLineEdit | QPlainTextEdit] = {}
        # axis -> value -> its field, and where they go: the fields the
        # repo declares (`expand='fields'`), one per value.
        self._field_groups: dict[str, dict[str, QLineEdit]] = {}
        self._field_group_layouts: dict[str, QVBoxLayout] = {}
        self._picks: dict[str, QComboBox] = {}
        self._facets: dict[str, dict[str, QComboBox]] = {}
        # axis -> where its checkboxes go
        self._multi_layouts: dict[str, QVBoxLayout] = {}
        # axis -> where its exclusive options go
        self._option_layouts: dict[str, QVBoxLayout] = {}
        # axis -> «there is none here» label
        self._empty_notes: dict[str, QLabel] = {}
        # axis -> «asking» label of a list of runs, shown while asked
        self._waiting: dict[str, QLabel] = {}
        # From a click on ⟳ until the lists answer.
        self._dim = Dimmer(self)
        self._loader: AxesLoader | None = None
        self._loading = any(a.is_queried for a in self.capability.axes)
        # Whether a query already answered: asking again then keeps the
        # last answer in view and Run enabled until the new one comes.
        self._answered = False
        # A query asked for while another ran, and whether it skips the
        # cache; None: none waits.
        self._pending: bool | None = None
        # axis -> its live exclusive group. A dict and not a list
        # because a queried axis refills each time the tab shows, and
        # the group it replaces has to be let go.
        self._option_groups: dict[str, QButtonGroup] = {}
        self._step_checks: dict[str, QCheckBox] = {}
        self._step_rows: dict[str, QWidget] = {}
        # The boxes something else in the panel turned off: a step of
        # another scope, a box of an unchecked step (`needs_step`). With
        # the value they had: off, they show unchecked, since a disabled
        # checked box reads as «always» (`Step.optional`); on again,
        # they get it back. It is also what is saved.
        self._held: dict[QCheckBox, bool] = {}
        # The tooltip each held box had, back when it is on again.
        self._tips: dict[QCheckBox, str] = {}
        # axis -> its row in «Opciones», hidden while it has one value
        self._option_rows: dict[str, QWidget] = {}
        # The rows of the boxes with a warning after their text.
        self._warned_rows: dict[str, list[QWidget]] = {}
        # Each section of options with its axes: «Opciones», and
        # one per axis that is not a box.
        self._options_boxes: list[tuple[QWidget, list[str]]] = []
        # The answers of the checks of `enabled_if`, by box and by the
        # other options they depend on, and those being asked.
        self._checked: dict[tuple[str, str], str] = {}
        self._checking: set[tuple[str, str]] = set()
        # Once the body is built, the options a query refills follow
        # the linked boxes too (`_link_boxes`).
        self._boxes_linked = False
        # what «Deducido» lists, to rebuild it only when it changes
        self._shown_fixed: list[tuple[str, str]] = []
        self._shown_plan: list[tuple[str, str]] = []
        self._restoring = True  # while building, no change saves
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # The body of «Deducido»: what the run will use and is not
        # chosen. Like the footer, `TabPanel` takes it to its section.
        self.deduced = self._build_deduced()
        self._body_widget = self._build_body()
        # The footer with Run and Dry run does not live inside the
        # panel: `TabPanel` takes it to a fixed bar at the column's
        # bottom, so the button does not fold with the parameters
        # section or need scrolling to. It builds here anyway, since all
        # the blocking logic is this class's, and the container
        # reparents it.
        self.footer = self._build_footer()
        self._restyle()

        root.addWidget(self._body_widget, 1)

        # What was chosen last time for this button IN THIS repo wins
        # over the defaults; with nothing saved, those above stay.
        self.apply_state(params_store.load(self.root, self.capability.id))
        self._restoring = False
        self._refresh_summary()
        if self._asks():
            self._load_machine()

    # --- queried catalogs ----------------------------------------
    def _asks(self) -> bool:
        """Return whether something of the panel comes from asking."""
        cap = self.capability
        return any(a.is_queried for a in cap.axes) or bool(cap.live_state or cap.preview)

    def _load_machine(self, refresh: bool = False) -> None:
        """Ask for the SDK and VPS catalogs, not blocking the window.

        With a query already running, this one runs when it ends: what
        a task just changed, or the ⟳, would be lost otherwise.
        """
        if self._loader is not None:
            self._pending = refresh or bool(self._pending)
            return
        self._loading = not self._answered and any(a.is_queried for a in self.capability.axes)
        self._refresh_summary()
        self._loader = AxesLoader(
            self.capability,
            params_store.task_config(self.root),
            self.root or "",
            refresh,
        )
        self._loader.ready.connect(self._on_machine_ready)
        # Before `_keep`, whose `deleteLater` comes after: the panel
        # never asks a deleted loader.
        self._loader.finished.connect(self._on_loader_finished)
        _keep(self._loader)
        self._show_waiting(True)
        self._loader.start()

    def _show_waiting(self, waiting: bool) -> None:
        """Say, or stop saying, that the runs are being asked."""
        for label in self._waiting.values():
            label.setVisible(waiting)

    @Slot()
    def _on_loader_finished(self) -> None:
        """Let a new query start, and run the one that waited."""
        self._loader = None
        self._show_waiting(False)
        pending, self._pending = self._pending, None
        if pending is not None:
            self._load_machine(refresh=pending)
        else:
            self._dim.end()

    @Slot(dict)
    def _on_machine_ready(self, resolved: dict[str, Any]) -> None:
        """Fill the lists the query feeds, keeping what was chosen."""
        saved = params_store.load(self.root, self.capability.id)
        # Before filling: an axis left empty says «no hay ninguno», not
        # «leyendo el catálogo…», which nothing would replace.
        self._loading = False
        self._answered = True
        self._restoring = True
        try:
            for axis in self.capability.axes:
                if axis.name not in resolved:
                    continue
                axis.values, axis.labels = resolved[axis.name]
                axis.query_error = resolved[ERRORS].get(axis.name, "")
                axis.marks = resolved.get(MARKS, {}).get(axis.name)
                axis.value_needs = resolved.get(NEEDS, {}).get(axis.name, {})
                if axis.marks is not None:
                    axis.labels = {**axis.labels, **axis.marks.labels}
                if axis.name in self._facets:
                    self._fill_facets(axis)
                elif axis.name in self._picks:
                    self._fill_pick(axis)
                elif axis.name in self._multi_layouts:
                    self._fill_multi(axis)
                elif axis.name in self._option_layouts:
                    self._fill_options(axis)
                elif axis.name in self._field_group_layouts:
                    self._fill_field_group(axis)
                elif axis.default_from[0]:
                    # A field whose asked default follows an option:
                    # one per value of it, in the labels
                    # (`_follow_defaults`).
                    axis.default_from = (axis.default_from[0], dict(axis.labels))
                elif isinstance(field := self._fields.get(axis.name), QLineEdit):
                    # A field whose default is asked: the repo's name.
                    field.setPlaceholderText(axis.values[0] if axis.values else "")
            self._fill_live(resolved.get(LIVE, ([], {})), resolved[ERRORS].get(LIVE, ""))
            self._fill_preview(resolved.get(PREVIEW, ([], [])), resolved[ERRORS].get(PREVIEW, ""))
        finally:
            self._restoring = False
        self.apply_state(saved)
        # What a box's check said may have changed with what was read:
        # after a run, the machines are others.
        self._checked.clear()
        self._sync_all_linked()
        self._refresh_summary()

    @Slot()
    def _on_refresh_clicked(self) -> None:
        """Ask again, dimming ⟳ and what it asks until the answer."""
        self._dim.start([self.refresh_btn, *self._queried_widgets()])
        self.refresh_machine()

    def _queried_widgets(self) -> list[QWidget]:
        """Return what shows the last answer: lists, fields, notes."""
        found: list[QWidget] = []
        for name in (axis.name for axis in self.capability.axes if axis.is_queried):
            for group in (self._checks, self._options, self._facets, self._field_groups):
                found.extend(group.get(name, {}).values())
            for single in (self._picks, self._fields, self._empty_notes):
                if name in single:
                    found.append(single[name])
        if self.capability.live_state:
            found.append(self._live_box)
        if self.capability.preview:
            found.append(self._preview_box)
        return found

    def refresh_machine(self) -> None:
        """Ask again, skipping the cache.

        It is the forced path: the ⟳ of the footer, the Settings Reload
        button, since besides rereading `config.env` it may have changed
        WHICH VPS is asked, and the end of a task that just touched the
        machine. It also renews the catalogs of the SDK.
        """
        self._load_machine(refresh=True)

    def reload_catalogs(self) -> None:
        """Reread what is queried on showing the tab.

        Opening the tab is when the list is looked at, so that is when
        it has to be up to date. What is state (the AVDs, the VPS's
        services) is always asked again, while the last answer stays in
        view; the SDK's two large catalogs, which only change when the
        SDK does, come from the cache (`services/cache.py`).
        """
        if self._asks():
            self._load_machine()

    # --- building -------------------------------------------------
    def _build_body(self) -> QWidget:
        content = QWidget()
        lay = QVBoxLayout(content)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(16)
        lay.setAlignment(Qt.AlignmentFlag.AlignTop)

        # What is already running goes on top: it is the first thing to
        # know before choosing anything, and where an orphan emulator
        # stops from.
        self._live_box = self._build_live()
        lay.addWidget(self._live_box)

        # A list that follows an option goes under it.
        picks = [a for a in self.capability.pick_axes if not a.needs_option[0]]
        if picks:
            lay.addWidget(self._build_picks(picks))

        under = {a.under for a in self.capability.single_axes if a.is_box}
        for axis in self.capability.multi_axes:
            if axis.needs_option[0]:
                continue
            section = self._build_multi_axis(axis)
            if axis.name in under:
                section = self._with_boxes(axis, section)
            lay.addWidget(section)

        if len(self.steps) > 1:
            lay.addWidget(self._build_steps())

        # A single-valued axis is not chosen: «Deducido» says which one
        # it is (which mobile app, which target), and its row here hides
        # (`_sync_fixed`).
        #
        # A QUERIED axis enters even if empty: when the panel builds
        # nobody has been asked yet, and discarding it here left it
        # nowhere to appear when the answer came.
        #
        # Each axis that is not a box goes in a section of its own,
        # under its name: a name is never a white label inside
        # «Opciones», which is only for the boxes (12_interfaz §5). A
        # box of an axis (`under`) goes in its section, under it.
        singles = [a for a in self.capability.single_axes if a.values or a.is_queried]
        groups = [
            ([a, *(b for b in singles if b.is_box and b.under == a.name)], a.display)
            for a in singles
            if not a.is_box
        ]
        boxes = [a for a in singles if a.is_box and not a.under]
        if boxes:
            groups.append((boxes, QCoreApplication.translate("ParamsPanel", "Opciones")))
        for axes, title in groups:
            box = self._build_options(axes, title)
            self._options_boxes.append((box, [a.name for a in axes]))
            lay.addWidget(box)
        if groups or under:
            self._link_boxes()
            self._sync_fixed()
        for axis in self.capability.axes:
            if axis.needs_option[0] and axis.expand == "pick":
                lay.addWidget(self._build_picks([axis]))
            elif axis.needs_option[0] and axis.is_multi:
                lay.addWidget(self._build_multi_axis(axis))
        # The written fields go last, under the choices: «Otra IP» reads
        # below the option that asks for it.
        fields = [a for a in self.capability.axes if a.expand in ("field", "fields")]
        if fields:
            lay.addWidget(self._build_fields(fields))

        self._content = content
        return content

    def _build_picks(self, axes: list[AxisDef]) -> QWidget:
        """Build the long, closed lists: type to filter and choose.

        It is the panel's fourth form, and exists for the SDK's
        catalogs: a hundred devices and several hundred system images
        fit no checkboxes or segment, but they are no free text either,
        since the valid values are exactly those. The saved value is the
        id (`pixel_4`, `system-images;android-36;google_apis;x86_64`)
        and what reads is its label.
        """
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(9)

        for axis in axes:
            if axis.facets:
                lay.addWidget(self._build_facets(axis))
                continue
            combo = self._pick_combo(searchable=True)
            combo.currentIndexChanged.connect(self._refresh_summary)
            self._picks[axis.name] = combo
            self._fill_pick(axis)
            lay.addLayout(self._labeled(axis.display, combo))
        return box

    def _labeled(self, text: str, field: QWidget, *, top: bool = False) -> QHBoxLayout:
        """Return a row with the label at left and the field at right.

        The labels column is as wide as that of «Configuración del
        repo» (`EnvPanel.label_width`), and both bodies have the same
        margins: the fields of the two sections start at the same x and
        are as wide. `top` raises the label to the first line of a field
        taller than one.
        """
        label = QLabel(text)
        # The label names the field for assistive technology.
        label.setBuddy(field)
        label.setFixedWidth(self.label_width)
        # With `wordWrap` a label longer than the column breaks in two
        # instead of pushing the field to the right.
        label.setWordWrap(True)
        label.setFont(theme.font(Fonts.SIZE_SM))
        row = QHBoxLayout()
        row.setSpacing(8)
        align = Qt.AlignmentFlag.AlignTop if top else Qt.AlignmentFlag.AlignVCenter
        row.addWidget(label, 0, align)
        row.addWidget(field, 1)
        return row

    def _pick_combo(self, *, searchable: bool) -> QComboBox:
        """Return the panel's closed list.

        `searchable` makes it editable, and editable is only to be able
        to type and filter: in a catalog of a hundred devices it is the
        only way to get there, and in a list of six variants it would be
        a cursor inviting to type what cannot be typed.
        """
        combo = QComboBox()
        combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        combo.setMinimumHeight(Metrics.FIELD)
        combo.setMaxVisibleItems(18)
        # The column rules the width, not the longest item. By default a
        # QComboBox asks at minimum for its longest entry, and here some
        # have 50 characters, so the whole panel could not narrow below
        # that and scrollbars appeared in a tight column. With this the
        # combo settles for `_COMBO_MIN_CHARS` and takes what the row
        # gives. The open list keeps that same width, under the field,
        # so a long entry is cut there too.
        combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        combo.setMinimumContentsLength(_COMBO_MIN_CHARS)
        combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        if searchable:
            combo.setEditable(True)
            combo.setLineEdit(LineField())
            completer = QCompleter(combo.model(), combo)
            completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
            completer.setFilterMode(Qt.MatchFlag.MatchContains)
            completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
            combo.setCompleter(completer)
        # The default delegate draws the entries in the menu's style;
        # this one, as rows of a list, in the field's colors.
        combo.setItemDelegate(QStyledItemDelegate(combo))
        combo.setFont(theme.font(Fonts.SIZE_SM))
        theme.FIELD.on(self.pal).dress(combo, fill=False)
        return combo

    def _build_facets(self, axis: AxisDef) -> QWidget:
        """Build a `pick` axis: one short list per part of the value.

        They all trim each other. The system image catalog is several
        hundred packages that are at bottom three questions, Android
        version, variant and architecture, already permuted. In one list
        one reads three hundred almost equal labels to find the one that
        changes in a field; worse, one cannot see what exists: that
        there is no Wear OS for 36 only shows by not finding it.

        Here each list offers *only what exists given the rest chosen*
        (`AxisDef.facet_values`), and changing one recomposes the others
        (`AxisDef.resolve_facets`). What saves does not change: it is
        still the whole package sdkmanager understands.
        """
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(7)
        lay.addWidget(_SectionLabel(axis.display))

        self._facets[axis.name] = {}
        for facet in axis.facets:
            combo = self._pick_combo(searchable=False)

            def on_facet(_index: int, a: AxisDef = axis) -> None:
                self._on_facet_changed(a)

            combo.currentIndexChanged.connect(on_facet)
            self._facets[axis.name][facet.name] = combo
            lay.addLayout(self._labeled(facet.label, combo))
        self._fill_facets(axis)
        return box

    def _on_facet_changed(self, axis: AxisDef) -> None:
        self._fill_facets(axis)
        self._refresh_summary()

    def _fill_facets(self, axis: AxisDef) -> None:
        """Reload the lists of an axis by feature.

        All are redone and not only those below: it costs the same and
        avoids tracking which changed. The cascade decides what moves
        (`AxisDef.resolve_facets`), not what fired.
        """
        combos = self._facets.get(axis.name) or {}
        if not combos:
            return
        current = {name: (c.currentData() or "") for name, c in combos.items()}
        resolved = axis.resolve_facets(current)
        for facet in axis.facets:
            combo = combos[facet.name]
            combo.blockSignals(True)
            combo.clear()
            options = axis.facet_values(facet, resolved)
            for value in options:
                combo.addItem(axis.text_of(value), value)
            if not options:
                combo.addItem(
                    QCoreApplication.translate("ParamsPanel", "leyendo el catálogo…")
                    if self._loading
                    else QCoreApplication.translate("ParamsPanel", "no hay ninguna {0}").format(
                        axis.query_place
                    ),
                    "",
                )
            index = combo.findData(resolved.get(facet.name, ""))
            combo.setCurrentIndex(max(index, 0))
            combo.blockSignals(False)

    def _fill_pick(self, axis: AxisDef) -> None:
        """Reload a long list's options, keeping what was chosen.

        Without those another option leaves off (`_value_reason`).
        """
        combo = self._picks.get(axis.name)
        if combo is None:
            return
        previous = self.pick_value(axis.name)
        combo.blockSignals(True)
        combo.clear()
        if axis.allow_empty:
            # First entry and empty value: «I do not choose, let the
            # function decide». It is no more a value of the catalog, so
            # it goes here and not in `values`: the machine's catalog
            # overwrites that on each refresh.
            combo.addItem(
                axis.text_of("") or QCoreApplication.translate("ParamsPanel", "automático"), ""
            )
        for value in self._offered(axis):
            combo.addItem(axis.text_of(value), value)
        if not axis.values:
            line = combo.lineEdit()
            assert line is not None
            line.setPlaceholderText(
                QCoreApplication.translate("ParamsPanel", "leyendo el catálogo…")
                if self._loading
                else QCoreApplication.translate("ParamsPanel", "no hay ninguno {0}").format(
                    axis.query_place
                )
            )
        index = combo.findData(previous)
        combo.setCurrentIndex(index if index >= 0 else 0)
        combo.blockSignals(False)

    def _fill_multi(self, axis: AxisDef) -> None:
        """Recreate the checkboxes of a machine-filled axis."""
        lay = self._multi_layouts.get(axis.name)
        if lay is None:
            return
        # What is not saved has only its boxes to keep what is checked,
        # also those held (`_hold`).
        kept_before = self.selection(axis.name, saved=True)
        for check in self._checks.get(axis.name, {}).values():
            self._held.pop(check, None)
            self._tips.pop(check, None)
            lay.removeWidget(check)
            check.deleteLater()
        note = self._empty_notes.pop(axis.name, None)
        if note is not None:
            lay.removeWidget(note)
            note.deleteLater()
        for row in self._warned_rows.pop(axis.name, []):
            lay.removeWidget(row)
            row.deleteLater()
        # What the source says is true now wins over both.
        told = axis.marks is not None and not axis.marks.keeps
        kept: list[str] = [] if axis.remembered or told else kept_before
        disabled = axis.marks.disabled if axis.marks is not None else frozenset()
        reasons = axis.marks.reasons if axis.marks is not None else {}
        self._checks[axis.name] = {}
        for value in axis.values:
            check = QCheckBox(axis.text_of(value))
            check.setChecked(axis.starts_checked(value) or value in kept)
            # The value goes in the tooltip, and why the box cannot
            # change before it (12_interfaz.md, §5).
            hint = [reasons[value]] if value in reasons else []
            # A run's value is its repo and id, which its text says.
            if axis.text_of(value) != value and axis.source not in (RUNNING_RUNS, QUEUED_RUNS):
                hint.append(value)
            check.setToolTip("\n".join(hint))
            check.setEnabled(value not in disabled)
            check.setCursor(Qt.CursorShape.PointingHandCursor)
            check.stateChanged.connect(self._refresh_summary)
            check.stateChanged.connect(partial(self._sync_all, axis.name))
            self._checks[axis.name][value] = check
            warning = axis.marks.warnings.get(value, "") if axis.marks is not None else ""
            if warning:
                row = self._warned_row(check, warning)
                self._warned_rows.setdefault(axis.name, []).append(row)
                lay.addWidget(row)
            else:
                lay.addWidget(check)
        self._sync_all(axis.name)
        text = axis.query_error or QCoreApplication.translate(
            "ParamsPanel", "no hay ninguno {0}"
        ).format(axis.query_place)
        # The camera's axes fail together with the same message: the
        # first says it and the others stay empty.
        repeated = any(n.text() == text for n in self._empty_notes.values())
        if not axis.values and not repeated:
            # As on button axes: the gap says why it is empty. If the
            # source failed, what it said, which is what has to be
            # fixed.
            note = QLabel(text)
            note.setWordWrap(True)
            note.setFont(theme.font(Fonts.SIZE_XS))
            theme.ink(note, Colors.ON_SURFACE_VARIANT)
            self._empty_notes[axis.name] = note
            lay.addWidget(note)

    def _warned_row(self, check: QCheckBox, warning: str) -> QWidget:
        """Return a box with its warning at its right.

        The warning shortens in a narrow column. Its color does not say
        it alone: a screen reader reads it as the box's description.
        """
        row = QWidget()
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(5)
        label = ElidedLabel()
        label.setFont(theme.font(Fonts.SIZE_SM))
        theme.ink(label, Colors.WARNING)
        label.set_full(f"· {warning}")
        check.setAccessibleDescription(warning)
        lay.addWidget(check)
        lay.addWidget(label, 1)
        return row

    def _build_live(self) -> QWidget:
        """Build the header with what is running now and its ✕."""
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(7)
        lay.addWidget(_SectionLabel(QCoreApplication.translate("ParamsPanel", "Corriendo ahora")))
        self._live_layout = lay
        box.setVisible(False)
        return box

    def _fill_live(self, inventory: tuple[Any, ...], error: str = "") -> None:
        """Rebuild the list of what is alive.

        Empty, the whole header goes.
        """
        values, labels = inventory
        while self._live_layout.count() > 1:
            item = self._live_layout.takeAt(1)
            widget = item.widget() if item else None
            if widget:
                widget.deleteLater()

        for value in values:
            row = QWidget()
            flay = QHBoxLayout(row)
            flay.setContentsMargins(0, 0, 0, 0)
            flay.setSpacing(6)

            text = QLabel(f"● {labels.get(value, value)}")
            text.setFont(theme.font(Fonts.SIZE_SM))
            stop = QPushButton("✕")
            stop.setFixedSize(Metrics.TARGET, Metrics.TARGET)
            stop.setCursor(Qt.CursorShape.PointingHandCursor)
            stop.setToolTip(QCoreApplication.translate("ParamsPanel", "Apagar"))
            stop.setAccessibleName(
                QCoreApplication.translate("ParamsPanel", "Apagar {0}").format(
                    labels.get(value, value)
                )
            )
            stop.setFont(theme.font(Fonts.SIZE_SM))
            theme.glyph(stop, Colors.ON_SURFACE_VARIANT, "transparent", Colors.ERROR)
            stop.clicked.connect(lambda _=False, v=value: self.stop_requested.emit(v))

            flay.addWidget(text)
            flay.addStretch()
            flay.addWidget(stop)
            self._live_layout.addWidget(row)

        if error:
            reason = QLabel(error)
            reason.setWordWrap(True)
            reason.setFont(theme.font(Fonts.SIZE_SM))
            theme.ink(reason, Colors.ERROR)
            self._live_layout.addWidget(reason)
        self._live_box.setVisible(bool(values) or bool(error))

    def _build_preview(self) -> QWidget:
        """Build the header with what running will do.

        Hidden until the answer comes.
        """
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(7)
        title = PREVIEW_TITLES.get(self.capability.preview, "")
        lay.addWidget(_SectionLabel(QCoreApplication.translate("catalog", title)))
        self._preview_layout = lay
        box.setVisible(False)
        return box

    def _fill_preview(self, checks: tuple[list[str], list[str]], error: str = "") -> None:
        """Show what running will do, or why it could not be asked.

        One disabled check per value, in alphabetical order, marked if
        running does it: they are not chosen here, `config.env` decides
        them. The marked ones keep the blue of a marked check and not
        the gray of a disabled one, so what will run reads at a glance.
        """
        every, marked = checks
        while self._preview_layout.count() > 1:
            item = self._preview_layout.takeAt(1)
            widget = item.widget() if item else None
            if widget:
                widget.deleteLater()
        for value in sorted(every):
            check = QCheckBox(value)
            check.setChecked(value in marked)
            check.setEnabled(False)
            # Marked like an enabled check: it shows what the run will
            # take, not a choice that is off. The indicator of a
            # disabled check box takes the disabled Text.
            shown = check.palette()
            shown.setColor(
                QPalette.ColorGroup.Disabled,
                QPalette.ColorRole.Text,
                theme.CHECK.on(self.pal).bg,
            )
            check.setPalette(shown)
            hint = PREVIEW_HINTS.get(self.capability.preview, "")
            check.setToolTip(QCoreApplication.translate("catalog", hint))
            self._preview_layout.addWidget(check)
        if error:
            reason = QLabel(error)
            reason.setWordWrap(True)
            reason.setFont(theme.font(Fonts.SIZE_SM))
            theme.ink(reason, Colors.ERROR)
            self._preview_layout.addWidget(reason)
        self._preview_box.setVisible(bool(every) or bool(error))
        self._sync_nothing()

    def _build_fields(self, axes: list[AxisDef]) -> QWidget:
        """Build the written axes: an install folder, an API level."""
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(9)

        for axis in axes:
            if axis.expand == "fields":
                group = QVBoxLayout()
                group.setContentsMargins(0, 0, 0, 0)
                group.setSpacing(9)
                self._field_group_layouts[axis.name] = group
                self._field_groups[axis.name] = {}
                self._fill_field_group(axis)
                lay.addLayout(group)
                continue
            # `values[0]` is the default: a watermark of the empty
            # field, in the dim tone of the defaults of the settings
            # (`EnvRow`), and empty, the function takes it
            # (12_interfaz.md, §5).
            default = axis.values[0] if axis.values else ""
            if axis.multiline:
                # It grows with what is written, one empty line over.
                field = GrowField()
                # Tab goes to the next field, as in a QLineEdit: a list
                # has one value per line, and a tab inside one is never
                # wanted.
                field.setTabChangesFocus(True)
                field.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
                field.textChanged.connect(self._refresh_summary)
            else:
                field = LineField()
                field.setFixedHeight(Metrics.FIELD)
                if axis.cast == "int":
                    # An axis declaring `cast='int'` accepts nothing
                    # else: not letting a letter be typed is cheaper
                    # than explaining later why the port returned to
                    # 8000.
                    field.setValidator(QIntValidator(0, 2_147_483_647, field))
                field.textChanged.connect(self._refresh_summary)
            # The watermark repeats the default and nothing else: if the
            # field empties, what shows is what will run. Text
            # explaining what goes in the field would take this same
            # place and read as a value; that goes in the label.
            field.setPlaceholderText(default)
            self._dress_field(field)
            self._fields[axis.name] = field
            lay.addLayout(self._labeled(axis.display, field, top=axis.multiline))
        return box

    def _fill_field_group(self, axis: AxisDef) -> None:
        """Recreate the fields the repo declares, keeping their text.

        One per value, under its label: «Sitio fijo», not `site`.
        Empty, the function gets an empty text.
        """
        group = self._field_group_layouts.get(axis.name)
        if group is None:
            return
        written = self.field_group_value(axis.name)
        while group.count():
            item = group.takeAt(0)
            row = item.widget() if item is not None else None
            if row is not None:
                row.deleteLater()
        self._field_groups[axis.name] = {}
        for value in axis.values:
            field = LineField(written.get(value, ""))
            field.setFixedHeight(Metrics.FIELD)
            field.setToolTip(value if axis.text_of(value) != value else "")
            field.textChanged.connect(self._refresh_summary)
            self._dress_field(field)
            self._field_groups[axis.name][value] = field
            row = QWidget()
            row_layout = self._labeled(axis.text_of(value), field)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row.setLayout(row_layout)
            group.addWidget(row)

    def field_group_value(self, axis_name: str) -> dict[str, str]:
        """Return what is written in each field of a group, by value."""
        return {
            value: field.text().strip()
            for value, field in self._field_groups.get(axis_name, {}).items()
        }

    def _follow_defaults(self) -> None:
        """Make each field whose default follows an option follow it.

        It runs with every change (`_refresh_summary`): the option may
        be queried, and its boxes made again.
        """
        for axis in self.capability.field_axes:
            if axis.default_from[0]:
                self._follow_default(axis)

    def _follow_default(self, axis: AxisDef, *_: object) -> None:
        """Give a field the default of the option chosen now.

        As a watermark, in the dim tone of the defaults of the settings
        (`EnvRow`): the field stays empty, and empty, the function takes
        that default. What the user wrote stays.
        """
        field = self._fields.get(axis.name)
        if not isinstance(field, QLineEdit):
            return
        other, defaults = axis.default_from
        field.setPlaceholderText(defaults.get(self.option_value(other), ""))

    def _build_multi_axis(self, axis: AxisDef) -> QWidget:
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(7)

        title = _GroupTitle(axis.display)
        title.clicked.connect(partial(self._check_all, axis.name))
        self._group_titles[axis.name] = title
        lay.addWidget(title)

        # A run may end at any moment: the list says when it is being
        # asked, also over the last answer.
        if axis.source in (RUNNING_RUNS, QUEUED_RUNS):
            waiting = QLabel(QCoreApplication.translate("ParamsPanel", "consultando GitHub…"))
            waiting.setFont(theme.font(Fonts.SIZE_XS))
            theme.ink(waiting, Colors.ON_SURFACE_VARIANT)
            waiting.setVisible(False)
            self._waiting[axis.name] = waiting
            lay.addWidget(waiting)

        self._multi_layouts[axis.name] = lay
        self._checks[axis.name] = {}
        for value in axis.values:
            check = QCheckBox(axis.text_of(value))
            check.setChecked(axis.starts_checked(value))
            check.setCursor(Qt.CursorShape.PointingHandCursor)
            check.stateChanged.connect(self._refresh_summary)
            check.stateChanged.connect(partial(self._sync_all, axis.name))
            self._checks[axis.name][value] = check
            lay.addWidget(check)
        self._sync_all(axis.name)
        return box

    def _check_all(self, axis_name: str, *_: object) -> None:
        """Check every enabled box of the axis, or none if all were.

        A box that cannot change is neither checked nor unchecked.
        """
        enabled = [c for c in self._checks.get(axis_name, {}).values() if c.isEnabled()]
        wanted = not all(check.isChecked() for check in enabled)
        for check in enabled:
            check.setChecked(wanted)

    def _sync_all(self, axis_name: str, *_: object) -> None:
        """Let the axis's title be clicked with two boxes or more.

        And at least one enabled: one alone is clicked by itself.
        """
        title = self._group_titles.get(axis_name)
        if title is None:
            return
        checks = list(self._checks.get(axis_name, {}).values())
        title.set_active(len(checks) > 1 and any(check.isEnabled() for check in checks))

    def _build_steps(self) -> QWidget:
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(7)
        lay.addWidget(_SectionLabel(QCoreApplication.translate("ParamsPanel", "Pasos")))

        for step in self.steps:
            row = QWidget()
            row_lay = QHBoxLayout(row)
            row_lay.setContentsMargins(0, 0, 0, 0)
            row_lay.setSpacing(6)

            check = QCheckBox(step.label)
            check.setChecked(step.default or not step.optional)
            check.setCursor(Qt.CursorShape.PointingHandCursor)
            if not step.optional:
                # Checked and disabled: it always runs (12_interfaz.md,
                # §5), as the Backend of the daily start.
                check.setEnabled(False)
                check.setToolTip(QCoreApplication.translate("ParamsPanel", "Siempre corre."))
            check.stateChanged.connect(self._refresh_summary)
            self._step_checks[step.id] = check
            self._step_rows[step.id] = row

            row_lay.addWidget(check)
            row_lay.addStretch()
            lay.addWidget(row)
        return box

    def _linked(self) -> list[AxisDef]:
        """Return the boxes that follow the other options."""
        return [a for a in self.capability.single_axes if a.enabled_if]

    def _link_boxes(self) -> None:
        """Enable each linked box only when its box or check allow."""
        self._boxes_linked = True
        for checks in self._options.values():
            for check in checks.values():
                check.toggled.connect(self._sync_all_linked)
        self._sync_all_linked()

    def _sync_all_linked(self, *_: object) -> None:
        """Sync every linked box with the options checked now."""
        linked = self._linked()
        if not linked:
            return
        self._sync_fixed()
        for axis in linked:
            self._sync_linked(axis)

    def _need_reason(self, axis: AxisDef) -> str:
        """Return why another control leaves an axis off, or empty.

        Its step unchecked (`AxisDef.needs_step`), or its option not
        chosen (`AxisDef.needs_option`): «Solo con «…».».
        """
        step = self._step_checks.get(axis.needs_step) if axis.needs_step else None
        if step is not None and not self._runs(step):
            return _only_with(step.text())
        other, value = axis.needs_option
        source = self._axis(other) if other else None
        if source is None:
            return ""
        chosen = self._chosen(other)
        if value:
            return "" if value in chosen else _only_with(source.text_of(value))
        return "" if chosen else _only_with(source.display)

    def _value_reason(self, axis: AxisDef, value: str) -> str:
        """Return why the option chosen leaves a value off, or empty.

        What the source says the value goes with
        (`AxisDef.value_needs`): a function offered on other systems.
        """
        if value not in axis.value_needs:
            return ""
        other, allowed = axis.value_needs[value]
        source = self._axis(other)
        if source is None or allowed & set(self._chosen(other)):
            return ""
        names = QCoreApplication.translate("ParamsPanel", " o ").join(
            f"«{source.text_of(v)}»" for v in source.values if v in allowed
        )
        return QCoreApplication.translate("ParamsPanel", "Solo con {0}.").format(names)

    def _offered(self, axis: AxisDef) -> list[str]:
        """Return the values a long list offers with the options now."""
        return [v for v in axis.values if not self._value_reason(axis, v)]

    def _runs(self, step: QCheckBox) -> bool:
        """Return whether a step's box is checked and not turned off."""
        return step not in self._held and step.isChecked()

    def _chosen(self, axis_name: str) -> list[str]:
        """Return what is checked now on an option axis or a list."""
        return [*self.option_values(axis_name), *self.selection(axis_name)]

    def _sync_needs(self) -> None:
        """Turn off what another control of the panel leaves idle.

        Not hidden: that control is in the same panel (12_interfaz.md,
        §5). A box shows unchecked meanwhile (`_hold`), also each of a
        list; an exclusive axis keeps its mark, in gray; a field and a
        long list keep what they have, also each list of one by feature.
        """
        for axis in self.capability.axes:
            if not (axis.needs_step or axis.needs_option[0] or axis.value_needs):
                continue
            why = self._need_reason(axis)
            if axis.is_box or axis.is_multi:
                checks = (self._options if axis.is_box else self._checks).get(axis.name, {})
                for value, check in checks.items():
                    off = why or self._value_reason(axis, value)
                    # What it says of itself still holds: what replacing
                    # a secret breaks is read before turning it on.
                    own = self._tips.get(check, check.toolTip()) if off and not why else ""
                    self._hold(check, "\n".join(t for t in (off, own) if t))
                self._sync_all(axis.name)
                continue
            if axis.expand == "fields":
                for value, line in self._field_groups.get(axis.name, {}).items():
                    off = why or self._value_reason(axis, value)
                    line.setEnabled(not off)
                    line.setToolTip(off or (value if axis.text_of(value) != value else ""))
                continue
            combo = self._picks.get(axis.name)
            if combo is not None and axis.value_needs:
                shown = [combo.itemData(i) for i in range(combo.count())]
                if shown != self._offered(axis):
                    self._fill_pick(axis)
            widgets = list(self._facets.get(axis.name, {}).values())
            widget = (
                self._option_rows.get(axis.name)
                or self._picks.get(axis.name)
                or self._fields.get(axis.name)
            )
            for each in [*widgets, *([widget] if widget is not None else [])]:
                each.setEnabled(not why)
                each.setToolTip(why)

    def _hold(self, check: QCheckBox, why: str) -> None:
        """Turn a box off while `why` says why; empty, turn it back on.

        Off, it is disabled and unchecked, with `why` as its tooltip,
        and `_held` keeps its value; back on, it gets that value.
        """
        if why:
            if check not in self._held:
                self._tips[check] = check.toolTip()
                self._held[check] = check.isChecked()
            elif check.isChecked():
                self._held[check] = True
            check.setChecked(False)
            check.setEnabled(False)
            check.setToolTip(why)
        elif check in self._held:
            check.setEnabled(True)
            check.setToolTip(self._tips.pop(check, ""))
            check.setChecked(self._held.pop(check))

    def _saved(self, check: QCheckBox) -> bool:
        """Return a box's value: the held one if it is turned off."""
        return self._held.get(check, check.isChecked())

    def _set(self, check: QCheckBox, value: bool) -> None:
        """Give a box a value; a held one gets it when it is back on."""
        if check in self._held:
            self._held[check] = value
        else:
            check.setChecked(value)

    def _check_key(self, axis: AxisDef) -> str:
        """Return what a check of `enabled_if` depends on."""
        return json.dumps(
            {
                name: self.option_value(name)
                for name in self._options
                if name != axis.name and not (self._axis(name) or axis).is_box
            },
            sort_keys=True,
        )

    def _sync_linked(self, axis: AxisDef) -> None:
        """Enable or disable a linked box, asking its check."""
        mine = self._options.get(axis.name, {}).get(axis.truthy)
        if mine is None or not axis.enabled_if:
            return
        reason = QCoreApplication.translate("ParamsPanel", "Consultando la máquina…")
        key = self._check_key(axis)
        if (axis.name, key) in self._checked:
            reason = self._checked[axis.name, key]
        elif (axis.name, key) not in self._checking:
            self._ask_check(axis, key)
        if reason:
            mine.setChecked(False)
        mine.setEnabled(not reason)
        mine.setToolTip(reason)

    def _ask_check(self, axis: AxisDef, key: str) -> None:
        """Ask `enabled_if` in a thread; its answer syncs the box."""
        self._checking.add((axis.name, key))
        thread = BoxCheck(
            axis.name,
            key,
            axis.enabled_if,
            self.capability.kwargs_from(self.payload()),
            params_store.task_config(self.root),
            self.root or "",
        )
        thread.ready.connect(self._on_checked)
        _keep(thread)
        thread.start()

    @Slot(str, str, str)
    def _on_checked(self, axis_name: str, key: str, reason: str) -> None:
        self._checking.discard((axis_name, key))
        self._checked[axis_name, key] = reason
        axis = self._axis(axis_name)
        if axis is not None:
            self._sync_linked(axis)

    def _build_options(self, axes: list[AxisDef], title: str) -> QWidget:
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(9)
        lay.addWidget(_SectionLabel(title))
        self._add_option_rows(axes, lay)
        return box

    def _with_boxes(self, axis: AxisDef, section: QWidget) -> QWidget:
        """Return the section of a list with its boxes under it.

        In a layout of their own: the list is filled again when its
        source answers, and its boxes would go below them.
        """
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(16)
        lay.addWidget(section)
        boxes = [a for a in self.capability.single_axes if a.is_box and a.under == axis.name]
        self._add_option_rows(boxes, lay)
        return box

    def _add_option_rows(self, axes: list[AxisDef], lay: QVBoxLayout) -> None:
        """Add one row of options per axis."""
        for axis in axes:
            row_widget = QWidget()
            row = QVBoxLayout(row_widget)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(4)
            self._option_rows[axis.name] = row_widget
            # The checkboxes do not hang from `row` but from their own
            # container, because a queried axis draws TWICE: empty while
            # asking, and again with the values that came. Without this
            # container there would be nowhere to put them back, which
            # is why the VPS services axis never appeared.
            holder = QWidget()
            hlay = QVBoxLayout(holder)
            hlay.setContentsMargins(0, 0, 0, 0)
            hlay.setSpacing(4)
            self._option_layouts[axis.name] = hlay
            self._fill_options(axis)
            row.addWidget(holder)
            lay.addWidget(row_widget)

    def _fill_options(self, axis: AxisDef) -> None:
        """Recreate an axis's exclusive options.

        It serves both cases: drawing it the first time, and redoing it
        when the catalog filling it finished answering.
        """
        lay = self._option_layouts.get(axis.name)
        if lay is None:
            return
        for check in self._options.get(axis.name, {}).values():
            lay.removeWidget(check)
            check.deleteLater()
        note = self._empty_notes.pop(axis.name, None)
        if note is not None:
            lay.removeWidget(note)
            note.deleteLater()
        # The old group goes with its buttons: a queried axis refills
        # each time the tab shows, and leaving them stacked is one dead
        # group per click.
        previous = self._option_groups.pop(axis.name, None)
        if previous is not None:
            previous.deleteLater()

        group = QButtonGroup(self)
        # An axis that allows nothing checked is exclusive by hand
        # (`_only`): Qt's exclusive group does not let the checked one
        # be unchecked.
        group.setExclusive(not axis.allow_empty)
        self._option_groups[axis.name] = group
        self._options[axis.name] = {}
        # An axis with one exclusive value is not chosen: it shows
        # fixed. Unless nothing checked is a choice too.
        locked = len(axis.exclusive_values) <= 1 and not axis.combine and not axis.allow_empty
        for value in axis.values:
            # `text_of` and not the bare value: an exclusive axis can
            # also have a value that does not read (`0.0.0.0`, the `''`
            # of «all priorities»). The label is of the same class as a
            # long list's, declared in the same place.
            check = QCheckBox(axis.text_of(value))
            check.setCursor(Qt.CursorShape.PointingHandCursor)
            if value in axis.danger:
                theme.ink(check, Colors.ERROR)
            if value in axis.combine:
                # An independent toggle: outside the group, it starts
                # off, or on if it is a box whose default it is.
                check.setChecked(axis.is_box and axis.default == value)
            else:
                group.addButton(check)
                check.setChecked(value == axis.initial)
                if locked:
                    # Only option: shown checked with the selected
                    # color, but it cannot be unchecked: the exclusive
                    # group already prevents releasing the only button,
                    # and there is no other to jump to. It stays
                    # enabled, not gray, so it reads as a live choice,
                    # not a dead one.
                    check.setChecked(True)
                    check.setToolTip(
                        QCoreApplication.translate("ParamsPanel", "Única opción disponible")
                    )
            if axis.allow_empty:
                check.toggled.connect(partial(self._only, axis.name, value))
            check.toggled.connect(self._refresh_summary)
            if self._boxes_linked:
                check.toggled.connect(self._sync_all_linked)
            self._options[axis.name][value] = check
            lay.addWidget(check)

        # One that does not apply here hides, with nothing to say
        # (`_sync_fixed`).
        if not axis.values and not self._absent(axis):
            # The same text as an empty long list's watermark: the gap
            # has to say why it is empty, not stay mute. A failed query
            # says why it failed, as the boxes do.
            if self._loading:
                text = QCoreApplication.translate("ParamsPanel", "leyendo el catálogo…")
            else:
                text = axis.query_error or QCoreApplication.translate(
                    "ParamsPanel", "no hay ninguno {0}"
                ).format(axis.query_place)
            note = QLabel(text)
            note.setFont(theme.font(Fonts.SIZE_XS))
            theme.ink(note, Colors.ON_SURFACE_VARIANT)
            self._empty_notes[axis.name] = note
            lay.addWidget(note)
        self._sync_fixed()

    def _only(self, axis_name: str, value: str, checked: bool) -> None:
        """Uncheck the other options of an axis when one is checked."""
        if not checked:
            return
        for other, check in self._options.get(axis_name, {}).items():
            if other != value:
                check.setChecked(False)

    # --- «Deducido» -----------------------------------------------
    def _build_deduced(self) -> QWidget:
        """Build the body of «Deducido», empty until there is something.

        Blocks, each hidden while empty: what running will do with what
        is checked now («Al ejecutar»), what it will install (the
        packages) and the options with one value. A key left empty that
        runs with its default is not here: its field shows that default
        as its watermark.
        """
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(16)
        lay.setAlignment(Qt.AlignmentFlag.AlignTop)
        self._plan_box, self._plan_lines = self._deduced_block(
            QCoreApplication.translate("ParamsPanel", "Al ejecutar")
        )
        lay.addWidget(self._plan_box)
        self._preview_box = self._build_preview()
        lay.addWidget(self._preview_box)
        self._fixed_box, self._fixed_lines = self._deduced_block(
            QCoreApplication.translate("ParamsPanel", "Fijas")
        )
        lay.addWidget(self._fixed_box)
        self._nothing = QLabel(
            QCoreApplication.translate("ParamsPanel", "Esta acción no usa nada deducido.")
        )
        self._nothing.setFont(theme.font(Fonts.SIZE_XS))
        theme.ink(self._nothing, Colors.ON_SURFACE_VARIANT)
        lay.addWidget(self._nothing)
        return box

    def _deduced_block(self, title: str) -> tuple[QWidget, QVBoxLayout]:
        """Return a hidden block with its label, and where lines go."""
        block = QWidget()
        lay = QVBoxLayout(block)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        lay.addWidget(_SectionLabel(title))
        lines = QVBoxLayout()
        lines.setSpacing(4)
        lay.addLayout(lines)
        block.setVisible(False)
        return block, lines

    def _fill_lines(self, block: QWidget, lines: QVBoxLayout, rows: list[tuple[str, str]]) -> None:
        """Put one «label  value» line per row in a block."""
        while lines.count():
            item = lines.takeAt(0)
            widget = item.widget() if item is not None else None
            if widget is not None:
                widget.deleteLater()
        for label, value in rows:
            line = QHBoxLayout()
            name = QLabel(label)
            name.setFont(theme.font(Fonts.SIZE_SM))
            name.setFixedWidth(self.label_width)
            name.setWordWrap(True)
            shown = QLabel(value)
            shown.setFont(theme.font(Fonts.SIZE_SM))
            shown.setWordWrap(True)
            shown.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            holder = QWidget()
            line.setContentsMargins(0, 0, 0, 0)
            line.addWidget(name)
            line.addWidget(shown, 1)
            holder.setLayout(line)
            lines.addWidget(holder)
        block.setVisible(bool(rows))
        self._sync_nothing()

    def _sync_nothing(self) -> None:
        """Say so when no block has anything."""
        self._nothing.setVisible(
            self._plan_box.isHidden()
            and self._preview_box.isHidden()
            and self._fixed_box.isHidden()
        )

    def _sync_plan(self) -> None:
        """Say what running will do with what is checked now.

        Hidden while the options are still being read: with none
        checked yet, it would say what an empty choice does.
        """
        if not self.capability.plan:
            return
        plan: list[tuple[str, str]] = (
            []
            if self._loading
            else plan_lines(self.capability.plan, self.capability.kwargs_from(self.payload()))
        )
        if plan != self._shown_plan:
            self._shown_plan = plan
            self._fill_lines(self._plan_box, self._plan_lines, plan)

    def _absent(self, axis: AxisDef) -> bool:
        """Return whether the source said the axis does not apply here.

        It answered with no values, and the axis declares why that is
        so (`AxisDef.absent_reason`).
        """
        return (
            bool(axis.absent_reason)
            and self._answered
            and not axis.values
            and not axis.query_error
        )

    def _sync_fixed(self) -> None:
        """Move the one-valued options from «Opciones» to «Deducido».

        And hide those that do not apply here (`_absent`).
        """
        fixed = []
        for axis in self.capability.single_axes:
            row = self._option_rows.get(axis.name)
            if row is None:
                continue
            locked = len(axis.values) == 1 and not axis.combine and not axis.allow_empty
            row.setVisible(not locked and not self._absent(axis))
            if locked:
                fixed.append((axis.display, axis.text_of(axis.values[0])))
        for box, shown in self._options_boxes:
            box.setVisible(any(not self._option_rows[name].isHidden() for name in shown))
        if fixed != self._shown_fixed:
            self._shown_fixed = fixed
            self._fill_lines(self._fixed_box, self._fixed_lines, fixed)

    def _dress_field(self, field: QWidget) -> None:
        """Paint a written field as a field of the repo."""
        theme.FIELD.on(self.pal).dress(field, fill=False)
        field.setFont(theme.font(Fonts.SIZE_SM))

    def _build_footer(self) -> QFrame:
        foot = QFrame()
        lay = QHBoxLayout(foot)
        lay.setContentsMargins(16, 10, 16, 10)
        lay.setSpacing(8)

        # At left, away from Run: emptying the log runs nothing.
        clear_btn = QPushButton(QCoreApplication.translate("ParamsPanel", "Limpiar"))
        clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_btn.setFixedHeight(28)
        clear_btn.setToolTip(
            QCoreApplication.translate(
                "ParamsPanel", "Vaciar el log de esta pestaña y cerrar sus túneles SSH"
            )
        )
        clear_btn.clicked.connect(self.clear_requested.emit)
        self.clear_btn = clear_btn
        lay.addWidget(clear_btn)

        # After Limpiar, an icon as the star: ask again what the panel
        # queries, skipping the cache. Only where something is queried.
        self.refresh_btn = QPushButton("⟳")
        # As tall as the footer's other buttons.
        self.refresh_btn.setFixedSize(28, 28)
        self.refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.refresh_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.refresh_btn.setFont(theme.font(Fonts.SIZE_XL))
        self.refresh_btn.setAccessibleName(QCoreApplication.translate("ParamsPanel", "Actualizar"))
        tip = QCoreApplication.translate(
            "ParamsPanel", "Actualizar: volver a preguntar las listas de esta acción"
        )
        self.refresh_btn.setToolTip(tip)
        self.refresh_btn.setAccessibleDescription(tip)
        self.refresh_btn.setProperty(theme.PRESS_INK, True)
        self.refresh_btn.clicked.connect(self._on_refresh_clicked)
        self.refresh_btn.setVisible(self._asks())
        lay.addWidget(self.refresh_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        # After Limpiar, at left, away from Run: it marks the action
        # being looked at, the other place being the search row's
        # stripe.
        self.fav_star = FavoriteStar(self.pal.accent)
        self.fav_star.set_favorite(favorites.is_favorite(self.capability.id))
        self.fav_star.marked.connect(self._on_star_marked)
        lay.addWidget(self.fav_star, 0, Qt.AlignmentFlag.AlignVCenter)
        lay.addStretch()

        self.dry_btn: QPushButton | None = None
        # Such as `clean_artifacts`, `sync_common_files` and deleting
        # emulators: the button is the only way to ask for a dry run.
        if self.capability.dry_run:
            self.dry_btn = QPushButton(QCoreApplication.translate("ParamsPanel", "Simulacro"))
            self.dry_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.dry_btn.setFixedHeight(28)
            self.dry_btn.setToolTip(
                QCoreApplication.translate(
                    "ParamsPanel", "Corre sin tocar nada: solo muestra qué haría"
                )
            )
            self.dry_btn.clicked.connect(lambda: self._emit_execute(dry_run=True))
            lay.addWidget(self.dry_btn)

        self.run_btn = QPushButton(QCoreApplication.translate("ParamsPanel", "Ejecutar"))
        self.run_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.run_btn.setFixedHeight(28)
        self.run_btn.clicked.connect(self._emit_execute)

        lay.addWidget(self.run_btn)
        self._restyle_run()
        self._restyle_refresh()
        return foot

    @Slot(bool)
    def _on_star_marked(self, value: bool) -> None:
        favorites.set_favorite(self.capability.id, value)
        self.favorite_changed.emit()

    def refresh_favorite(self) -> None:
        """Catch the star up when another surface marked its action."""
        self.fav_star.set_favorite(favorites.is_favorite(self.capability.id))

    # --- state ---
    def selection(self, axis_name: str, *, saved: bool = False) -> list[str]:
        """Return the values checked on an axis.

        With `saved`, a held box counts with its value (`_held`).
        """
        checks = self._checks.get(axis_name, {})
        if saved:
            return [v for v, c in checks.items() if self._saved(c)]
        return [v for v, c in checks.items() if c.isChecked()]

    def active_steps(self) -> list[Step]:
        """Return the steps that run: checked, of this scope, and on.

        A step held off by another (`Step.needs`) does not run.
        """
        scope = self.option_value("scope")
        held = {step_id for step_id, check in self._step_checks.items() if check in self._held}
        return [s for s in self._checked_steps() if s.applies(scope) and s.id not in held]

    def _checked_steps(self) -> list[Step]:
        # With one required step the section does not draw: with no
        # checkbox, the step is active by definition.
        """Return the checked steps, whatever the scope.

        They are what is saved: switching to the other scope and back
        keeps the boxes as they were.
        """
        return [
            s
            for s in self.steps
            if s.id not in self._step_checks or self._saved(self._step_checks[s.id])
        ]

    def option_value(self, axis_name: str) -> str:
        """Return an axis's exclusive value."""
        for value, check in self._options.get(axis_name, {}).items():
            if check.isChecked():
                return value
        return ""

    def option_values(self, axis_name: str, *, saved: bool = False) -> list[str]:
        """Return an axis's exclusive value and its combined ones.

        With `saved`, a held box counts with its value (`_held`).
        """
        checks = self._options.get(axis_name, {})
        if saved:
            return [v for v, c in checks.items() if self._saved(c)]
        return [v for v, c in checks.items() if c.isChecked()]

    def _axis(self, axis_name: str) -> AxisDef | None:
        return next((a for a in self.capability.axes if a.name == axis_name), None)

    def _option_payload(self, axis_name: str, *, saved: bool = False) -> list[str] | str:
        """Return a `combine` axis's value as a list, the rest as one.

        It can have two marks at once (`patch` + `build`). With `saved`,
        a held box counts with its value (`_held`).
        """
        axis = self._axis(axis_name)
        if axis and axis.combine:
            return self.option_values(axis_name, saved=saved)
        return self.option_value(axis_name)

    def pick_value(self, axis_name: str) -> str:
        """Return the id chosen in a long list (not its label).

        An axis by feature saves the id in no combo: the catalog builds
        it from what is checked in each list, because the id is all the
        tool understands (`AxisDef.value_for`).
        """
        combos = self._facets.get(axis_name)
        if combos is not None:
            axis = self._axis(axis_name)
            if axis is None:
                return ""
            return axis.value_for({n: (c.currentData() or "") for n, c in combos.items()})
        combo = self._picks.get(axis_name)
        if combo is None:
            return ""
        value = combo.currentData()
        return value if isinstance(value, str) else ""

    def _pick_names(self) -> list[str]:
        """Return the axes that save a loose id, in one list or several.

        Both cases travel in the same `picks` bucket.
        """
        return [*self._picks, *self._facets]

    def field_value(self, axis_name: str) -> str:
        """Return the text of a one-line field or a multi-line box.

        Both widgets save the same, text, but do not ask for it with the
        same method, and whoever reads the payload need not know which
        drew.
        """
        field = self._fields.get(axis_name)
        if field is None:
            return ""
        text = field.toPlainText() if isinstance(field, QPlainTextEdit) else field.text()
        return text.strip()

    def state(self) -> dict[str, Any]:
        """Return what is saved of what is checked, serializable."""
        remembered = {a.name for a in self.capability.axes if a.remembered}
        return {
            "variants": {
                name: self.selection(name, saved=True)
                for name in self._checks
                if name in remembered
            },
            "steps": [s.id for s in self._checked_steps()],
            "options": {
                name: self._option_payload(name, saved=True)
                for name in self._options
                if name in remembered
            },
            "fields": {
                **{name: self.field_value(name) for name in self._fields if name in remembered},
                **{
                    name: self.field_group_value(name)
                    for name in self._field_groups
                    if name in remembered
                },
            },
            "picks": {name: self.pick_value(name) for name in self._pick_names()},
        }

    def apply_state(self, state: dict[str, Any] | None) -> None:
        """Check again what was saved, tolerating a changed catalog.

        Values that no longer exist are ignored and new axes keep their
        default.
        """
        if not state:
            return
        previous, self._restoring = self._restoring, True
        try:
            variants = state.get("variants") or {}
            for axis_name, checks in self._checks.items():
                saved = variants.get(axis_name)
                if saved is None:
                    continue
                for value, check in checks.items():
                    self._set(check, value in saved)

            steps = state.get("steps")
            if steps is not None:
                for step_id, check in self._step_checks.items():
                    if check.isEnabled() or check in self._held:
                        self._set(check, step_id in steps)

            options = state.get("options") or {}
            for axis_name, checks in self._options.items():
                saved = options.get(axis_name)
                if saved is None:
                    continue
                checked = set(saved) if isinstance(saved, list) else {saved}
                axis = self._axis(axis_name)
                combine = axis.combine if axis else set()
                empty = axis.allow_empty if axis else False
                row = self._option_rows.get(axis_name)
                for value, check in checks.items():
                    if check in self._held:
                        self._set(check, value in checked)
                        continue
                    # A row off for its step still takes what was saved.
                    if not (check.isEnabledTo(row) if row else check.isEnabled()):
                        continue  # fixed axis: its mark stays untouched
                    if value in combine or empty:
                        # A save without this value = an unchecked
                        # toggle.
                        check.setChecked(value in checked)
                    elif value in checked:
                        # the exclusive group unchecks the rest
                        check.setChecked(True)

            picks = state.get("picks") or {}
            for axis_name, combo in self._picks.items():
                chosen = picks.get(axis_name)
                if not chosen:
                    continue
                index = combo.findData(chosen)
                # A value that no longer exists (a deleted AVD, an
                # uninstalled image) is not forced: the first of the
                # list stays.
                if index >= 0:
                    combo.setCurrentIndex(index)

            # An axis by feature saves the whole id like those above:
            # restoring it means breaking it down and leaving each list
            # on its part. `resolve_facets` by itself discards those
            # that no longer exist.
            for axis_name, combos in self._facets.items():
                chosen = picks.get(axis_name)
                axis = self._axis(axis_name)
                if not chosen or axis is None:
                    continue
                for name, part in axis.facets_of(chosen).items():
                    combo = combos.get(name)
                    if combo is None:
                        continue
                    index = combo.findData(part)
                    if index < 0:
                        combo.blockSignals(True)
                        combo.addItem(axis.text_of(part), part)
                        index = combo.count() - 1
                        combo.blockSignals(False)
                    combo.setCurrentIndex(index)
                self._fill_facets(axis)

            fields = state.get("fields") or {}
            for axis_name, field in self._fields.items():
                saved = fields.get(axis_name)
                # A saved empty string is a valid choice (it returns to
                # the default); a new axis is not. The default saved
                # when it was written in the field goes back to the
                # watermark.
                # A default still being asked (the repo's name) has no
                # value yet.
                default = next(
                    (
                        a.values[0]
                        for a in self.capability.field_axes
                        if a.name == axis_name and a.values
                    ),
                    "",
                )
                if saved is not None and default and saved.strip() == default:
                    saved = ""
                if saved is not None:
                    if isinstance(field, QPlainTextEdit):
                        field.setPlainText(saved)
                    else:
                        field.setText(saved)
            for axis_name, group in self._field_groups.items():
                written = fields.get(axis_name)
                if not isinstance(written, dict):
                    continue
                for value, line in group.items():
                    if value in written:
                        line.setText(written[value])
        finally:
            self._restoring = previous

    def _persist(self) -> None:
        if self._restoring:
            return
        state = self.state()
        # A queried axis without values (still reading, or its source
        # failed) says nothing of what is chosen: what is saved stays.
        # Saving its emptiness erased it, and when values came nothing
        # was restored.
        saved = params_store.load(self.root, self.capability.id) or {}
        for axis in self.capability.axes:
            if not (axis.is_queried and not axis.values):
                continue
            for bucket in ("variants", "picks", "fields"):
                previous = saved.get(bucket) or {}
                if axis.name in previous:
                    state[bucket][axis.name] = previous[axis.name]
                else:
                    # With nothing saved, the default wins when its
                    # values arrive.
                    state[bucket].pop(axis.name, None)
        params_store.save(self.root, self.capability.id, state)
        self.params_changed.emit()

    def payload(self) -> dict[str, Any]:
        """Return what the run needs, grouped by control type.

        A field or a long list turned off by another control goes
        empty, and a field of a group off does not go: the function
        does not get what is disabled (12_interfaz.md, §5).
        """
        return {
            "capability_id": self.capability.id,
            "variants": {name: self.selection(name) for name in self._checks},
            "steps": [s.id for s in self.active_steps()],
            "options": {name: self._option_payload(name) for name in self._options},
            "fields": {
                **{
                    name: self.field_value(name) if field.isEnabled() else ""
                    for name, field in self._fields.items()
                },
                **{
                    name: {
                        value: line.text().strip()
                        for value, line in group.items()
                        if line.isEnabled()
                    }
                    for name, group in self._field_groups.items()
                },
            },
            "picks": {
                name: self.pick_value(name) if self._pick_on(name) else ""
                for name in self._pick_names()
            },
            "missing_env": self._missing_keys(),
        }

    def _pick_on(self, axis_name: str) -> bool:
        """Return whether a long list is not turned off by another.

        One by feature is off with all its lists.
        """
        combos = [*self._facets.get(axis_name, {}).values()]
        combo = self._picks.get(axis_name)
        if combo is not None:
            combos.append(combo)
        return not combos or any(c.isEnabled() for c in combos)

    def set_env(self, values: dict[str, str]) -> None:
        """Take the settings panel's values, for the check."""
        self._env = values
        self._refresh_summary()

    def set_palette(self, pal: Palette) -> None:
        """Repaint the whole panel when the repo's color changes.

        Not only the Run button. Fields and lists kept the style sheet
        dictated when built, so it has to be dictated again one by one.
        """
        self.pal = pal
        self._restyle()
        self.fav_star.set_accent(pal.accent)
        self._restyle_refresh()

    def _restyle_refresh(self) -> None:
        # As the star: the glyph in the text, the hover in the accent.
        theme.glyph(self.refresh_btn, Colors.ON_SURFACE, tint(self.pal.accent, 0.16))

    def _restyle(self) -> None:
        # The panel is the BODY of the «Parámetros» section; its check
        # boxes take the repo's accent as Highlight, and the scroll's
        # viewport fills with Base, the body's color.
        theme.SECTION_BODY.on(self.pal).dress(self)
        theme.SECTION_BODY.on(self.pal).dress(self.deduced)
        theme.FOOTER.on(self.pal).band(self.footer, "top")
        for button in (self.clear_btn, self.dry_btn):
            if button is not None:
                # Clear and Dry run: outline, not fill. The only filled
                # button of the footer is Run.
                theme.BUTTON.on(self.pal).dress(button, fill=False)
                button.setFont(theme.font(Fonts.SIZE_SM))
        for field in self._fields.values():
            self._dress_field(field)
        for group in self._field_groups.values():
            for line in group.values():
                self._dress_field(line)
        combos = list(self._picks.values())
        combos += [c for facets in self._facets.values() for c in facets.values()]
        for combo in combos:
            theme.FIELD.on(self.pal).dress(combo, fill=False)
        self._restyle_run()

    def refresh_run_state(self) -> None:
        """Restore the Run button according to the current blockers.

        Public for whoever disabled the button from outside while truly
        running (`widgets/tab_panel.py::_run_real`) and needs to return
        it to the state it should have, not simply enabled.
        """
        self._refresh_summary()

    def relevant_keys(self) -> set[str]:
        """Return the `.env` keys it may need WITH WHAT IS CHECKED NOW.

        It filters the settings panel. It follows the selection, not the
        whole catalog, in all three sources: the axis, its `uses_env`
        and the steps. Otherwise the form asked for data the run would
        never read: the VPS's IP and key with `Configurar base de datos`
        on `local`.

        It is exactly the set of `_missing_keys`, with `relevant`
        instead of `required`: that is the only difference there should
        be, since what shows and what blocks come from the same
        selection.
        """
        needed = set(relevant_keys_for(self.capability.id))
        if self.capability.id in fields.READ_BY:
            needed |= {setting.key for setting in self.repo_fields}
        for axis in self.capability.axes:
            chosen = self.selection(axis.name) + self.option_values(axis.name)
            needed |= axis.keys_for(chosen)
            for value in chosen:
                needed |= axis.uses_env.get(value, set())
        for step in self.active_steps():
            needed |= step.requires_env
            needed |= set(relevant_keys_for(step.id))
        return needed

    def chosen_apps(self) -> list[str]:
        """Return the apps of the repo checked on its discovered axes.

        The settings panel resolves with them what depends on the app:
        where its framework leaves a build (`EnvPanel.set_apps`).
        """
        return [
            value
            for axis in self.capability.axes
            if axis.discover
            for value in self.selection(axis.name) + self.option_values(axis.name)
        ]

    # --- internal ---

    def _missing_keys(self) -> list[str]:
        """Return the keys without which the action truly cannot run.

        Not only those with no text in the field. A key with a fixed
        default (`ROOT_USER='root'`) or a dynamic one (`DB_USER` from
        the repo's name, resolved by `Config.get`) must not stay amber.
        Wrapping `self._env` in a `Config` asks the same question as at
        run time.
        """
        needed = set(required_keys_for(self.capability.id))
        for axis in self.capability.axes:
            needed |= axis.keys_for(self.selection(axis.name) + self.option_values(axis.name))
        for step in self.active_steps():
            needed |= step.requires_env
            needed |= set(required_keys_for(step.id))
        name = "" if self.root is None else envfile.repo_name_of(self.root)
        cfg = envfile.Config(self._env, repo_name=name)
        return sorted(k for k in needed if not cfg.get(k))

    def blockers(self) -> list[str]:
        """Return why it cannot run without opening the tab.

        Public for `quick_run`, which reports it in the console
        (`widgets/tab_panel.py::quick_run`).
        """
        return self._blockers()

    def _blockers(self) -> list[str]:
        """Return the reasons «Ejecutar» cannot run."""
        reasons = []
        # A discovered axis without values is not «you forgot to
        # choose»: the repo does not have that. It says so, and does not
        # also ask to choose from an empty list.
        if self._loading:
            return [QCoreApplication.translate("ParamsPanel", "leyendo el catálogo…")]
        # An axis that does not apply here blocks nothing, unless none
        # of the button applies: then there is nothing to run.
        absent = [a for a in self.capability.axes if self._absent(a)]
        if absent and len(absent) == len(self.capability.axes):
            return list(dict.fromkeys(a.absent_reason for a in absent))
        # Nor does one another control turns off: it does not run.
        off = {a.name for a in self.capability.axes if self._need_reason(a)}
        vacios = {
            a.name
            for a in self.capability.axes
            if a.is_discovered and not a.values and not self._absent(a) and a.name not in off
        }
        for axis in self.capability.axes:
            if axis.name not in vacios:
                continue
            if axis.query_error:
                # The camera's three axes fail with the same message:
                # once is enough.
                if axis.query_error not in reasons:
                    reasons.append(axis.query_error)
                continue
            donde = (
                axis.query_place
                if axis.is_queried
                else QCoreApplication.translate("ParamsPanel", "en este repo")
            )
            # An optional axis that also admits being empty (the two
            # lists of «Liberar disco») does not block: having no
            # created AVDs does not prevent deleting an image.
            if axis.allow_empty:
                continue
            reasons.append(
                QCoreApplication.translate("ParamsPanel", "no hay {0} {1}").format(
                    axis.display.lower(), donde
                )
            )
        for axis in self.capability.field_axes:
            if axis.name in off:
                continue
            if axis.required and not self.field_value(axis.name).strip():
                reasons.append(
                    QCoreApplication.translate("ParamsPanel", "escribe {0}").format(
                        axis.display.lower()
                    )
                )
        for axis in self.capability.pick_axes:
            if axis.name in off:
                continue
            if axis.values and not axis.allow_empty and not self.pick_value(axis.name):
                reasons.append(
                    QCoreApplication.translate("ParamsPanel", "elige {0}").format(
                        axis.display.lower()
                    )
                )
        for axis in self.capability.multi_axes:
            if axis.name in vacios or axis.name in off:
                continue
            if not axis.allow_empty and not self.selection(axis.name):
                reasons.append(
                    QCoreApplication.translate(
                        "ParamsPanel", "selecciona al menos un valor en {0}"
                    ).format(axis.display.lower())
                )
        reasons += self._any_of()
        if not self.active_steps():
            reasons.append(
                QCoreApplication.translate("ParamsPanel", "selecciona al menos un paso")
            )
        missing = self._missing_keys()
        if missing:
            reasons.append(
                QCoreApplication.translate(
                    "ParamsPanel", "faltan claves de configuración: {0}"
                ).format(names(missing))
            )
        return reasons

    def _any_of(self) -> list[str]:
        """Return why none of the lists of `Capability.any_of` runs.

        Each may stay empty, not all: with nothing on any, as with
        nothing checked.
        """
        lists = [a for a in self.capability.multi_axes if a.name in self.capability.any_of]
        if not lists or any(self.selection(a.name) for a in lists):
            return []
        if not any(a.values for a in lists):
            return [
                QCoreApplication.translate("ParamsPanel", "no hay ninguno {0}").format(
                    lists[0].query_place
                )
            ]
        return [
            QCoreApplication.translate(
                "ParamsPanel", "selecciona al menos un valor en {0}"
            ).format(
                QCoreApplication.translate("ParamsPanel", " o ").join(
                    a.display.lower() for a in lists
                )
            )
        ]

    @Slot()
    def _refresh_summary(self, *_args) -> None:
        scope = self.option_value("scope")
        scopes = self._axis("scope")
        for step in self.steps:
            check = self._step_checks.get(step.id)
            row = self._step_rows.get(step.id)
            if check is None or row is None or not (step.scopes or step.needs):
                continue
            why = ""
            if step.scopes and scopes is not None:
                # With one scope to choose, the other is not chosen
                # here: its steps do not show (12_interfaz.md, §5).
                row.setVisible(len(scopes.values) > 1 or step.applies(scope))
                if not step.applies(scope):
                    names = ", ".join(scopes.text_of(s) for s in sorted(step.scopes))
                    why = _only_with(names)
            needed = self._step_checks.get(step.needs) if step.needs else None
            if not why and needed is not None and not self._runs(needed):
                why = _only_with(needed.text())
            self._hold(check, why)
        self._sync_needs()
        self._follow_defaults()
        self._persist()
        blockers = self._blockers()
        self.run_btn.setEnabled(not blockers)
        self.run_btn.setToolTip(blockers[0].capitalize() if blockers else "")
        self._sync_plan()
        if self.dry_btn is not None:
            self.dry_btn.setEnabled(not blockers)
            self.dry_btn.setToolTip(
                blockers[0].capitalize()
                if blockers
                else QCoreApplication.translate(
                    "ParamsPanel", "Corre sin tocar nada: solo muestra qué haría"
                )
            )
        self._restyle_run()

    def _restyle_run(self) -> None:
        # Enabled, filled with the accent (`variant`); disabled, in the
        # colors of Run off.
        enabled = self.run_btn.isEnabled()
        self.run_btn.setProperty(theme.VARIANT, "primary" if enabled else "")
        look = theme.RUN_BUTTON if enabled else theme.RUN_BUTTON_OFF
        look.on(self.pal).dress(self.run_btn, fill=False)
        self.run_btn.setFont(theme.font(Fonts.SIZE_SM, QFont.Weight.DemiBold))
        self.run_btn.update()

    @Slot()
    def _emit_execute(self, *, dry_run: bool = False) -> bool:
        if self._blockers():
            return False
        payload = self.payload()
        # Only THIS run's payload: nothing is saved.
        payload["dry_run"] = dry_run
        self.execute_requested.emit(payload)
        return True

    def try_run(self) -> bool:
        """Run with the tab's parameters and return whether it ran.

        On opening they are those saved for this button in this repo, or
        the defaults if never touched. The search's ▶ button uses it.
        """
        return self._emit_execute()
