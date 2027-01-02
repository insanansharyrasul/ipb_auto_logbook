# PyInstaller spec: builds the GUI as a onedir bundle.
#
# Run: pyinstaller ipb_auto_logbook.spec
#
# No Chromium is bundled: the app drives the user's system Edge/Chrome, or a
# Chromium from `playwright install chromium` (see LogbookAutomator._launch_browser).
# Only Playwright's own driver is collected.

import sys

from PyInstaller.utils.hooks import collect_all

datas, binaries, hiddenimports = collect_all("playwright")
datas += [("src/gui/qml", "src/gui/qml")]
hiddenimports += ["PyQt6.QtQml", "PyQt6.QtQuick", "PyQt6.QtSvg"]

a = Analysis(
    ["gui_app.py"],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["pandas", "numpy", "tkinter"],
)

if sys.platform == "linux":
    # System graphics drivers can require newer C++ symbols than the build host provides.
    a.binaries = [entry for entry in a.binaries if entry[0] != "libstdc++.so.6"]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="IPB-Auto-Logbook",
    console=False,  # GUI app; logs show in the window
    icon=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    name="IPB-Auto-Logbook",
)
