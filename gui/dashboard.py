"""Main page: DMX connection, grandmaster, and a live card for every zone."""
import time

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QPushButton, QLabel, QComboBox,
    QFrame, QSlider, QScrollArea, QMessageBox, QInputDialog, QSizePolicy,
)
from PyQt6.QtCore import Qt, pyqtSignal, QSize, QRectF, QPointF
from PyQt6.QtGui import QPainter, QColor, QPen, QRadialGradient, QLinearGradient, QPainterPath
import serial.tools.list_ports

from core.renderers import MODES
from core.show import START_FADE_SECONDS
from gui import theme
from gui.theme import styled, set_prop


class DotsWidget(QWidget):
    """One circle per fixture, painted in the color it is showing right now."""

    DOT = 22
    GAP = 12
    PAD = 5      # room for the glow around the edge dots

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
        return max(1, (width - 2 * self.PAD + self.GAP) // (self.DOT + self.GAP))

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        rows = max(1, -(-len(self._colors) // self._per_row(width)))
        return rows * (self.DOT + self.GAP) - self.GAP + 2 * self.PAD

    def sizeHint(self):
        return QSize(200, self.heightForWidth(200))

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        per_row = self._per_row(self.width())
        d, pad = self.DOT, self.PAD
        for i, (r, g, b) in enumerate(self._colors):
            row, col = divmod(i, per_row)
            center = QPointF(pad + col * (d + self.GAP) + d / 2, pad + row * (d + self.GAP) + d / 2)
            # Soft glow that scales with how bright the light is
            level = max(r, g, b) / 255
            if level > 0.02:
                glow = QRadialGradient(center, d * 0.85)
                c = QColor(r, g, b, int(150 * level))
                glow.setColorAt(0.45, c)
                c.setAlpha(0)
                glow.setColorAt(1.0, c)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(glow)
                p.drawEllipse(center, d * 0.85, d * 0.85)
            p.setPen(QPen(QColor(255, 255, 255, 40) if level > 0.02 else QColor('#3b4150'), 1))
            p.setBrush(QColor(r, g, b))
            p.drawEllipse(center, d / 2, d / 2)
        if not self._colors:
            p.setPen(QColor(theme.MUTED))
            p.drawText(pad, pad + d - 6, "No lights yet")


def level_text(show, zone):
    """'80%', or '100% → 80%' when the grandmaster is pulling the zone below its setting."""
    level = show.zone_level(zone)
    return f"{zone.dimmer}%" if level == zone.dimmer else f"{zone.dimmer}% → {level}%"


def zone_status(zone):
    """(pill text, pill state) for a zone."""
    if zone.running:
        return ("FADING IN", 'fading') if zone.fading else ("RUNNING", 'running')
    return ("FADING OUT", 'fading') if zone.fading else ("STOPPED", 'stopped')


def show_status(label, zone):
    text, state = zone_status(zone)
    if label.text() != text:
        label.setText(text)
    set_prop(label, 'state', state)


def live_colors(zone):
    n = len(zone.fixtures)
    return zone.preview if len(zone.preview) == n else [(0, 0, 0)] * n


class ZoneCard(QFrame):
    opened = pyqtSignal(object)  # zone

    def __init__(self, show, zone, request_save, parent=None):
        super().__init__(parent)
        self.show_data = show
        self.zone = zone
        self._request_save = request_save
        styled(self, role='card')
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumWidth(240)
        self.setToolTip("Click to open this zone")
        self._strip = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 18, 16, 14)
        layout.setSpacing(8)

        top = QHBoxLayout()
        self.name_label = styled(QLabel(), role='cardTitle')
        top.addWidget(self.name_label, stretch=1)
        self.status_label = styled(QLabel(), role='pill')
        top.addWidget(self.status_label, alignment=Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(top)
        self.count_label = styled(QLabel(), role='muted')
        layout.addWidget(self.count_label)
        self.dots = DotsWidget()
        layout.addWidget(self.dots)

        dim_row = QHBoxLayout()
        dim_row.addWidget(styled(QLabel("Dimmer"), role='muted'))
        self.dimmer = QSlider(Qt.Orientation.Horizontal)
        self.dimmer.setRange(0, 100)
        self.dimmer.setValue(zone.dimmer)
        self.dimmer.setCursor(Qt.CursorShape.ArrowCursor)
        self.dimmer.valueChanged.connect(self._on_dimmer)
        dim_row.addWidget(self.dimmer)
        self.level_label = styled(QLabel(), role='value')
        self.level_label.setMinimumWidth(86)
        self.level_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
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
        if self.name_label.text() != z.name:
            self.name_label.setText(z.name)
        show_status(self.status_label, z)
        mode = MODES[z.settings.mode][0]
        n = len(z.fixtures)
        self.count_label.setText(f"{mode}  ·  {n} light group{'s' if n != 1 else ''}")
        if self.dimmer.value() != z.dimmer and not self.dimmer.isSliderDown():
            self.dimmer.blockSignals(True)
            self.dimmer.setValue(z.dimmer)
            self.dimmer.blockSignals(False)
        self.level_label.setText(level_text(self.show_data, z))
        colors = live_colors(z)
        self.dots.set_colors(colors)
        if colors != self._strip:
            self._strip = list(colors)
            self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        # Thin strip across the top of the card in the zone's live colors
        lit = [c for c in self._strip if max(c) > 8]
        if not lit:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        clip = QPainterPath()
        clip.addRoundedRect(r, 12, 12)
        p.setClipPath(clip)
        grad = QLinearGradient(r.left(), 0, r.right(), 0)
        if len(lit) == 1:
            lit = lit * 2
        for i, (cr, cg, cb) in enumerate(lit):
            grad.setColorAt(i / (len(lit) - 1), QColor(cr, cg, cb))
        p.fillRect(QRectF(r.left(), r.top(), r.width(), 4), grad)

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
        root.setContentsMargins(16, 16, 16, 0)
        root.setSpacing(12)

        # ── Connection bar ──
        conn_box = styled(QFrame(), role='toolbar')
        conn = QHBoxLayout(conn_box)
        conn.setContentsMargins(14, 10, 14, 10)
        conn.addWidget(styled(QLabel("DMX INTERFACE"), role='section'))
        conn.addSpacing(6)
        self.port_combo = QComboBox()
        self.port_combo.setMinimumWidth(120)
        self.port_combo.setToolTip("COM port of the Enttec DMX USB Pro")
        conn.addWidget(self.port_combo)
        refresh_btn = styled(QPushButton("Refresh"), role='ghost')
        refresh_btn.clicked.connect(self.refresh_ports)
        conn.addWidget(refresh_btn)
        self.connect_btn = QPushButton("Connect")
        self.connect_btn.setCheckable(True)
        self.connect_btn.setMinimumWidth(100)
        self.connect_btn.clicked.connect(self._toggle_connect)
        conn.addWidget(self.connect_btn)
        conn.addSpacing(6)
        self.status_label = styled(QLabel(), role='conn')
        conn.addWidget(self.status_label)
        conn.addStretch()
        add_zone = styled(QPushButton("+  Add Zone"), role='primary')
        add_zone.clicked.connect(self._add_zone)
        conn.addWidget(add_zone)
        root.addWidget(conn_box)
        self._set_status(False)
        self.refresh_ports()

        # ── Grandmaster + show controls ──
        master = styled(QFrame(), role='toolbar')
        ctl = QHBoxLayout(master)
        ctl.setContentsMargins(18, 14, 18, 14)
        ctl.setSpacing(12)
        gm_col = QVBoxLayout()
        gm_col.setSpacing(6)
        gm_col.addWidget(styled(QLabel("GRANDMASTER"), role='section'))
        gm_row = QHBoxLayout()
        self.gm_slider = styled(QSlider(Qt.Orientation.Horizontal), size='big')
        self.gm_slider.setRange(0, 100)
        self.gm_slider.setValue(show.grandmaster)
        self.gm_slider.setMinimumWidth(260)
        self.gm_slider.valueChanged.connect(self._on_grandmaster)
        gm_row.addWidget(self.gm_slider, stretch=1)
        self.gm_label = styled(QLabel(f"{show.grandmaster}%"), role='bigValue')
        self.gm_label.setMinimumWidth(56)
        self.gm_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        gm_row.addWidget(self.gm_label)
        gm_col.addLayout(gm_row)
        ctl.addLayout(gm_col, stretch=1)
        ctl.addSpacing(24)
        start_all = styled(QPushButton("▶  Start All"), role='go', size='big')
        start_all.setToolTip("Start every stopped zone (fades in)")
        start_all.clicked.connect(self._start_all)
        ctl.addWidget(start_all)
        blackout = styled(QPushButton("■  Blackout All"), role='danger', size='big')
        blackout.setToolTip("Instantly cut every zone to black")
        blackout.setMinimumWidth(170)
        blackout.clicked.connect(self._blackout_all)
        ctl.addWidget(blackout)
        root.addWidget(master)

        root.addWidget(styled(QLabel("ZONES"), role='section'))

        # ── Zone cards ──
        self.grid_host = QWidget()
        self.grid = QGridLayout(self.grid_host)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignTop)
        # Right margin keeps the last column clear of the scrollbar; bottom gives breathing room
        self.grid.setContentsMargins(0, 0, 6, 16)
        self.grid.setSpacing(12)
        for col in range(3):
            self.grid.setColumnStretch(col, 1)
        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(self.grid_host)
        root.addWidget(scroll, stretch=1)

        self.empty_label = styled(
            QLabel("No zones yet. Click “+ Add Zone” to create one (e.g. Bar, Red Hallway)."), role='muted')
        self.empty_label.setContentsMargins(4, 12, 4, 12)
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
        # Only starts stopped zones, so like a single start: no confirmation, short fade-in
        self.show_data.start_all(time.monotonic(), START_FADE_SECONDS)

    def _blackout_all(self):
        # Panic button: instant, no confirmation, no fade
        self.show_data.stop_all(time.monotonic(), 0)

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
        else:
            self.connect_btn.setText("Connect")
            self.status_label.setText(text or "● Disconnected")
        set_prop(self.status_label, 'state', 'on' if connected else 'off')
        set_prop(self.connect_btn, 'role', 'ghost' if connected else 'primary')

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
