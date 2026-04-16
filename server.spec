# -*- mode: python ; coding: utf-8 -*-
# 服务端打包配置（含 PyQt6 GUI）

a = Analysis(
    ['app/server_main.py'],
    pathex=['.'],
    binaries=[],
    hiddenimports=[
        'shared.protocol',
        'shared.protocol.messages',
        'shared.protocol.constants',
        'shared.protocol.serializer',
        'server',
        'server.main',
        'server.room',
        'server.router',
        'server.timer_engine',
        'server.connection',
        'app.server_gui',
        'app.version',
        'websockets',
        'pydantic',
    ],
    datas=[],
    excludes=[
        'pynput',
        'mss',
        'PIL',
        'paddleocr',
        'paddle',
        'paddlepaddle',
        'paddlex',
        'matplotlib',
        'scipy',
        'torch',
        'tensorflow',
    ],
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='百业战服务端',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,  # GUI模式不需要控制台
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
