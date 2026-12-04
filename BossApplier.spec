# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置：Boss 投递助手桌面版。

用法：pyinstaller BossApplier.spec --noconfirm
"""
import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files

# patchright 的驱动（node + coreBundle.js）必须完整带上，否则打包后启动浏览器失败
datas, binaries, hiddenimports = [], [], []
for pkg in ("patchright", "patchright.driver"):
    try:
        d, b, h = collect_all(pkg)
        datas += d
        binaries += b
        hiddenimports += h
    except Exception:
        pass

# 配置模板：首次运行时如果没有配置文件，程序会从中复制
for name in ("profile.example.yaml", "selectors.example.yaml", ".env.example"):
    src = Path(SPECPATH) / name
    if src.exists():
        datas.append((str(src), "."))

a = Analysis(
    ["gui.py"],
    pathex=[SPECPATH],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports + ["PyQt5", "yaml", "pydantic", "pydantic_settings"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Boss投递助手",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,          # 不显示黑色命令行窗口
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="Boss投递助手",
)
