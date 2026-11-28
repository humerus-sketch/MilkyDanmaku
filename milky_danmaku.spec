# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置。

用法：
    python tools/make_icon.py
    pyinstaller --noconfirm --clean milky_danmaku.spec

产物：dist/MilkyDanmaku/MilkyDanmaku.exe（Windows）
"""

from pathlib import Path

ROOT = Path(SPECPATH).resolve()

block_cipher = None

hiddenimports = [
    "brotli",
    "aiohttp",
    "pynput.keyboard._win32",
    "pynput.mouse._win32",
    "pynput._util.win32",
    "pynput._util.xorg",
    "qrcode",
    "qrcode.constants",
    "qrcode.main",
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
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineQuick",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtQuick3D",
    "PySide6.QtQuickWidgets",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtCharts",
    "PySide6.QtDataVisualization",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DRender",
    "PySide6.QtBluetooth",
    "PySide6.QtDesigner",
    "PySide6.QtHelp",
    "PySide6.QtOpenGL",
    "PySide6.QtOpenGLWidgets",
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.QtPositioning",
    "PySide6.QtSerialPort",
    "PySide6.QtSql",
    "PySide6.QtTest",
    "PySide6.QtXml",
]

datas = []
icon_path = ROOT / "assets" / "icon.ico"
png_path = ROOT / "assets" / "icon.png"
for asset in (icon_path, png_path):
    if asset.exists():
        datas.append((str(asset), "assets"))

# 内置 llama.cpp 推理程序（Vulkan 后端）：本地 GGUF 翻译用
llama_dir = ROOT / "assets" / "llama"
if llama_dir.is_dir():
    datas.append((str(llama_dir), "assets/llama"))

# 内置点阵字体（Zpix）：像素风气泡配套的像素字
fonts_dir = ROOT / "assets" / "fonts"
if fonts_dir.is_dir():
    datas.append((str(fonts_dir), "assets/fonts"))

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
