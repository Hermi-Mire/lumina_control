# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for native macOS menu-bar application bundle (LuminaControl.app)."""

from pathlib import Path
import sys

ROOT = Path(SPECPATH).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
from lumina_control import __version__  # noqa: E402

EXCLUDED_MODULES = [
    "tkinter",
    "_tkinter",
    "unittest",
    "pydoc",
    "doctest",
    "pytest",
    "win32api",
    "win32con",
    "win32com",
    "pywintypes",
    "pythoncom",
    "wmi",
    "screen_brightness_control",
    "PySide6.QtNetwork",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtQuickWidgets",
    "PySide6.QtSql",
    "PySide6.QtOpenGL",
    "PySide6.QtOpenGLWidgets",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtPrintSupport",
    "PySide6.QtSvg",
    "PySide6.QtSvgWidgets",
    "PySide6.QtXml",
    "PySide6.QtDBus",
    "PySide6.QtTest",
    "PySide6.QtWebSockets",
    "PySide6.QtHelp",
    "PySide6.QtDesigner",
    "PySide6.QtUiTools",
    "PySide6.QtConcurrent",
]

DROP_BINARY_KEYWORDS = (
    "qtnetwork",
    "qtqml",
    "qtquick",
    "qtsql",
    "qtopengl",
    "qtpdf",
    "qtsvg",
    "qtprintsupport",
    "qtmultimedia",
    "qtvirtualkeyboard",
    "qtdbus",
    "qtshadertools",
)

DROP_DATA_KEYWORDS = (
    "translations/",
    "qml/",
    "plugins/networkinformation",
    "plugins/tls",
    "plugins/sqldrivers",
    "plugins/multimedia",
    "plugins/iconengines",
    "plugins/generic",
    "plugins/platforminputcontexts",
)

a = Analysis(
    [str(ROOT / "packaging" / "entry.py")],
    pathex=[str(ROOT / "src")],
    binaries=[],
    datas=[],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDED_MODULES,
    noarchive=False,
)

a.binaries = [
    entry
    for entry in a.binaries
    if not any(kw in entry[0].lower() for kw in DROP_BINARY_KEYWORDS)
]
a.datas = [
    entry
    for entry in a.datas
    if not any(kw in entry[0].lower() for kw in DROP_DATA_KEYWORDS)
]

pyz = PYZ(a.pure)

ICNS_PATH = ROOT / "packaging" / "lumina_control.icns"

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="LuminaControl",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="LuminaControl",
)

app = BUNDLE(
    coll,
    name="LuminaControl.app",
    icon=str(ICNS_PATH) if ICNS_PATH.exists() else None,
    bundle_identifier="io.lumina.control",
    info_plist={
        "CFBundleName": "Lumina Control",
        "CFBundleDisplayName": "Lumina Control",
        "CFBundleShortVersionString": __version__,
        "CFBundleVersion": __version__,
        "NSHighResolutionCapable": True,
        "LSUIElement": True,  # Menu-bar utility: stay cleanly in top bar without cluttering Dock
        "NSPrincipalClass": "NSApplication",
    },
)
