# -*- mode: python ; coding: utf-8 -*-
import os
from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

block_cipher = None

SPEC_DIR = os.path.dirname(os.path.abspath(SPEC))
DESKTOP_DIR = os.path.dirname(SPEC_DIR)
PROJECT_ROOT = os.path.dirname(DESKTOP_DIR)

datas = [
    (os.path.join(DESKTOP_DIR, "templates"), os.path.join("desktop", "templates")),
    (os.path.join(DESKTOP_DIR, "static"), os.path.join("desktop", "static")),
    (os.path.join(DESKTOP_DIR, "assets"), os.path.join("desktop", "assets")),
]
binaries = []
hiddenimports = [
    "desktop",
    "desktop.engine",
    "desktop.engine.transcriber",
    "desktop.engine.note_utils",
    "desktop.engine.midi_writer",
    "desktop.engine.musicxml_writer",
    "desktop.engine.instruments",
    "desktop.engine.difficulty",
    "desktop.engine.pdf_exporter",
    "desktop.engine.mp4_exporter",
    "desktop.engine.settings_store",
    "desktop.engine.project_store",
    "soundfile",
    "librosa",
    "scipy.signal",
    "scipy.fft",
    "reportlab.graphics.barcode",
    "imageio_ffmpeg",
]

# Collect PyWebView (including WebView2/Edge/clr libs), librosa data, soundfile libs, and imageio_ffmpeg binary
for pkg in ("webview", "soundfile", "imageio_ffmpeg", "librosa"):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h

# Exclude unused heavy packages from global Python environment to keep MUSICA lightweight
excludes = [
    "matplotlib",
    "music21",
    "sklearn",
    "scikit-learn",
    "tkinter",
    "PyQt5",
    "PyQt6",
    "PySide2",
    "PySide6",
    "IPython",
    "jupyter",
    "pytest",
    "pandas",
    "imageio.plugins.freeimage",
]

a = Analysis(
    [os.path.join(DESKTOP_DIR, "app_desktop.py")],
    pathex=[PROJECT_ROOT],
    binaries=binaries,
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

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="MUSICA",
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
    icon=os.path.join(DESKTOP_DIR, "assets", "musica.ico"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="MUSICA",
)
