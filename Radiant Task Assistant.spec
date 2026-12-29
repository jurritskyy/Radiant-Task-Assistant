# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_data_files
from PyInstaller.utils.hooks import collect_submodules

datas = [('vision_ocr.swift', '.'), ('CHANGELOG.md', '.'), ('CHANGELOG-PRE-RELEASE.md', '.'), ('assets/RTA-transparent.png', 'assets'), ('assets/RTA-active.png', 'assets'), ('assets/activation-default.mp3', 'assets')]
hiddenimports = ['AppKit', 'Quartz', 'HIServices']
datas += collect_data_files('certifi')
hiddenimports += collect_submodules('playsound3')


a = Analysis(
    ['roblox_task_assistant_qt.py'],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='Radiant Task Assistant',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['assets/RadiantTaskAssistant.icns'],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='Radiant Task Assistant',
)
app = BUNDLE(
    coll,
    name='Radiant Task Assistant.app',
    icon='assets/RadiantTaskAssistant.icns',
    bundle_identifier='com.robloxtaskassistant.rta',
)
