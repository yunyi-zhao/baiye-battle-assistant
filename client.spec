# -*- mode: python ; coding: utf-8 -*-
# 客户端打包配置

a = Analysis(
    ['app/client_main.py'],
    pathex=['.'],
    binaries=[],
    # 隐式导入（PyInstaller可能检测不到的模块）
    hiddenimports=[
        'shared.protocol',
        'shared.protocol.messages',
        'shared.protocol.constants',
        'shared.protocol.serializer',
        'client.network',
        'client.network.ws_client',
        'client.network.reconnect',
        'client.network.thread',
        'client.ui',
        'client.ui.overlay',
        'client.ui.alerts',
        'client.ui.hotkeys',
        'client.ui.signals',
        'client.ui.styles',
        'client.ocr',
        'client.ocr.screen_capture',
        'client.ocr.time_recognizer',
        'client.ocr.runner',
        'client.ocr.calibrator',
        'app.config',
        'app.setup_ui',
        'app.version',
        'pynput.keyboard._win32',
        'pynput.mouse._win32',
        'websockets',
        'pydantic',
        'mss',
        'PIL',
        'yaml',
    ],
    datas=[],
    # 排除不必要的大包（PaddleOCR太大，打包时排除，用户自行安装或用tesseract）
    excludes=[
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
    name='百业战助手',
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
