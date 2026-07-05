"""Application entry point.

Run with::

    python -m chmt.main

(or via the convenience ``run.py`` at the project root).
"""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from .gui.main_window import MainWindow
from .library import Library


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("CHM-T36 Converter")
    library = Library.load()
    window = MainWindow(library)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
