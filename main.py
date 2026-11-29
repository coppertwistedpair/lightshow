import sys
import os
from PyQt6.QtWidgets import QApplication

from core.dmx_output import DMXOutput
from core.engine import Engine
from core.show import Show
from gui.main_window import MainWindow
from gui import theme

if getattr(sys, 'frozen', False):
    # Packaged .exe: keep config.json next to the exe, not in the temp unpack folder
    PROJECT_DIR = os.path.dirname(sys.executable)
else:
    PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(PROJECT_DIR, 'config.json')


def setup_app(app):
    theme.apply(app)


def main():
    app = QApplication(sys.argv)
    setup_app(app)

    dmx = DMXOutput()
    show = Show(CONFIG_PATH)
    engine = Engine(show, dmx)
    engine.start()

    window = MainWindow(show, dmx, engine)
    window.show()

    sys.exit(app.exec())


if __name__ == '__main__':
    main()
