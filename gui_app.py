"""IPB Auto Logbook Desktop GUI (PyQt6 + QtQuick/QML).

Launch with:  python gui_app.py
"""

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")

from PyQt6.QtCore import QFileSystemWatcher, QTimer, QUrl
from PyQt6.QtQml import QQmlApplicationEngine, qmlRegisterSingletonInstance
from PyQt6.QtWidgets import QApplication

from src.gui.controller import AppController

APP_VERSION = "3.7.0"  # QML reads it as Qt.application.version

# PyInstaller points __file__ into the bundle, where the spec copies src/gui/qml.
MAIN_QML = Path(__file__).resolve().parent / "src" / "gui" / "qml" / "Main.qml"


def _enable_qml_hot_reload(
    app: QApplication, engine: QQmlApplicationEngine, qml_dir: Path
) -> QFileSystemWatcher:
    """Watch QML/JS files and hot-reload the window in --preview mode."""
    watcher = QFileSystemWatcher(app)

    def _watch_files() -> None:
        files = [
            str(p)
            for p in qml_dir.rglob("*")
            if p.is_file() and p.suffix.lower() in {".qml", ".js"}
        ]
        if files:
            watcher.addPaths(files)

    _watch_files()
    debounce = QTimer(app)
    debounce.setSingleShot(True)
    debounce.setInterval(120)

    def _reload() -> None:
        _watch_files()
        old_roots = list(engine.rootObjects())
        old_win = old_roots[-1] if old_roots else None
        tab = old_win.property("currentTab") if old_win is not None else 0
        geom = (
            (
                old_win.property("x"),
                old_win.property("y"),
                old_win.property("width"),
                old_win.property("height"),
            )
            if old_win is not None
            else None
        )

        engine.clearComponentCache()
        engine.load(QUrl.fromLocalFile(str(MAIN_QML)))
        roots = engine.rootObjects()
        if len(roots) <= len(old_roots):
            return

        new_win = roots[-1]
        new_win.setProperty("currentTab", tab if tab is not None else 0)
        if geom is not None:
            x, y, w, h = geom
            new_win.setProperty("x", x)
            new_win.setProperty("y", y)
            new_win.setProperty("width", w)
            new_win.setProperty("height", h)

        for obj in old_roots:
            obj.close()
            obj.deleteLater()

    watcher.fileChanged.connect(lambda _path: debounce.start())
    debounce.timeout.connect(_reload)
    return watcher


def main() -> None:
    preview = "--preview" in sys.argv
    qt_args = [arg for arg in sys.argv if arg != "--preview"]

    app = QApplication(qt_args)
    app.setApplicationName("IPB Auto Logbook")
    app.setApplicationVersion(APP_VERSION)

    controller = AppController()
    if preview:
        controller.load_preview_data()
    else:
        controller.load_settings()
        controller.check_for_updates(APP_VERSION)
        controller.warm_up_portal()

    qmlRegisterSingletonInstance("App", 1, 0, "Controller", controller)
    engine = QQmlApplicationEngine()
    engine.load(QUrl.fromLocalFile(str(MAIN_QML)))

    if not engine.rootObjects():
        sys.exit(1)

    if preview:
        _enable_qml_hot_reload(app, engine, MAIN_QML.parent)

    app.aboutToQuit.connect(controller.shutdown)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
