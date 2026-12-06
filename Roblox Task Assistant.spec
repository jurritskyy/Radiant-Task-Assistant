# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['roblox_task_assistant_qt.py'],
    pathex=[],
    binaries=[],
    datas=[('vision_ocr.swift', '.'), ('CHANGELOG.md', '.'), ('assets/RTA-transparent.png', 'assets'), ('assets/activation-default.mp3', 'assets')],
    hiddenimports=['AppKit', 'Quartz', 'playsound3'],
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
    name='Roblox Task Assistant',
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
    icon=['assets/RobloxTaskAssistant.icns'],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='Roblox Task Assistant',
)
app = BUNDLE(
    coll,
    name='Roblox Task Assistant.app',
    icon='assets/RobloxTaskAssistant.icns',
    bundle_identifier='com.robloxtaskassistant.rta',
)
