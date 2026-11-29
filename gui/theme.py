"""App-wide look: dark palette, fonts and one stylesheet.

Widgets opt into styles with a `role` property (buttons, labels, frames) instead of
setting their own colors, so the whole app stays consistent and is tuned here.
Use set_prop() for properties that change at runtime (e.g. a status pill): it only
re-polishes when the value actually changes, which matters on the 50 ms UI timer.
"""
import os
import tempfile

from PyQt6.QtGui import QColor, QFont, QPalette, QPixmap, QPainter, QIcon, QPolygonF, QPen
from PyQt6.QtCore import Qt, QPointF

# ── Tokens ────────────────────────────────────────────────────────────────────
BG = '#121418'          # window
SURFACE = '#1b1e24'     # cards, panels
SURFACE_2 = '#232731'   # inputs, buttons
SURFACE_3 = '#2c313c'   # hover
BORDER = '#2f3440'
TEXT = '#e8eaed'
MUTED = '#8b919c'
ACCENT = '#f5a524'      # warm amber: doesn't compete with the light colors on screen
ACCENT_HOVER = '#ffb940'
GO = '#2fb36a'
GO_HOVER = '#38c776'
DANGER = '#e5484d'
DANGER_HOVER = '#f2555a'
PENDING_BG = '#3a2c0c'
PENDING_TEXT = '#ffd27a'

FONT_FAMILIES = ['Segoe UI', 'Inter', 'DejaVu Sans']

