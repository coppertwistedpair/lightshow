"""Reusable widgets and dialogs: color swatches and the fixture add/edit dialogs."""
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QComboBox,
    QColorDialog, QMessageBox, QDialog, QLineEdit, QDialogButtonBox, QSpinBox,
    QRadioButton, QDoubleSpinBox,
)
from PyQt6.QtCore import Qt, QEvent, QMimeData, pyqtSignal
from PyQt6.QtGui import QColor, QDrag

from core.fixtures import FIXTURE_TYPES, DEFAULT_FIXTURE_TYPE, channel_count, max_start_address
from gui import theme
from gui.theme import styled


def _swatch_style(bg, fg=None, extra=""):
    fg_css = f"color: {fg};" if fg else ""
    return (f"QPushButton {{ background-color: {bg}; {fg_css} border: 1px solid rgba(255,255,255,45); "
            f"border-radius: 8px; padding: 0; {extra} }}"
            f"QPushButton:hover {{ border: 2px solid {theme.ACCENT}; }}")


def _style_ok_button(buttons):
    styled(buttons.button(QDialogButtonBox.StandardButton.Ok), role='primary')


class ColorSwatch(QPushButton):
    """A colored square button that opens a color picker when clicked."""

    colorChanged = pyqtSignal()

    def __init__(self, color=(255, 0, 0), parent=None):
        super().__init__(parent)
        self.setFixedSize(52, 52)
        self.set_color(color)
        self.clicked.connect(self._pick_color)

    def set_color(self, color):
        r, g, b = color[0], color[1], color[2]
        self.color = (r, g, b, 0, 0, 0)
        self.setStyleSheet(_swatch_style(f"rgb({r},{g},{b})"))

    def _pick_color(self):
        r, g, b = self.color[0], self.color[1], self.color[2]
        picked = QColorDialog.getColor(
            QColor(r, g, b), self.window(), "Pick a Color",
            QColorDialog.ColorDialogOption.DontUseNativeDialog
        )
        if picked.isValid():
            self.set_color((picked.red(), picked.green(), picked.blue()))
            self.colorChanged.emit()


_CHANNEL_SWATCH_PROPS = {
    'W':  {'label': 'W',  'bg': '#ffffff', 'fg': '#000000', 'color': (0, 0, 0, 0, 255, 0)},
    'A':  {'label': 'A',  'bg': '#ff8800', 'fg': '#000000', 'color': (0, 0, 0, 255, 0, 0)},
    'UV': {'label': 'UV', 'bg': '#6600cc', 'fg': '#ffffff', 'color': (0, 0, 0, 0, 0, 255)},
}


class ChannelSwatch(QPushButton):
    """A fixed swatch representing a dedicated LED channel (W, A, or UV)."""

    def __init__(self, channel, parent=None):
        super().__init__(parent)
        props = _CHANNEL_SWATCH_PROPS[channel]
        self.color = props['color']
        self.setFixedSize(52, 52)
        self.setText(props['label'])
        self.setStyleSheet(_swatch_style(props['bg'], props['fg'], "font-weight: bold; font-size: 13pt;"))


class SwatchContainer(QWidget):
    """Wraps a color or channel swatch with an X button overlay and drag-to-reorder support."""

    def __init__(self, swatch, parent=None):
        super().__init__(parent)
        self.swatch = swatch
        self._drag_start = None
        self.setFixedSize(58, 64)

        swatch.setParent(self)
        swatch.setFixedSize(52, 52)
        swatch.move(0, 12)
        swatch.installEventFilter(self)

        self._x_btn = QPushButton("×", self)
        self._x_btn.setFixedSize(18, 18)
        self._x_btn.move(40, 0)
        self._x_btn.setStyleSheet(
            f"QPushButton {{ background: {theme.SURFACE_3}; color: {theme.TEXT}; border-radius: 9px; "
            f"font-size: 11pt; font-weight: bold; border: 1px solid #4a505e; padding: 0; }}"
            f"QPushButton:hover {{ background: {theme.DANGER}; border-color: {theme.DANGER}; }}"
        )
        self._x_btn.raise_()

    @property
    def color(self):
        return self.swatch.color

    def set_removable(self, removable):
        self._x_btn.setVisible(removable)

    def eventFilter(self, obj, event):
        if obj is self.swatch:
            if event.type() == QEvent.Type.MouseButtonPress:
                self._drag_start = event.position().toPoint()
            elif event.type() == QEvent.Type.MouseMove:
                if (event.buttons() & Qt.MouseButton.LeftButton) and self._drag_start:
                    if (event.position().toPoint() - self._drag_start).manhattanLength() >= 10:
                        self._drag_start = None
                        drag = QDrag(self)
                        mime = QMimeData()
                        mime.setText(str(id(self)))
                        drag.setMimeData(mime)
                        drag.setPixmap(self.grab())
                        drag.setHotSpot(event.position().toPoint())
                        drag.exec(Qt.DropAction.MoveAction)
                        return True
        return False


