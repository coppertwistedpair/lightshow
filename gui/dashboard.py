"""Main page: DMX connection, grandmaster, and a live card for every zone."""
import time

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QPushButton, QLabel, QComboBox,
    QFrame, QSlider, QScrollArea, QMessageBox, QInputDialog, QSizePolicy,
)
from PyQt6.QtCore import Qt, pyqtSignal, QSize
from PyQt6.QtGui import QPainter, QColor, QPen
import serial.tools.list_ports

from core.renderers import MODES
from gui.widgets import TransitionDialog


class DotsWidget(QWidget):
    """One circle per fixture, painted in the color it is showing right now."""

    DOT = 18
    GAP = 6

    def __init__(self, parent=None):
        super().__init__(parent)
        self._colors = []
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

    def set_colors(self, colors):
        colors = list(colors)
        if colors != self._colors:
            resized = len(colors) != len(self._colors)
            self._colors = colors
            if resized:
                self.updateGeometry()
            self.update()

    def _per_row(self, width):
        return max(1, (width + self.GAP) // (self.DOT + self.GAP))

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        rows = max(1, -(-len(self._colors) // self._per_row(width)))
        return rows * (self.DOT + self.GAP)

    def sizeHint(self):
        return QSize(200, self.heightForWidth(200))

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor('#555'), 1))
        per_row = self._per_row(self.width())
        for i, (r, g, b) in enumerate(self._colors):
            row, col = divmod(i, per_row)
            p.setBrush(QColor(r, g, b))
            p.drawEllipse(col * (self.DOT + self.GAP), row * (self.DOT + self.GAP),
                          self.DOT, self.DOT)
        if not self._colors:
            p.setPen(QColor('#888'))
            p.drawText(0, self.DOT - 4, "No lights yet")


def level_text(show, zone):
    """'80%', or '100% → 80%' when the grandmaster is pulling the zone below its setting."""
    level = show.zone_level(zone)
    return f"{zone.dimmer}%" if level == zone.dimmer else f"{zone.dimmer}% → {level}%"


def status_text(zone):
    if zone.running:
        return "● Fading in" if zone.fading else "● Running"
    return "○ Fading out" if zone.fading else "○ Stopped"


class ZoneCard(QFrame):
    opened = pyqtSignal(object)  # zone

    def __init__(self, show, zone, request_save, parent=None):
        super().__init__(parent)
        self.show_data = show
        self.zone = zone
        self._request_save = request_save
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumWidth(240)
        self.setToolTip("Click to open this zone")
        layout = QVBoxLayout(self)

        self.name_label = QLabel()
        self.name_label.setStyleSheet("font-size: 16px; font-weight: bold;")
        layout.addWidget(self.name_label)
        self.status_label = QLabel()
        layout.addWidget(self.status_label)
        self.dots = DotsWidget()
        layout.addWidget(self.dots)
        self.count_label = QLabel()
        self.count_label.setStyleSheet("color: #888;")
        layout.addWidget(self.count_label)

        dim_row = QHBoxLayout()
        dim_row.addWidget(QLabel("Dimmer"))
        self.dimmer = QSlider(Qt.Orientation.Horizontal)
        self.dimmer.setRange(0, 100)
        self.dimmer.setValue(zone.dimmer)
        self.dimmer.setCursor(Qt.CursorShape.ArrowCursor)
        self.dimmer.valueChanged.connect(self._on_dimmer)
        dim_row.addWidget(self.dimmer)
        self.level_label = QLabel()
        self.level_label.setMinimumWidth(80)
        dim_row.addWidget(self.level_label)
        layout.addLayout(dim_row)
        self.refresh()

    def _on_dimmer(self, value):
        # Zone dimmer is instant, no confirmation
        self.show_data.set_zone_dimmer(self.zone, value)
        self._request_save()
        self.refresh()

    def refresh(self):
        z = self.zone
        self.name_label.setText(z.name)
        mode = MODES[z.settings.mode][0]
        self.status_label.setText(f"{status_text(z)}  ·  {mode}")
        self.status_label.setStyleSheet(
            f"color: {'#22aa44' if z.running else '#999'}; font-weight: bold;")
        n = len(z.fixtures)
        self.count_label.setText(f"{n} light group{'s' if n != 1 else ''}")
        if self.dimmer.value() != z.dimmer and not self.dimmer.isSliderDown():
            self.dimmer.blockSignals(True)
            self.dimmer.setValue(z.dimmer)
            self.dimmer.blockSignals(False)
        self.level_label.setText(level_text(self.show_data, z))
        self.dots.set_colors(z.preview if len(z.preview) == n else [(0, 0, 0)] * n)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.opened.emit(self.zone)
        super().mousePressEvent(event)


class Dashboard(QWidget):
    zoneOpened = pyqtSignal(object)   # zone
    zonesChanged = pyqtSignal()

    def __init__(self, show, dmx, request_save, parent=None):
        super().__init__(parent)
        self.show_data = show
        self.dmx = dmx
        self._request_save = request_save
        self._cards = []
        root = QVBoxLayout(self)

        # ── Connection ──
        conn = QHBoxLayout()
        conn.addWidget(QLabel("DMX Interface (Enttec Pro):"))
        self.port_combo = QComboBox()
        self.port_combo.setMinimumWidth(110)
        conn.addWidget(self.port_combo)
        refresh_btn = QPushButton("Refresh")
        refresh_btn.clicked.connect(self.refresh_ports)
        conn.addWidget(refresh_btn)
        self.connect_btn = QPushButton("Connect")
        self.connect_btn.setCheckable(True)
        self.connect_btn.clicked.connect(self._toggle_connect)
        conn.addWidget(self.connect_btn)
        self.status_label = QLabel()
        conn.addWidget(self.status_label)
        conn.addStretch()
        root.addLayout(conn)
        self._set_status(False)
        self.refresh_ports()

        # ── Grandmaster + show controls ──
        ctl = QHBoxLayout()
        ctl.addWidget(QLabel("Grandmaster"))
        self.gm_slider = QSlider(Qt.Orientation.Horizontal)
        self.gm_slider.setRange(0, 100)
        self.gm_slider.setValue(show.grandmaster)
        self.gm_slider.setMinimumWidth(220)
        self.gm_slider.valueChanged.connect(self._on_grandmaster)
        ctl.addWidget(self.gm_slider)
        self.gm_label = QLabel(f"{show.grandmaster}%")
        self.gm_label.setMinimumWidth(40)
        self.gm_label.setStyleSheet("font-weight: bold;")
        ctl.addWidget(self.gm_label)
        ctl.addSpacing(20)
        start_all = QPushButton("Start All")
        start_all.setStyleSheet("background-color: #2a7a2a; color: white; font-weight: bold;")
        start_all.clicked.connect(self._start_all)
        ctl.addWidget(start_all)
        blackout = QPushButton("Blackout All")
        blackout.setStyleSheet("background-color: #992222; color: white; font-weight: bold;")
        blackout.clicked.connect(self._blackout_all)
        ctl.addWidget(blackout)
        ctl.addStretch()
        add_zone = QPushButton("+ Add Zone")
        add_zone.clicked.connect(self._add_zone)
        ctl.addWidget(add_zone)
        root.addLayout(ctl)

        # ── Zone cards ──
        self.grid_host = QWidget()
        self.grid = QGridLayout(self.grid_host)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignTop)
        for col in range(3):
            self.grid.setColumnStretch(col, 1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(self.grid_host)
        root.addWidget(scroll, stretch=1)

        self.empty_label = QLabel("No zones yet. Click “+ Add Zone” to create one (e.g. Bar, Red Hallway).")
        self.empty_label.setStyleSheet("color: #888; padding: 20px;")
        self.rebuild_cards()

    # ── Zones ──

    def rebuild_cards(self):
        for card in self._cards:
            self.grid.removeWidget(card)
            card.setParent(None)  # hide now; deleteLater alone leaves it painted until the next loop
            card.deleteLater()
        self._cards = []
        self.grid.removeWidget(self.empty_label)
        self.empty_label.setParent(None)
        if not self.show_data.zones:
            self.grid.addWidget(self.empty_label, 0, 0)
            return
        for i, zone in enumerate(self.show_data.zones):
            card = ZoneCard(self.show_data, zone, self._request_save)
            card.opened.connect(self.zoneOpened.emit)
            self.grid.addWidget(card, i // 3, i % 3)
            self._cards.append(card)

    def tick(self):
        for card in self._cards:
            card.refresh()
        self._check_connection()

    def _add_zone(self):
        name, ok = QInputDialog.getText(self, "Add Zone", "Zone name (e.g. 'Bar', 'Red Hallway'):")
        if not ok:
            return
        try:
            zone = self.show_data.add_zone(name)
        except ValueError as e:
            QMessageBox.warning(self, "Can't Add Zone", str(e))
            return
        self.zonesChanged.emit()
        self.zoneOpened.emit(zone)

    def _on_grandmaster(self, value):
        # Grandmaster is instant, no confirmation
        self.show_data.set_grandmaster(value)
        self.gm_label.setText(f"{value}%")
        self._request_save()

    def _start_all(self):
        stopped = [z for z in self.show_data.zones if not z.running]
        if not stopped:
            QMessageBox.information(self, "Start All", "All zones are already running.")
            return
        names = ", ".join(z.name for z in stopped)
        fade = TransitionDialog.ask(self, "Start All", f"Start {len(stopped)} zone(s): {names}?")
        if fade is not None:
            self.show_data.start_all(time.monotonic(), fade)

    def _blackout_all(self):
        if not any(z.running for z in self.show_data.zones):
            return
        fade = TransitionDialog.ask(self, "Blackout All", "Stop every zone and black out all lights?")
        if fade is not None:
            self.show_data.stop_all(time.monotonic(), fade)

    # ── DMX connection ──

    def refresh_ports(self):
        self.port_combo.clear()
        ports = serial.tools.list_ports.comports()
        for p in ports:
            self.port_combo.addItem(p.device)
        if not ports:
            self.port_combo.addItem("(none found)")

    def _set_status(self, connected, text=None):
        if connected:
            self.connect_btn.setText("Disconnect")
            self.status_label.setText(text or "● Connected")
            self.status_label.setStyleSheet("color: #22aa44; font-weight: bold;")
        else:
            self.connect_btn.setText("Connect")
            self.status_label.setText(text or "● Disconnected")
            self.status_label.setStyleSheet("color: #cc3333; font-weight: bold;")

    def _toggle_connect(self, checked):
        if checked:
            port = self.port_combo.currentText()
            if port.startswith("("):
                self.connect_btn.setChecked(False)
                QMessageBox.warning(self, "No COM Port",
                                    "No COM port found.\n\nMake sure your Enttec Pro is plugged in, "
                                    "then click Refresh.")
                return
            try:
                self.dmx.connect(port)
                self._set_status(True, f"● Connected  ({port})")
            except Exception as e:
                self.connect_btn.setChecked(False)
                QMessageBox.critical(self, "Connection Failed", str(e))
        else:
            # Zones keep running (previews still update); the interface just stops receiving
            self.dmx.disconnect()
            self._set_status(False)

    def _check_connection(self):
        if self.connect_btn.isChecked() and not self.dmx.is_connected():
            self.dmx.disconnect()
            self.connect_btn.setChecked(False)
            self._set_status(False, "● Connection lost")
            QMessageBox.warning(
                self, "DMX Connection Lost",
                "Lost contact with the Enttec Pro.\n\n"
                "Check the USB cable, click Refresh, then Connect again.")
