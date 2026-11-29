"""One zone's page: its lights and addresses, its look, timing and dimmer.

Edits to the look go into a draft. While the zone is stopped the draft is
saved straight away (nothing visible changes). While it's running the draft
waits as "pending" until Apply, which confirms and offers cut or fade.
"""
import time

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QPushButton, QLabel, QListWidget,
    QComboBox, QGroupBox, QCheckBox, QSpinBox, QSlider, QMessageBox, QInputDialog,
    QDialog, QFrame,
)
from PyQt6.QtCore import Qt, pyqtSignal

from core.fixtures import DEFAULT_FIXTURE_TYPE
from core.show import START_FADE_SECONDS
from core.renderers import MODES, HOLIDAY_PRESETS
from gui.dashboard import DotsWidget, level_text, show_status, live_colors
from gui.theme import styled, set_prop
from gui.widgets import (
    SwatchRow, ColorSwatch, ChannelSwatch, FixtureDialog, BulkAddDialog, TransitionDialog,
)


class ZonePage(QWidget):
    zonesChanged = pyqtSignal()   # zone renamed/deleted or lights moved to another zone

    def __init__(self, show, zone, request_save, parent=None):
        super().__init__(parent)
        self.show_data = show
        self.zone = zone
        self._request_save = request_save
        self.draft = zone.settings.copy()
        self._loading = False

        root = QHBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(16)
        root.addWidget(self._build_lights_panel(), stretch=2)
        right = QVBoxLayout()
        right.setSpacing(12)
        right.addWidget(self._build_header())
        right.addWidget(self._build_pending_bar())
        right.addWidget(self._build_look_panel())
        right.addStretch()
        root.addLayout(right, stretch=3)

        self._load_draft_into_widgets()
        self.refresh_lights()
        self.tick()

    # ── Header: name, status, start/stop, dimmer ──────────────────────────────

    def _build_header(self):
        box = QFrame()
        layout = QVBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)

        layout.setSpacing(10)

        top = QHBoxLayout()
        top.setSpacing(12)
        self.title = styled(QLabel(), role='pageTitle')
        top.addWidget(self.title)
        self.status = styled(QLabel(), role='pill')
        top.addWidget(self.status, alignment=Qt.AlignmentFlag.AlignVCenter)
        top.addStretch()
        rename_btn = styled(QPushButton("Rename"), role='ghost')
        rename_btn.clicked.connect(self._rename)
        top.addWidget(rename_btn)
        delete_btn = styled(QPushButton("Delete Zone"), role='ghost')
        delete_btn.clicked.connect(self._delete)
        top.addWidget(delete_btn)
        layout.addLayout(top)

        self.dots = DotsWidget()
        layout.addWidget(self.dots)

        ctl = QHBoxLayout()
        self.start_btn = styled(QPushButton(), size='big')
        self.start_btn.setFixedHeight(46)
        self.start_btn.setMinimumWidth(160)
        self.start_btn.clicked.connect(self._start_stop)
        ctl.addWidget(self.start_btn)
        ctl.addSpacing(20)
        ctl.addWidget(styled(QLabel("ZONE DIMMER"), role='section'))
        self.dimmer = styled(QSlider(Qt.Orientation.Horizontal), size='big')
        self.dimmer.setRange(0, 100)
        self.dimmer.setValue(self.zone.dimmer)
        self.dimmer.valueChanged.connect(self._on_dimmer)
        ctl.addWidget(self.dimmer, stretch=1)
        self.level_label = styled(QLabel(), role='value')
        self.level_label.setMinimumWidth(90)
        self.level_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        ctl.addWidget(self.level_label)
        layout.addLayout(ctl)
        return box

    def _on_dimmer(self, value):
        # Zone dimmer is the one control that changes live without confirmation
        self.show_data.set_zone_dimmer(self.zone, value)
        self._request_save()
        self.level_label.setText(level_text(self.show_data, self.zone))

    def _start_stop(self):
        now = time.monotonic()
        if self.zone.running:
            fade = TransitionDialog.ask(self, "Stop Zone", f"Stop '{self.zone.name}' and black it out?")
            if fade is not None:
                self.show_data.stop_zone(self.zone, now, fade)
        else:
            # Starting from dark needs no confirmation: always a short fade-in
            if self.draft != self.zone.settings:
                self.show_data.apply_settings(self.zone, self.draft, now)  # zone is stopped: just saves
            self.show_data.start_zone(self.zone, now, START_FADE_SECONDS)
        self.tick()

    def _rename(self):
        name, ok = QInputDialog.getText(self, "Rename Zone", "New name:", text=self.zone.name)
        if not ok:
            return
        try:
            self.show_data.rename_zone(self.zone, name)
        except ValueError as e:
            QMessageBox.warning(self, "Can't Rename", str(e))
            return
        self.zonesChanged.emit()

    def _delete(self):
        n = len(self.zone.fixtures)
        msg = f"Delete zone '{self.zone.name}' and its {n} light group(s)?"
        if self.zone.running:
            msg += "\n\nIt's running: its lights will go dark immediately."
        if QMessageBox.question(self, "Delete Zone", msg) != QMessageBox.StandardButton.Yes:
            return
        self.show_data.remove_zone(self.zone)
        self.zonesChanged.emit()

    # ── Pending changes bar ───────────────────────────────────────────────────

    def _build_pending_bar(self):
        self.pending_bar = styled(QFrame(), role='pending')
        layout = QHBoxLayout(self.pending_bar)
        layout.setContentsMargins(12, 8, 8, 8)
        layout.addWidget(QLabel("⚠  Changes not applied yet. The lights still show the old look."))
        layout.addStretch()
        discard = styled(QPushButton("Discard"), role='ghost')
        discard.clicked.connect(self._discard)
        layout.addWidget(discard)
        apply_btn = styled(QPushButton("Apply…"), role='primary')
        apply_btn.clicked.connect(self._apply)
        layout.addWidget(apply_btn)
        self.pending_bar.hide()
        return self.pending_bar

    def _draft_changed(self):
        if self._loading:
            return
        if not self.zone.running and not self.zone.fading:
            # Nothing on the lights changes, so save without asking
            self.show_data.apply_settings(self.zone, self.draft, time.monotonic())
        self._update_pending_bar()

    def _update_pending_bar(self):
        self.pending_bar.setVisible(self.draft != self.zone.settings)

    def _apply(self):
        now = time.monotonic()
        if self.zone.running:
            fade = TransitionDialog.ask(
                self, "Apply Changes",
                f"Apply your changes to '{self.zone.name}' while it's running?")
            if fade is None:
                return
        else:
            fade = 0
        self.show_data.apply_settings(self.zone, self.draft, now, fade)
        self._update_pending_bar()

    def _discard(self):
        self.draft = self.zone.settings.copy()
        self._load_draft_into_widgets()
        self._update_pending_bar()

    # ── Look: mode, colors, timing, speed, presets ────────────────────────────

    def _build_look_panel(self):
        group = QGroupBox("Look")
        layout = QVBoxLayout(group)

        mode_row = QHBoxLayout()
        mode_row.addWidget(QLabel("Mode:"))
        self.mode_combo = QComboBox()
        for key, (label, *_rest) in MODES.items():
            self.mode_combo.addItem(label, key)
        self.mode_combo.currentIndexChanged.connect(self._on_mode)
        mode_row.addWidget(self.mode_combo)
        mode_row.addStretch()
        layout.addLayout(mode_row)

        # Colors
        self.colors_box = QWidget()
        cl = QVBoxLayout(self.colors_box)
        cl.setContentsMargins(0, 0, 0, 0)
        self.colors_hint = styled(QLabel(), role='muted')
        cl.addWidget(self.colors_hint)
        swatch_outer = QHBoxLayout()
        self.swatch_row = SwatchRow()
        self.swatch_row.changed.connect(self._on_colors)
        swatch_outer.addWidget(self.swatch_row)
        add_btn = styled(QPushButton("+"), role='addSwatch')
        add_btn.setFixedSize(52, 52)
        add_btn.setToolTip("Add a color")
        add_btn.clicked.connect(lambda: self.swatch_row.add_swatch(ColorSwatch()))
        swatch_outer.addWidget(add_btn, alignment=Qt.AlignmentFlag.AlignBottom)
        swatch_outer.addStretch()
        cl.addLayout(swatch_outer)
        led_row = QHBoxLayout()
        led_row.addWidget(styled(QLabel("Add LED channel:"), role='muted'))
        for ch in ('W', 'A', 'UV'):
            btn = QPushButton(ch)
            btn.setFixedWidth(46)
            btn.clicked.connect(lambda _=False, c=ch: self.swatch_row.add_swatch(ChannelSwatch(c)))
            led_row.addWidget(btn)
        led_row.addStretch()
        cl.addLayout(led_row)
        layout.addWidget(self.colors_box)

        # Timing (color cycle)
        self.timing_box = QWidget()
        tl = QHBoxLayout(self.timing_box)
        tl.setContentsMargins(0, 0, 0, 0)
        self.chase_check = QCheckBox("Chase (each light offset by one color)")
        self.chase_check.toggled.connect(self._on_timing)
        tl.addWidget(self.chase_check)
        tl.addSpacing(16)
        tl.addWidget(QLabel("Fade:"))
        self.fade_spin = QSpinBox()
        self.fade_spin.setRange(0, 600)
        self.fade_spin.setSuffix(" s")
        self.fade_spin.setFixedWidth(84)
        self.fade_spin.valueChanged.connect(self._on_timing)
        tl.addWidget(self.fade_spin)
        tl.addWidget(QLabel("Hold:"))
        self.hold_spin = QSpinBox()
        self.hold_spin.setRange(0, 600)
        self.hold_spin.setSuffix(" s")
        self.hold_spin.setFixedWidth(84)
        self.hold_spin.valueChanged.connect(self._on_timing)
        tl.addWidget(self.hold_spin)
        tl.addStretch()
        layout.addWidget(self.timing_box)

        # Speed (rainbow / strobe / police)
        self.speed_box = QWidget()
        sl = QHBoxLayout(self.speed_box)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.addWidget(QLabel("Speed:"))
        self.speed_slider = QSlider(Qt.Orientation.Horizontal)
        self.speed_slider.setRange(1, 20)
        self.speed_slider.valueChanged.connect(self._on_speed)
        sl.addWidget(self.speed_slider)
        self.speed_label = QLabel()
        self.speed_label.setFixedWidth(24)
        sl.addWidget(self.speed_label)
        layout.addWidget(self.speed_box)

        # Holiday presets (fill the draft; still need Apply on a running zone)
        layout.addSpacing(4)
        layout.addWidget(styled(QLabel("PRESETS"), role='section'))
        presets = QGridLayout()
        presets.setSpacing(8)
        for i, (name, settings) in enumerate(HOLIDAY_PRESETS):
            btn = QPushButton(name)
            btn.clicked.connect(lambda _=False, s=settings: self._load_preset(s))
            presets.addWidget(btn, i // 4, i % 4)
        layout.addLayout(presets)
        return group

    def _load_draft_into_widgets(self):
        self._loading = True
        d = self.draft
        self.mode_combo.setCurrentIndex(self.mode_combo.findData(d.mode))
        self.swatch_row.set_colors(d.colors)
        self.chase_check.setChecked(d.chase)
        self.fade_spin.setValue(int(d.fade))
        self.hold_spin.setValue(int(d.hold))
        self.speed_slider.setValue(d.speed)
        self.speed_label.setText(str(d.speed))
        self._loading = False
        self._update_mode_visibility()

    def _update_mode_visibility(self):
        _label, uses_colors, uses_timing, uses_speed = MODES[self.draft.mode]
        self.colors_box.setVisible(uses_colors)
        self.timing_box.setVisible(uses_timing)
        self.speed_box.setVisible(uses_speed)
        self.colors_hint.setText("Colors (drag to reorder):" if self.draft.mode == 'cycle'
                                 else "Flash color (first swatch is used):")

    def _on_mode(self):
        if self._loading:
            return
        self.draft.mode = self.mode_combo.currentData()
        self._update_mode_visibility()
        self._draft_changed()

    def _on_colors(self):
        if self._loading:
            return
        self.draft.colors = [tuple(c) for c in self.swatch_row.colors()]
        self._draft_changed()

    def _on_timing(self):
        if self._loading:
            return
        self.draft.chase = self.chase_check.isChecked()
        self.draft.fade = float(self.fade_spin.value())
        self.draft.hold = float(self.hold_spin.value())
        self._draft_changed()

    def _on_speed(self, value):
        self.speed_label.setText(str(value))
        if self._loading:
            return
        self.draft.speed = value
        self._draft_changed()

    def _load_preset(self, settings):
        speed = self.draft.speed
        self.draft = settings.copy()
        self.draft.speed = speed
        self._load_draft_into_widgets()
        self._draft_changed()

    # ── Lights ────────────────────────────────────────────────────────────────

    def _build_lights_panel(self):
        group = QGroupBox("Lights in this zone")
        layout = QVBoxLayout(group)
        layout.setSpacing(8)
        hint = styled(QLabel("Each entry is one DMX address. Physical lights set to the same "
                             "address act as one."), role='muted')
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.light_list = QListWidget()
        self.light_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.light_list.itemDoubleClicked.connect(lambda _i: self._edit_light())
        layout.addWidget(self.light_list)
        rows = (
            (("+  Add Light", self._add_light, 'primary'), ("+  Add Multiple…", self._add_multiple, None)),
            (("Edit", self._edit_light, None), ("Move to Zone…", self._move_light, None),
             ("Remove", self._remove_light, None)),
        )
        for row in rows:
            line = QHBoxLayout()
            for label, fn, role in row:
                btn = QPushButton(label)
                if role:
                    styled(btn, role=role)
                btn.clicked.connect(fn)
                line.addWidget(btn)
            layout.addLayout(line)
        return group

    def refresh_lights(self):
        row = self.light_list.currentRow()
        self.light_list.clear()
        for f in self.zone.fixtures:
            model = f.type_label.replace('Rockville ', '')
            self.light_list.addItem(f"{f.name}   ·   ch {f.start_address}–{f.end_address}   ·   {model}")
            self.light_list.item(self.light_list.count() - 1).setToolTip(f.type_label)
        if 0 <= row < self.light_list.count():
            self.light_list.setCurrentRow(row)

    def _default_type(self):
        all_fixtures = self.zone.fixtures or self.show_data.all_fixtures()
        return all_fixtures[-1].fixture_type if all_fixtures else DEFAULT_FIXTURE_TYPE

    def _selected(self):
        row = self.light_list.currentRow()
        if row < 0 or row >= len(self.zone.fixtures):
            QMessageBox.warning(self, "Nothing Selected", "Click a light in the list first.")
            return None
        return self.zone.fixtures[row]

    def _add_light(self):
        ftype = self._default_type()
        suggested = self.show_data.next_start_address(ftype)
        if suggested is None:
            QMessageBox.critical(self, "Error", "No DMX addresses left (universe max 512 channels).")
            return
        dlg = FixtureDialog(
            "Add Light",
            lambda name, addr, t: self.show_data.add_fixture(self.zone, name, addr, t),
            address=suggested, fixture_type=ftype, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.refresh_lights()
            self.light_list.setCurrentRow(self.light_list.count() - 1)

    def _add_multiple(self):
        dlg = BulkAddDialog(
            lambda names, first, step, t: self.show_data.add_fixtures(self.zone, names, first, step, t),
            self.show_data.next_start_address, fixture_type=self._default_type(), parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.refresh_lights()
            self.light_list.setCurrentRow(self.light_list.count() - 1)

    def _edit_light(self):
        fixture = self._selected()
        if fixture is None:
            return
        dlg = FixtureDialog(
            f"Edit Light: {fixture.name}",
            lambda name, addr, t: self.show_data.update_fixture(fixture, name, addr, t),
            name=fixture.name, address=fixture.start_address,
            fixture_type=fixture.fixture_type, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.refresh_lights()

    def _move_light(self):
        fixture = self._selected()
        if fixture is None:
            return
        others = [z for z in self.show_data.zones if z is not self.zone]
        if not others:
            QMessageBox.information(self, "Move to Zone", "There are no other zones yet.")
            return
        name, ok = QInputDialog.getItem(self, "Move to Zone", f"Move '{fixture.name}' to:",
                                        [z.name for z in others], 0, False)
        if ok:
            self.show_data.move_fixture(fixture, next(z for z in others if z.name == name))
            self.refresh_lights()
            self.zonesChanged.emit()

    def _remove_light(self):
        fixture = self._selected()
        if fixture is None:
            return
        if QMessageBox.question(self, "Remove Light", f"Remove '{fixture.name}'?") \
                == QMessageBox.StandardButton.Yes:
            self.show_data.remove_fixture(fixture)
            self.refresh_lights()

    # ── Live refresh (timer) ──────────────────────────────────────────────────

    def tick(self):
        z = self.zone
        if self.title.text() != z.name:
            self.title.setText(z.name)
        show_status(self.status, z)
        text = "■  Stop Zone" if z.running else "▶  Start Zone"
        if self.start_btn.text() != text:
            self.start_btn.setText(text)
        set_prop(self.start_btn, 'role', 'danger' if z.running else 'go')
        if self.dimmer.value() != z.dimmer and not self.dimmer.isSliderDown():
            self.dimmer.blockSignals(True)
            self.dimmer.setValue(z.dimmer)
            self.dimmer.blockSignals(False)
        self.level_label.setText(level_text(self.show_data, z))
        n = len(z.fixtures)
        self.dots.set_colors(live_colors(z))
        if self.light_list.count() != n:
            self.refresh_lights()
        self._update_pending_bar()
