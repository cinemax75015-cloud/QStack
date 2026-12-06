# -*- mode: python ; coding: utf-8 -*-
"""
QStack v1.2 — Configuration PyInstaller multi-plateforme (Windows, macOS, Linux)

Usage :
    pyinstaller --clean --noconfirm qstack.spec

Variable d'environnement optionnelle :
    QSTACK_ONEFILE=1   -> génère un binaire autonome unique (démarrage un peu plus lent)
    (Par défaut : mode dossier --onedir / .app macOS pour un démarrage quasi instantané en régie.)
"""

import os
import sys
from pathlib import Path

block_cipher = None

ROOT = Path(SPECPATH).resolve()
IS_WINDOWS = (sys.platform == "win32")
IS_MACOS = (sys.platform == "darwin")
IS_LINUX = sys.platform.startswith("linux")
ONEFILE = os.environ.get("QSTACK_ONEFILE", "0").strip().lower() in ("1", "true", "yes")

# ------------------------------------------------------------------------------
# 1. RESSOURCES EMBARQUÉES (DATA FILES)
# ------------------------------------------------------------------------------
datas = []

logo_png = ROOT / "qstack_logo.png"
if logo_png.is_file():
    datas.append((str(logo_png), "."))

readme_md = ROOT / "README.md"
if readme_md.is_file():
    datas.append((str(readme_md), "."))

companion_dir = ROOT / "Extras" / "Companion"
if companion_dir.is_dir():
    for entry in sorted(companion_dir.iterdir()):
        if entry.is_file() and not entry.name.startswith("."):
            datas.append((str(entry), os.path.join("Extras", "Companion")))

# ------------------------------------------------------------------------------
# 2. IMPORTS CACHÉS (PyOpenGL, PyQt6 Multimédia/OpenGL, python-osc)
# ------------------------------------------------------------------------------
hiddenimports = [
    "PyQt6.QtCore",
    "PyQt6.QtGui",
    "PyQt6.QtWidgets",
    "PyQt6.QtMultimedia",
    "PyQt6.QtMultimediaWidgets",
    "PyQt6.QtOpenGL",
    "PyQt6.QtOpenGLWidgets",
    "PyQt6.QtNetwork",
    "OpenGL",
    "OpenGL.GL",
    "OpenGL.arrays",
    "OpenGL.arrays.numpymodule",
    "OpenGL.arrays.ctypesarrays",
    "OpenGL.arrays.ctypesparameters",
    "OpenGL.arrays.ctypespointers",
    "OpenGL.arrays.lists",
    "OpenGL.arrays.numbers",
    "OpenGL.arrays.strings",
    "OpenGL.arrays.vbo",
    "pythonosc",
    "pythonosc.dispatcher",
    "pythonosc.osc_server",
    "pythonosc.udp_client",
    "numpy",
]

if IS_WINDOWS:
    hiddenimports += ["OpenGL.platform.win32"]
elif IS_MACOS:
    hiddenimports += ["OpenGL.platform.darwin"]
elif IS_LINUX:
    hiddenimports += ["OpenGL.platform.glx", "OpenGL.platform.egl"]

# ------------------------------------------------------------------------------
# 3. MODULES INUTILES EXCLUS (ARCHIVES COMPACTES)
# ------------------------------------------------------------------------------
excludes = [
    "tkinter",
    "_tkinter",
    "turtle",
    "matplotlib",
    "scipy",
    "pandas",
    "cv2",
    "PIL",
    "IPython",
    "jupyter",
    "notebook",
    "pytest",
    "unittest",
    "doctest",
    "pydoc",
    "setuptools",
    "pkg_resources",
    "wheel",
    "distutils",
    "sqlite3",
    "PyQt6.QtWebEngineCore",
    "PyQt6.QtWebEngineWidgets",
    "PyQt6.QtWebChannel",
    "PyQt6.Qt3DCore",
    "PyQt6.Qt3DRender",
    "PyQt6.Qt3DInput",
    "PyQt6.Qt3DLogic",
    "PyQt6.Qt3DExtras",
    "PyQt6.QtQuick",
    "PyQt6.QtQuickWidgets",
    "PyQt6.QtQml",
    "PyQt6.QtSql",
    "PyQt6.QtBluetooth",
    "PyQt6.QtNfc",
    "PyQt6.QtPositioning",
    "PyQt6.QtSensors",
    "PyQt6.QtSerialPort",
    "PyQt6.QtTextToSpeech",
    "PyQt6.QtCharts",
    "PyQt6.QtDataVisualization",
    "PyQt6.QtRemoteObjects",
    "PyQt6.QtTest",
]

# ------------------------------------------------------------------------------
# 4. ICÔNE SELON LA PLATEFORME
# ------------------------------------------------------------------------------
icon_path = None
if IS_WINDOWS:
    cand_ico = ROOT / "qstack.ico"
    if cand_ico.is_file():
        icon_path = str(cand_ico)
elif IS_MACOS:
    for cand_name in ("qstack.icns", "QStack.icns"):
        cand_icns = ROOT / cand_name
        if cand_icns.is_file():
            icon_path = str(cand_icns)
            break

# ------------------------------------------------------------------------------
# 5. ANALYSE & PACKAGING
# ------------------------------------------------------------------------------
a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

if ONEFILE and not IS_MACOS:
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.zipfiles,
        a.datas,
        [],
        name="QStack",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        upx_exclude=[],
        runtime_tmpdir=None,
        console=False,
        disable_windowed_traceback=False,
        argv_emulation=False,
        target_arch=None,
        codesign_identity=None,
        entitlements_file=None,
        icon=icon_path,
    )
else:
    exe = EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name="QStack",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=False,
        disable_windowed_traceback=False,
        argv_emulation=False,
        target_arch=None,
        codesign_identity=None,
        entitlements_file=None,
        icon=icon_path,
    )

    coll = COLLECT(
        exe,
        a.binaries,
        a.zipfiles,
        a.datas,
        strip=False,
        upx=False,
        upx_exclude=[],
        name="QStack",
    )

    if IS_MACOS:
        app = BUNDLE(
            coll,
            name="QStack.app",
            icon=icon_path,
            bundle_identifier="org.qstack.studio",
            info_plist={
                "CFBundleName": "QStack",
                "CFBundleDisplayName": "QStack",
                "CFBundleShortVersionString": "1.2.0",
                "CFBundleVersion": "1.2.0",
                "NSHighResolutionCapable": True,
                "LSMinimumSystemVersion": "12.0",
                "CFBundleDocumentTypes": [
                    {
                        "CFBundleTypeName": "Projet QStack",
                        "CFBundleTypeExtensions": ["qst"],
                        "CFBundleTypeRole": "Editor",
                    }
                ],
            },
        )
