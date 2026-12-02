# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller --onedir configuratie voor Engels op Niveau (MBO) — Windows 10/11 (64-bit).

Waarom --onedir in plaats van --onefile?
  1. Start 3 tot 6 seconden sneller op schoollaptops (geen tijdelijk uitpakken in %TEMP%).
  2. Veel minder valse meldingen bij Windows Defender / Microsoft Intune SmartScreen.
  3. Inno Setup 6 pakt de volledige dist\EngelsOpNiveau\-map keurig samen in EEN .exe-installer.

Bouwcommando op Windows:
    pyinstaller --noconfirm --clean engels_op_niveau.spec
"""

from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

PROJECT_ROOT = Path(SPECPATH).resolve()

# Bundel de alleen-lezen lesinhoud, MP3-audio, SQLite-seed, IFTTT-regels en web-UI.
# LET OP: grote GGUF-modellen (2–5 GB) worden NIET in de .exe meegecompileerd, maar via
# het losse Model Pack in C:\ProgramData\EngelsOpNiveau\models\ of %LOCALAPPDATA% geladen!
datas = [
    (str(PROJECT_ROOT / "assets" / "content"), "assets/content"),
    (str(PROJECT_ROOT / "assets" / "db" / "schema.sql"), "assets/db"),
    (str(PROJECT_ROOT / "assets" / "db" / "engels_op_niveau_seed.db"), "assets/db"),
    (str(PROJECT_ROOT / "assets" / "ifttt" / "ifttt_rules.json"), "assets/ifttt"),
    (str(PROJECT_ROOT / "assets" / "audio"), "assets/audio"),
    (str(PROJECT_ROOT / "assets" / "web_dist"), "assets/web_dist"),
]

# Native DLL's voor llama.cpp, CTranslate2 (faster-whisper) en PortAudio (sounddevice)
binaries = []
for pkg in ("llama_cpp", "ctranslate2", "sounddevice", "_soundfile_data"):
    try:
        binaries += collect_dynamic_libs(pkg)
        datas += collect_data_files(pkg)
    except Exception:
        pass

hiddenimports = [
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "sqlite3",
    "webview",
    "faster_whisper",
    "llama_cpp",
    "reportlab",
]
hiddenimports += collect_submodules("fastapi")

a = Analysis(
    [str(PROJECT_ROOT / "src" / "main.py")],
    pathex=[str(PROJECT_ROOT / "src")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "scipy", "pandas", "pytest"],
    noarchive=False,
    optimize=1,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="EngelsOpNiveau",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,                     # UPX uitschakelen voorkomt valse antivirus-waarschuwingen op Windows
    console=False,                 # Geen zwart opdrachtprompt-venster voor studenten
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    # icon=str(PROJECT_ROOT / "assets" / "icons" / "engels_op_niveau.ico"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="EngelsOpNiveau",
)