class SwatchRow(QWidget):
    """Horizontal row of SwatchContainers supporting drag-to-reorder.

    Emits `changed` whenever the user adds, removes, recolors or reorders a swatch.
    """

    changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(8)
        self._containers = []

    def add_swatch(self, swatch, notify=True):
        container = SwatchContainer(swatch, self)
        container._x_btn.clicked.connect(lambda: self._remove(container))
        if isinstance(swatch, ColorSwatch):
            swatch.colorChanged.connect(self.changed.emit)
        self._layout.addWidget(container)
        self._containers.append(container)
        self._update_x_buttons()
        if notify:
            self.changed.emit()

    def set_colors(self, colors):
        """Replace all swatches without emitting `changed` (used when loading a zone)."""
        self.clear()
        for color in colors:
            channel = next((k for k, p in _CHANNEL_SWATCH_PROPS.items()
                            if tuple(p['color']) == tuple(color)), None)
            self.add_swatch(ChannelSwatch(channel) if channel else ColorSwatch(color), notify=False)

    def _remove(self, container):
        if len(self._containers) <= 1:
            return
        self._containers.remove(container)
        self._layout.removeWidget(container)
        container.setParent(None)
        container.deleteLater()
        self._update_x_buttons()
        self.changed.emit()

    def _update_x_buttons(self):
        removable = len(self._containers) > 1
        for c in self._containers:
            c.set_removable(removable)

    def colors(self):
        return [c.color for c in self._containers]

    def clear(self):
        for c in list(self._containers):
            self._layout.removeWidget(c)
            c.setParent(None)
            c.deleteLater()
        self._containers.clear()

    def dragEnterEvent(self, event):
        if event.mimeData().hasText():
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        event.acceptProposedAction()

    def dropEvent(self, event):
        try:
            target_id = int(event.mimeData().text())
        except (ValueError, AttributeError):
            return
        dragged = next((c for c in self._containers if id(c) == target_id), None)
        if dragged is None:
            return

        drop_x = event.position().toPoint().x()
        old_idx = self._containers.index(dragged)
        insert_idx = len(self._containers)
        for i, c in enumerate(self._containers):
            if drop_x < c.x() + c.width() // 2:
                insert_idx = i
                break

        if insert_idx == old_idx:
            event.acceptProposedAction()
            return

        self._containers.pop(old_idx)
        self._layout.removeWidget(dragged)
        if insert_idx > old_idx:
            insert_idx -= 1
        self._containers.insert(insert_idx, dragged)
        self._layout.insertWidget(insert_idx, dragged)
        event.acceptProposedAction()
        self.changed.emit()


