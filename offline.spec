# -*- mode: python ; coding: utf-8 -*-
# 离线版客户端打包配置
# 入口：app/offline_main.py
# 不包含 websockets（离线版无需网络连接）

a = Analysis(
    ['app/offline_main.py'],
    pathex=['.'],
    binaries=[],
    # 隐式导入（PyInstaller可能检测不到的模块）
    hiddenimports=[
        'shared.protocol',
        'shared.protocol.messages',
        'shared.protocol.constants',
        'shared.protocol.serializer',
        'client.ui',
        'client.ui.overlay',
        'client.ui.alerts',
        'client.ui.signals',
        'client.ui.styles',
        'client.ocr',
        'client.ocr.screen_capture',
        'client.ocr.time_recognizer',
        'client.ocr.runner',
        'app.config',
        'app.version',
        'pynput.keyboard._win32',
        'pynput.mouse._win32',
        'pydantic',
        'mss',
        'PIL',
        'yaml',
    ],
    datas=[],
    # 排除网络和不必要的大包
    excludes=[
        'websockets',       # 离线版不需要网络
        'matplotlib',
        'scipy',
        'torch',
        'tensorflow',
        'paddle',
        'paddleocr',
        'paddlepaddle',
        'paddlex',
    ],
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='百业战助手(离线版)',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,  # 无控制台窗口
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    # icon='assets/icon.ico',  # 图标文件（如果有的话）
)
