"""
客户端 UI 层公共接口导出。

上层模块（app_shell、main 等）统一从此处 import，无需关心内部文件结构。

使用示例：
    from client.ui import OverlayWindow, AlertManager, HotkeyManager
    from client.ui.signals import AppSignals

    signals = AppSignals()
    overlay = OverlayWindow(signals)
    overlay.show()

    hotkeys = HotkeyManager(
        role="commander",
        send_callback=lambda msg: net_thread.schedule(net_thread.client.send(msg)),
        signals=signals,
        team="attack",
        name="指挥官",
        player_class="通用",
    )
    hotkeys.start()
"""

from .alerts import AlertManager
from .hotkeys import HotkeyManager
from .overlay import OverlayWindow
from .signals import AppSignals

__all__ = [
    "AppSignals",
    "OverlayWindow",
    "AlertManager",
    "HotkeyManager",
]