class FixtureDialog(QDialog):
    """Asks for a fixture's type, name and DMX start address.

    `on_ok(name, address, fixture_type)` is called when OK is pressed; if it raises, the error
    is shown and the dialog stays open so the user can fix the value.
    """

    def __init__(self, title, on_ok, name="", address=1,
                 fixture_type=None, name_editable=True, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._on_ok = on_ok
        layout = QVBoxLayout(self)

        layout.addWidget(QLabel("Light model:"))
        self.type_combo = QComboBox()
        for key, info in FIXTURE_TYPES.items():
            self.type_combo.addItem(info['label'], key)
        if fixture_type is not None:
            self.type_combo.setCurrentIndex(self.type_combo.findData(fixture_type))
        layout.addWidget(self.type_combo)

        layout.addWidget(QLabel("Name (e.g. 'Stage Left'):"))
        self.edit = QLineEdit(name)
        self.edit.setEnabled(name_editable)
        layout.addWidget(self.edit)

        layout.addWidget(QLabel("DMX start address (must match the address set on the light):"))
        addr_row = QHBoxLayout()
        self.addr_spin = QSpinBox()
        self.addr_spin.setRange(1, max_start_address(self.type_combo.currentData()))
        self.addr_spin.setValue(address)
        self.addr_spin.setFixedWidth(80)
        addr_row.addWidget(self.addr_spin)
        self.range_label = QLabel()
        addr_row.addWidget(self.range_label)
        addr_row.addStretch()
        layout.addLayout(addr_row)
        self.addr_spin.valueChanged.connect(self._update_range_label)
        self.type_combo.currentIndexChanged.connect(self._on_type_changed)
        self._update_range_label()

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        _style_ok_button(buttons)
        buttons.accepted.connect(self._try_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        (self.edit if name_editable else self.addr_spin).setFocus()

    def _on_type_changed(self):
        # Models differ in channel count, so the highest valid start address changes too
        self.addr_spin.setMaximum(max_start_address(self.type_combo.currentData()))
        self._update_range_label()

    def _update_range_label(self):
        start = self.addr_spin.value()
        count = channel_count(self.type_combo.currentData())
        self.range_label.setText(f"uses channels {start}–{start + count - 1}  ({count} ch)")

    def _try_accept(self):
        name = self.edit.text().strip()
        if not name:
            QMessageBox.warning(self, "Name Needed", "Give this light a name.")
            return
        try:
            self._on_ok(name, self.addr_spin.value(), self.type_combo.currentData())
        except ValueError as e:
            QMessageBox.warning(self, "Can't Use That Address", str(e))
            return
        self.accept()


class BulkAddDialog(QDialog):
    """Adds several lights of one model with evenly spaced addresses.

    `on_ok(names, first_address, step, fixture_type)` is called when OK is pressed;
    if it raises, the error is shown and the dialog stays open.
    `suggest_address(fixture_type)` gives a free first address for the chosen model.
    """

    def __init__(self, on_ok, suggest_address, fixture_type=DEFAULT_FIXTURE_TYPE, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Add Multiple Fixtures")
        self._on_ok = on_ok
        self._suggest_address = suggest_address
        layout = QVBoxLayout(self)

        layout.addWidget(QLabel("Light model (all lights must be set to this DMX mode):"))
        self.type_combo = QComboBox()
        for key, info in FIXTURE_TYPES.items():
            self.type_combo.addItem(info['label'], key)
        self.type_combo.setCurrentIndex(self.type_combo.findData(fixture_type))
        layout.addWidget(self.type_combo)

        form = QHBoxLayout()
        form.addWidget(QLabel("How many:"))
        self.count_spin = QSpinBox()
        self.count_spin.setRange(1, 100)
        self.count_spin.setValue(4)
        form.addWidget(self.count_spin)
        form.addSpacing(12)
        form.addWidget(QLabel("Name:"))
        self.name_edit = QLineEdit("Light")
        form.addWidget(self.name_edit)
        layout.addLayout(form)

        addr = QHBoxLayout()
        addr.addWidget(QLabel("First address:"))
        self.addr_spin = QSpinBox()
        self.addr_spin.setRange(1, 512)
        addr.addWidget(self.addr_spin)
        addr.addSpacing(12)
        addr.addWidget(QLabel("Address step:"))
        self.step_spin = QSpinBox()
        self.step_spin.setRange(1, 512)
        self.step_spin.setToolTip("Gap between each light's start address. "
                                  "Equal to the channel count = packed back to back.")
        addr.addWidget(self.step_spin)
        addr.addStretch()
        layout.addLayout(addr)

        self.preview = QLabel()
        self.preview.setWordWrap(True)
        layout.addWidget(self.preview)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        _style_ok_button(buttons)
        buttons.accepted.connect(self._try_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.type_combo.currentIndexChanged.connect(self._on_type_changed)
        for w in (self.count_spin, self.addr_spin, self.step_spin):
            w.valueChanged.connect(self._update_preview)
        self.name_edit.textChanged.connect(self._update_preview)
        self._on_type_changed()

    def _fixture_type(self):
        return self.type_combo.currentData()

    def _on_type_changed(self):
        count = channel_count(self._fixture_type())
        self.step_spin.setMinimum(count)
        self.step_spin.setValue(count)
        suggested = self._suggest_address(self._fixture_type())
        if suggested is not None:
            self.addr_spin.setValue(suggested)
        self._update_preview()

    def names(self):
        base = self.name_edit.text().strip()
        return [f"{base} {i + 1}" for i in range(self.count_spin.value())]

    def _update_preview(self):
        names = self.names()
        first, step = self.addr_spin.value(), self.step_spin.value()
        count = channel_count(self._fixture_type())
        last_start = first + (len(names) - 1) * step
        lines = [f"{n}  →  address {first + i * step}" for i, n in enumerate(names[:3])]
        if len(names) > 4:
            lines.append("…")
        if len(names) > 3:
            lines.append(f"{names[-1]}  →  address {last_start}")
        lines.append(f"Uses channels {first}–{last_start + count - 1}.")
        if last_start + count - 1 > 512:
            lines.append("⚠ Doesn't fit in the 512-channel universe.")
        self.preview.setText("\n".join(lines))

    def _try_accept(self):
        if not self.name_edit.text().strip():
            QMessageBox.warning(self, "Name Needed", "Give these lights a name.")
            return
        try:
            self._on_ok(self.names(), self.addr_spin.value(), self.step_spin.value(),
                        self._fixture_type())
        except ValueError as e:
            QMessageBox.warning(self, "Can't Add These Lights", str(e))
            return
        self.accept()


class TransitionDialog(QDialog):
    """Confirms a change to what's on the lights, and asks how to transition.

    Remembers the last choice (cut vs fade, and fade length) for the session.
    """

    _last_fade = True
    _last_seconds = 5.0

    def __init__(self, title, question, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        layout = QVBoxLayout(self)
        label = QLabel(question)
        label.setWordWrap(True)
        layout.addWidget(label)

        self.cut_radio = QRadioButton("Hard cut (switch instantly)")
        fade_row = QHBoxLayout()
        self.fade_radio = QRadioButton("Fade over")
        self.seconds_spin = QDoubleSpinBox()
        self.seconds_spin.setRange(0.5, 120.0)
        self.seconds_spin.setSingleStep(0.5)
        self.seconds_spin.setDecimals(1)
        self.seconds_spin.setSuffix(" s")
        self.seconds_spin.setValue(TransitionDialog._last_seconds)
        fade_row.addWidget(self.fade_radio)
        fade_row.addWidget(self.seconds_spin)
        fade_row.addStretch()
        layout.addWidget(self.cut_radio)
        layout.addLayout(fade_row)
        (self.fade_radio if TransitionDialog._last_fade else self.cut_radio).setChecked(True)
        self.seconds_spin.valueChanged.connect(lambda _v: self.fade_radio.setChecked(True))

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Apply")
        _style_ok_button(buttons)
        layout.setSpacing(10)
        buttons.accepted.connect(self._remember_and_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def fade_seconds(self):
        return self.seconds_spin.value() if self.fade_radio.isChecked() else 0.0

    def _remember_and_accept(self):
        TransitionDialog._last_fade = self.fade_radio.isChecked()
        TransitionDialog._last_seconds = self.seconds_spin.value()
        self.accept()

    @staticmethod
    def ask(parent, title, question):
        """Show the dialog. Returns fade seconds (0 = hard cut), or None if cancelled."""
        dlg = TransitionDialog(title, question, parent)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return None
        return dlg.fade_seconds()
