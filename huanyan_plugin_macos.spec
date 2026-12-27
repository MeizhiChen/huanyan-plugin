# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller macOS 打包配置：将 huanyan_desktop.py 打包为原生 macOS 应用（dist/焕眼小插件.app）。
用法：./build_macos.sh 或 pyinstaller --clean --noconfirm huanyan_plugin_macos.spec
"""

from pathlib import Path

block_cipher = None
png_icon = Path("huanyan_icon.png")
icns_icon = Path("huanyan_icon.icns")

datas = []
if png_icon.exists():
    datas.append((str(png_icon), "."))

a = Analysis(
    ["huanyan_desktop.py"],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=[
        "pystray._darwin",
        "AppKit",
        "Foundation",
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
    [],
    exclude_binaries=True,
    name="焕眼小插件",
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
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="焕眼小插件",
)

app = BUNDLE(
    coll,
    name="焕眼小插件.app",
    icon=str(icns_icon) if icns_icon.exists() else (str(png_icon) if png_icon.exists() else None),
    bundle_identifier="com.huanyan.eyecare",
    info_plist={
        "CFBundleName": "焕眼小插件",
        "CFBundleDisplayName": "焕眼小插件",
        "CFBundleShortVersionString": "1.0.0",
        "CFBundleVersion": "1.0.0",
        "NSHighResolutionCapable": True,
        "LSMinimumSystemVersion": "12.0",
    },
)
