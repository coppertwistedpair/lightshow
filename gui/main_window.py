from PyQt6.QtWidgets import QMainWindow, QTabWidget, QMessageBox
from PyQt6.QtCore import QTimer

from gui.dashboard import Dashboard
from gui.zone_page import ZonePage
from gui import theme


class MainWindow(QMainWindow):
    """Tabs: 'Main' dashboard first, then one tab per zone."""

    def __init__(self, show, dmx, engine):
        super().__init__()
        self.show_data = show
        self.dmx = dmx
        self.engine = engine
        self._pages = {}  # zone id -> ZonePage (kept so unapplied edits survive tab rebuilds)

        self.setWindowTitle("Lightshow")
        self.setMinimumSize(1000, 640)

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.setCentralWidget(self.tabs)
        self.dashboard = Dashboard(show, dmx, self.request_save)
        self.dashboard.zoneOpened.connect(self.open_zone)
        self.dashboard.zonesChanged.connect(self.sync_tabs)
        self.tabs.addTab(self.dashboard, "Main")
        self.sync_tabs()

        # Dimmer/grandmaster drags fire many times; save once they settle
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(500)
        self._save_timer.timeout.connect(self.show_data.save)

        # Live previews and status
        self._ui_timer = QTimer(self)
        self._ui_timer.timeout.connect(self._tick)
        self._ui_timer.start(50)

        if show.load_warning:
            QTimer.singleShot(0, lambda: QMessageBox.warning(self, "Show File", show.load_warning))

    def request_save(self):
        self._save_timer.start()

    def sync_tabs(self):
        """Make the zone tabs match the show's zones (after add/rename/delete)."""
        current = self.tabs.currentWidget()
        zones = self.show_data.zones
        live_ids = {z.id for z in zones}
        for zone_id in [i for i in self._pages if i not in live_ids]:
            page = self._pages.pop(zone_id)
            page.deleteLater()
        while self.tabs.count() > 1:
            self.tabs.removeTab(1)
        for zone in zones:
            page = self._pages.get(zone.id)
            if page is None:
                page = ZonePage(self.show_data, zone, self.request_save)
                page.zonesChanged.connect(self.sync_tabs)
                self._pages[zone.id] = page
            page.refresh_lights()
            self.tabs.addTab(page, zone.name)
        idx = self.tabs.indexOf(current) if current is not None else -1
        self.tabs.setCurrentIndex(idx if idx >= 0 else 0)
        self.dashboard.rebuild_cards()

    def open_zone(self, zone):
        self.sync_tabs()
        page = self._pages.get(zone.id)
        if page is not None:
            self.tabs.setCurrentWidget(page)

    def _tick(self):
        page = self.tabs.currentWidget()
        if page is self.dashboard:
            self.dashboard.tick()
        else:
            page.tick()
            self.dashboard._check_connection()
        for i, zone in enumerate(self.show_data.zones, start=1):
            if self.tabs.tabText(i) != zone.name:
                self.tabs.setTabText(i, zone.name)
            # Green dot = running, gray = stopped
            state = zone.running
            if self.tabs.tabBar().tabData(i) != state:
                self.tabs.tabBar().setTabData(i, state)
                self.tabs.setTabIcon(i, theme.dot_icon(theme.GO if state else '#4a505e'))

    def closeEvent(self, event):
        running = [z.name for z in self.show_data.zones if z.running]
        if running and QMessageBox.question(
                self, "Quit Lightshow",
                f"{len(running)} zone(s) are running. Quitting blacks out all lights. Quit?"
        ) != QMessageBox.StandardButton.Yes:
            event.ignore()
            return
        self._ui_timer.stop()
        self._save_timer.stop()
        self.show_data.save()
        self.engine.stop()
        self.dmx.disconnect()  # sends a blackout frame before closing the port
        event.accept()
