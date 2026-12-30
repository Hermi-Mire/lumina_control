# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for portable Windows distribution of Lumina Control."""

from pathlib import Path

ROOT = Path(SPECPATH).resolve().parent

EXCLUDED_MODULES = [
    "tkinter",
    "_tkinter",
    "unittest",
    "pydoc",
    "doctest",
    "pytest",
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

# Binaries we never need for a pure QtWidgets tray utility (saves ~30-50 MB)
DROP_BINARY_KEYWORDS = (
    "opengl32sw",
    "qt6network",
    "qt6qml",
    "qt6quick",
    "qt6sql",
    "qt6opengl",
    "qt6pdf",
    "qt6svg",
    "qt6printsupport",
    "qt6multimedia",
    "qt6virtualkeyboard",
    "qt6dbus",
    "d3dcompiler",
    "qt6shadertools",
)

# Keep only Chinese & English Qt translations (if any) and drop unused Qt plugins
DROP_DATA_KEYWORDS = (
    "translations\\",
    "translations/",
    "qml\\",
    "qml/",
    "plugins\\networkinformation",
    "plugins\\tls",
    "plugins\\sqldrivers",
    "plugins\\multimedia",
    "plugins\\iconengines",
    "plugins\\generic",
    "plugins\\platforminputcontexts",
)

a = Analysis(
    [str(ROOT / "packaging" / "entry.py")],
    pathex=[str(ROOT / "src")],
    binaries=[],
    datas=[],
    hiddenimports=[
        "win32api",
        "win32con",
        "win32com",
        "win32com.client",
        "pywintypes",
        "pythoncom",
        "wmi",
        "screen_brightness_control",
        "screen_brightness_control.windows",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDED_MODULES,
    noarchive=False,
)

# Prune unneeded heavy binaries and data files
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

ICO_PATH = ROOT / "packaging" / "lumina_control.ico"

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="LuminaControl",
    icon=str(ICO_PATH) if ICO_PATH.exists() else None,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,  # Windowed GUI; --diagnose re-attaches parent console & writes logs/diagnose_latest.txt
    disable_windowed_traceback=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="LuminaControl",
)