STYLESHEET = f"""
* {{ outline: none; }}
QWidget {{ color: {TEXT}; }}
QMainWindow, QDialog {{ background: {BG}; }}
QToolTip {{ background: {SURFACE_2}; color: {TEXT}; border: 1px solid {BORDER}; padding: 4px 6px; }}

/* ── Tabs ── */
QTabWidget::pane {{ border: none; border-top: 1px solid {BORDER}; background: {BG}; }}
QTabBar {{ qproperty-drawBase: 0; }}
QTabBar::tab {{
    background: transparent; color: {MUTED}; padding: 9px 18px; margin-right: 2px;
    border: none; border-bottom: 2px solid transparent; font-weight: 600;
}}
QTabBar::tab:hover {{ color: {TEXT}; }}
QTabBar::tab:selected {{ color: {TEXT}; border-bottom: 2px solid {ACCENT}; }}

/* ── Buttons ── */
QPushButton {{
    background: {SURFACE_2}; color: {TEXT}; border: 1px solid {BORDER};
    border-radius: 6px; padding: 6px 14px;
}}
QPushButton:hover {{ background: {SURFACE_3}; border-color: #3b4150; }}
QPushButton:pressed {{ background: {BORDER}; }}
QPushButton:disabled {{ color: #5a606b; }}
QPushButton[role="primary"] {{ background: {ACCENT}; color: #1a1306; border: none; font-weight: 700; }}
QPushButton[role="primary"]:hover {{ background: {ACCENT_HOVER}; }}
QPushButton[role="go"] {{ background: {GO}; color: white; border: none; font-weight: 700; }}
QPushButton[role="go"]:hover {{ background: {GO_HOVER}; }}
QPushButton[role="danger"] {{ background: {DANGER}; color: white; border: none; font-weight: 700; }}
QPushButton[role="danger"]:hover {{ background: {DANGER_HOVER}; }}
QPushButton[role="ghost"] {{ background: transparent; border: 1px solid {BORDER}; color: {MUTED}; }}
QPushButton[role="ghost"]:hover {{ color: {TEXT}; background: {SURFACE_2}; }}
QPushButton[role="addSwatch"] {{
    background: transparent; border: 2px dashed #3b4150; border-radius: 8px;
    color: {MUTED}; font-size: 18pt; padding: 0;
}}
QPushButton[role="addSwatch"]:hover {{ border-color: {ACCENT}; color: {ACCENT}; }}
QPushButton[size="big"] {{ font-size: 11pt; padding: 10px 20px; border-radius: 8px; }}

/* ── Inputs ── */
QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit {{
    background: {SURFACE_2}; border: 1px solid {BORDER}; border-radius: 6px;
    padding: 5px 8px; min-height: 18px; selection-background-color: {ACCENT}; selection-color: #1a1306;
}}
QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover, QLineEdit:hover {{ border-color: #3b4150; }}
QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QLineEdit:focus {{ border-color: {ACCENT}; }}
QComboBox {{ padding-right: 24px; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox::down-arrow {{ image: url(@ARROW_DOWN@); width: 10px; height: 10px; }}
QComboBox QAbstractItemView {{
    background: {SURFACE_2}; border: 1px solid {BORDER}; selection-background-color: {SURFACE_3};
    selection-color: {TEXT}; padding: 4px;
}}
QLineEdit:disabled {{ color: {MUTED}; }}

/* ── Sliders ── */
QSlider::groove:horizontal {{ height: 6px; background: {BORDER}; border-radius: 3px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 3px; }}
QSlider::handle:horizontal {{
    background: #f4f4f5; width: 18px; height: 18px; margin: -6px 0; border-radius: 9px;
    border: 2px solid {BG};
}}
QSlider::handle:horizontal:hover {{ background: white; }}
QSlider[size="big"]::groove:horizontal {{ height: 10px; border-radius: 5px; }}
QSlider[size="big"]::sub-page:horizontal {{ border-radius: 5px; }}
QSlider[size="big"]::handle:horizontal {{ width: 24px; height: 24px; margin: -7px 0; border-radius: 12px; }}

/* Checks and radios keep Fusion's drawing (it uses the palette), so the tick marks stay */
QCheckBox, QRadioButton {{ spacing: 8px; }}

QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{
    subcontrol-origin: border; width: 18px; border: none; background: transparent;
}}
QAbstractSpinBox::up-button {{ subcontrol-position: top right; }}
QAbstractSpinBox::down-button {{ subcontrol-position: bottom right; }}
QAbstractSpinBox::up-button:hover, QAbstractSpinBox::down-button:hover {{ background: {SURFACE_3}; }}
QAbstractSpinBox::up-arrow {{ image: url(@ARROW_UP@); width: 8px; height: 8px; }}
QAbstractSpinBox::down-arrow {{ image: url(@ARROW_DOWN@); width: 8px; height: 8px; }}
QAbstractSpinBox {{ padding-right: 20px; }}

/* ── Panels ── */
QGroupBox {{
    background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 12px;
    margin-top: 0; padding: 36px 14px 14px 14px; font-weight: 700; font-size: 11pt;
}}
QGroupBox::title {{
    subcontrol-origin: padding; subcontrol-position: top left; left: 16px; top: 12px;
    color: {TEXT};
}}
QGroupBox QWidget {{ font-weight: normal; font-size: 10pt; }}
QFrame[role="card"] {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 12px; }}
QFrame[role="card"]:hover {{ border-color: #4a505e; }}
QFrame[role="card"] QLabel {{ background: transparent; border: none; }}
QFrame[role="toolbar"] {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 12px; }}
QFrame[role="toolbar"] QLabel {{ background: transparent; }}
QFrame[role="pending"] {{ background: {PENDING_BG}; border: 1px solid #6b4f12; border-radius: 8px; }}
QFrame[role="pending"] QLabel {{ color: {PENDING_TEXT}; background: transparent; }}

QListWidget {{
    background: {SURFACE_2}; border: 1px solid {BORDER}; border-radius: 8px; padding: 4px;
}}
QListWidget::item {{ padding: 6px 8px; margin: 1px 0; border-radius: 6px; border: 1px solid transparent; }}
QListWidget::item:hover {{ background: {SURFACE_3}; }}
QListWidget::item:selected {{ background: #3a2f17; color: {TEXT}; border: 1px solid {ACCENT}; }}

QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {BORDER}; border-radius: 3px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: #4a505e; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {BORDER}; border-radius: 3px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

/* ── Labels ── */
QLabel[role="muted"] {{ color: {MUTED}; }}
QLabel[role="section"] {{ color: {MUTED}; font-size: 8pt; font-weight: 700; letter-spacing: 1px; }}
QLabel[role="cardTitle"] {{ font-size: 13pt; font-weight: 700; }}
QLabel[role="pageTitle"] {{ font-size: 18pt; font-weight: 700; }}
QLabel[role="value"] {{ font-weight: 700; }}
QLabel[role="bigValue"] {{ font-size: 13pt; font-weight: 700; color: {ACCENT}; }}

/* Status pill: state = running | fading | stopped */
QLabel[role="pill"] {{
    border-radius: 9px; padding: 0 10px; min-height: 20px; max-height: 20px;
    font-size: 8pt; font-weight: 700; letter-spacing: 1px;
}}
QLabel[role="pill"][state="running"] {{ background: #173826; color: #4ade80; }}
QLabel[role="pill"][state="fading"] {{ background: #3a2c0c; color: {ACCENT}; }}
QLabel[role="pill"][state="stopped"] {{ background: {SURFACE_3}; color: {MUTED}; }}

/* Connection status */
QLabel[role="conn"][state="on"] {{ color: #4ade80; font-weight: 700; }}
QLabel[role="conn"][state="off"] {{ color: #f87171; font-weight: 700; }}
"""


