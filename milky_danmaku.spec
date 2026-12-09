# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置。

用法：
    python tools/make_icon.py
    pyinstaller --noconfirm --clean milky_danmaku.spec

产物：dist/MilkyDanmaku/MilkyDanmaku.exe（Windows）
"""

import sys
from pathlib import Path

ROOT = Path(SPECPATH).resolve()

block_cipher = None

hiddenimports = [
    "PySide6.QtWebEngineWidgets",
    # The bundled voice synthesizes PCM for the default Qt audio output.
    "PySide6.QtMultimedia",
    "aiohttp",
    "pynput.keyboard._win32",
    "pynput.mouse._win32",
    "pynput._util.win32",
    "pynput._util.xorg",
]

excludes = [
    "tkinter",
    "unittest",
    "pydoc",
    "matplotlib",
    "numpy",
    "pandas",
    "scipy",
    "PIL",
    "PySide6.QtWebEngineQuick",
    "PySide6.QtQuick3D",
    "PySide6.QtQuickWidgets",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtCharts",
    "PySide6.QtDataVisualization",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DRender",
    "PySide6.QtBluetooth",
    "PySide6.QtDesigner",
    "PySide6.QtHelp",
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.QtSerialPort",
    "PySide6.QtSql",
    "PySide6.QtTest",
    "PySide6.QtXml",
]

datas = [
    (str(ROOT / "assets/dmj-page.js"), "assets"),
    (str(ROOT / "assets/windows-update.ps1"), "assets"),
    (str(ROOT / "assets/dmj-sections.js"), "assets"),
    (str(ROOT / "assets/dmj-effects.js"), "assets"),
    (str(ROOT / "assets/dmj-locale.js"), "assets"),
    (str(ROOT / "assets/examples/page-preset-starter.zip"), "assets/examples"),
    (str(ROOT / "assets/page_presets"), "assets/page_presets"),
]

binaries = []
if sys.platform == "win32":
    from importlib.util import find_spec

    sys.path.insert(0, str(ROOT / "tools"))
    from prepare_japanese_voice import VOICE_RUNTIME_DLLS, prepare

    # PySide6 ships matching x64 VC libraries. Put them beside the child executable
    # so the voice also runs on PCs without a system-wide VC redistributable.
    qt_dir = Path(find_spec("PySide6").origin).parent
    binaries.extend((str(qt_dir / name), "assets/kokoro_voice/bin") for name in VOICE_RUNTIME_DLLS)
    datas.extend(prepare(ROOT))
    datas.append((str(ROOT / "assets/kokoro_licenses"), "assets/kokoro_voice/licenses"))

icon_path = ROOT / "assets" / "icon.ico"
png_path = ROOT / "assets" / "icon.png"
for asset in (icon_path, png_path):
    if asset.exists():
        datas.append((str(asset), "assets"))

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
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
    name="MilkyDanmaku",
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
    icon=str(icon_path) if icon_path.exists() else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="MilkyDanmaku",
)
