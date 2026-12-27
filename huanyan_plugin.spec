# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller 打包配置：将 huanyan_desktop.py 打包为独立的 Windows 无控制台单文件 EXE，
内置系统托盘（pystray + Pillow）与应用图标。
用法：pyinstaller --clean --noconfirm huanyan_plugin.spec
"""

from pathlib import Path

block_cipher = None
icon_file = Path("huanyan_icon.ico")
datas = [(str(icon_file), ".")] if icon_file.exists() else []

a = Analysis(
    ["huanyan_desktop.py"],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=[
        "pystray._win32",
        "PIL.Image",
        "PIL.ImageDraw",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "numpy",
        "pandas",
        "matplotlib",
        "scipy",
        "pytest",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="焕眼小插件",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(icon_file) if icon_file.exists() else None,
)