def apply(app):
    """Style the whole QApplication. Call once, before any window is built."""
    app.setStyle('Fusion')
    font = QFont()
    font.setFamilies(FONT_FAMILIES)
    font.setPointSize(10)
    app.setFont(font)

    pal = QPalette()
    for role, color in (
            (QPalette.ColorRole.Window, BG), (QPalette.ColorRole.WindowText, TEXT),
            (QPalette.ColorRole.Base, SURFACE_2), (QPalette.ColorRole.AlternateBase, SURFACE),
            (QPalette.ColorRole.Text, TEXT), (QPalette.ColorRole.Button, SURFACE_2),
            (QPalette.ColorRole.ButtonText, TEXT), (QPalette.ColorRole.Highlight, ACCENT),
            (QPalette.ColorRole.HighlightedText, '#1a1306'), (QPalette.ColorRole.ToolTipBase, SURFACE_2),
            (QPalette.ColorRole.ToolTipText, TEXT), (QPalette.ColorRole.PlaceholderText, MUTED),
            (QPalette.ColorRole.Link, ACCENT)):
        pal.setColor(role, QColor(color))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText, QPalette.ColorRole.WindowText):
        pal.setColor(QPalette.ColorGroup.Disabled, role, QColor('#5a606b'))
    app.setPalette(pal)
    up, down = _arrow_images()
    app.setStyleSheet(STYLESHEET.replace('@ARROW_UP@', up).replace('@ARROW_DOWN@', down))


def _arrow_images():
    """Small chevron PNGs for combo boxes and spin boxes (stylesheets need image files)."""
    folder = os.path.join(tempfile.gettempdir(), 'lightshow-theme')
    os.makedirs(folder, exist_ok=True)
    paths = []
    for name, pts in (('up', [(3, 11), (8, 6), (13, 11)]), ('down', [(3, 6), (8, 11), (13, 6)])):
        path = os.path.join(folder, f'arrow-{name}.png')
        pm = QPixmap(16, 16)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(QColor(MUTED), 2)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.drawPolyline(QPolygonF([QPointF(x, y) for x, y in pts]))
        p.end()
        pm.save(path, 'PNG')
        paths.append(path.replace('\\', '/'))
    return paths


def set_prop(widget, name, value):
    """Set a style property and re-polish, but only when it changed."""
    if widget.property(name) == value:
        return
    widget.setProperty(name, value)
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()


def styled(widget, **props):
    """Set style properties at construction time (before the widget is polished)."""
    for k, v in props.items():
        widget.setProperty(k, v)
    return widget


_dot_icons = {}


def dot_icon(color):
    """A small filled circle icon (for zone tabs)."""
    if color not in _dot_icons:
        pm = QPixmap(20, 20)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(color))
        p.drawEllipse(5, 5, 10, 10)
        p.end()
        _dot_icons[color] = QIcon(pm)
    return _dot_icons[color]
