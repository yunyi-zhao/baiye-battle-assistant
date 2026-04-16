"""
主覆盖窗口模块。

OverlayWindow 是一个全屏透明窗口，始终置顶于游戏之上：
- 绝对不接收任何鼠标/键盘事件（WindowTransparentForInput）
- 背景完全透明（WA_TranslucentBackground）
- 激活时不抢焦点（WA_ShowWithoutActivating）

窗口内只绘制两类内容：
1. 左下角常驻连接状态指示器（status_label）
2. 由 AlertManager 按需弹出的提醒 Widget

所有 UI 更新通过 AppSignals 的 Signal/Slot 机制保证在主线程执行。
"""

from __future__ import annotations

import ctypes
import logging
import sys

from PyQt6.QtCore import Qt, QTimer, pyqtSlot
from PyQt6.QtGui import QColor, QFont
from PyQt6.QtWidgets import QApplication, QLabel, QWidget

from .alerts import AlertManager
from .signals import AppSignals
from .styles import (
    FONT_FAMILY,
    STATUS_COLOR_CONNECTED,
    STATUS_COLOR_DISCONNECTED,
    STATUS_COLOR_RECONNECTING,
)

# Windows API 常量，用于强制窗口置顶（全屏游戏场景下 Qt 的 StaysOnTopHint 可能失效）
if sys.platform == "win32":
    _SWP_NOMOVE = 0x0002
    _SWP_NOSIZE = 0x0001
    _SWP_NOACTIVATE = 0x0010
    _SWP_SHOWWINDOW = 0x0040
    _HWND_TOPMOST = -1

logger = logging.getLogger(__name__)

# 连接状态的显示配置（颜色、图标、文字）
_STATUS_CONFIG: dict[str, dict[str, str]] = {
    "connected": {
        "icon": "●",
        "text": "已连接",
        "color": STATUS_COLOR_CONNECTED,
    },
    "reconnecting": {
        "icon": "●",
        "text": "重连中...",
        "color": STATUS_COLOR_RECONNECTING,
    },
    "disconnected": {
        "icon": "●",
        "text": "断开连接",
        "color": STATUS_COLOR_DISCONNECTED,
    },
}

# 团队/角色信息显示用，格式如 "攻击队/指挥"
_TEAM_DISPLAY: dict[str, str] = {
    "attack": "攻击队",
    "defense": "防守队",
}
_ROLE_DISPLAY: dict[str, str] = {
    "commander": "指挥",
    "member": "队员",
}


class OverlayWindow(QWidget):
    """
    全屏透明覆盖窗口。

    创建后立即显示并覆盖整个主屏幕。
    外部通过 set_identity() 设置队伍/角色信息，显示在状态栏旁边。
    """

    def __init__(self, signals: AppSignals) -> None:
        super().__init__(parent=None)

        # ── 窗口属性设置 ──────────────────────────────────────────────────────
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint          # 无边框
            | Qt.WindowType.WindowStaysOnTopHint       # 始终置顶
            | Qt.WindowType.Tool                       # 不在任务栏显示
            | Qt.WindowType.WindowTransparentForInput  # 穿透鼠标/键盘，游戏可正常操作
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)   # 背景透明
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)   # 不抢焦点

        # 覆盖主屏幕全屏
        screen = QApplication.primaryScreen().geometry()
        self.setGeometry(screen)

        # ── 子组件初始化 ──────────────────────────────────────────────────────
        self._alert_manager = AlertManager(parent=self)
        self._status_label = self._create_status_label()

        # 记录身份信息，用于状态栏显示
        self._team: str = ""
        self._role: str = ""

        # 初始状态设为断开
        self._update_status_label("disconnected")

        # ── 连接信号 ──────────────────────────────────────────────────────────
        signals.command_received.connect(self._on_command)
        signals.timer_warn_received.connect(self._on_timer_warn)
        signals.alert_received.connect(self._on_alert)
        signals.skill_timer_received.connect(self._on_skill_timer)
        signals.status_changed.connect(self._on_status_change)
        signals.send_confirmed.connect(self._on_send_confirm)

        # Windows 下每 2 秒用 Win32 API 强制置顶，防止被全屏游戏覆盖
        if sys.platform == "win32":
            self._topmost_timer = QTimer(self)
            self._topmost_timer.timeout.connect(self._force_topmost)
            self._topmost_timer.start(2000)
            # 立即执行一次
            self._force_topmost()

        logger.info("OverlayWindow 已创建，覆盖区域: %s", screen)

    # ── 公共接口 ──────────────────────────────────────────────────────────────

    def set_identity(self, team: str, role: str) -> None:
        """
        设置当前玩家的队伍和角色，更新状态栏显示。

        Args:
            team: "attack" | "defense"
            role: "commander" | "member"
        """
        self._team = team
        self._role = role
        # 触发状态标签重绘（保留当前连接状态颜色，仅更新文字）
        self._update_status_label(self._current_status)

    # ── 私有：状态标签 ─────────────────────────────────────────────────────────

    def _create_status_label(self) -> QLabel:
        """
        在左下角创建常驻连接状态指示器。

        位置固定在屏幕左下角，不参与 AlertManager 的垂直排列逻辑。
        """
        label = QLabel(self)
        font = QFont(FONT_FAMILY)
        font.setPixelSize(14)
        label.setFont(font)
        label.setStyleSheet(
            "color: #CCCCCC;"
            "background-color: rgba(0, 0, 0, 140);"
            "border-radius: 4px;"
            "padding: 3px 8px;"
        )
        # 左下角，距边缘 16px
        screen = QApplication.primaryScreen().geometry()
        label.move(16, screen.height() - 36)
        label.show()
        return label

    def _update_status_label(self, status: str) -> None:
        """
        根据状态字符串更新左下角状态标签的颜色和文字。

        Args:
            status: "connected" | "reconnecting" | "disconnected"
        """
        self._current_status = status
        cfg = _STATUS_CONFIG.get(status, _STATUS_CONFIG["disconnected"])

        # 构造标签文本，若有身份信息则追加
        identity_str = ""
        if self._team or self._role:
            team_text = _TEAM_DISPLAY.get(self._team, self._team)
            role_text = _ROLE_DISPLAY.get(self._role, self._role)
            if team_text and role_text:
                identity_str = f" ({team_text}/{role_text})"

        icon_color = cfg["color"]
        status_text = cfg["text"]
        full_text = f"{status_text}{identity_str}"

        # 图标用 HTML 着色，文字保持浅灰
        self._status_label.setText(
            f'<span style="color:{icon_color};">{cfg["icon"]}</span> {full_text}'
        )
        self._status_label.adjustSize()

    # ── Windows 强制置顶 ──────────────────────────────────────────────────────

    def _force_topmost(self) -> None:
        """
        通过 Win32 SetWindowPos 强制窗口保持在最顶层。

        Qt 的 WindowStaysOnTopHint 在全屏 DirectX/Vulkan 游戏场景下可能失效，
        需要定期调用原生 API 重新置顶。使用 SWP_NOACTIVATE 确保不抢游戏焦点。
        """
        if sys.platform != "win32":
            return
        try:
            hwnd = int(self.winId())
            ctypes.windll.user32.SetWindowPos(
                hwnd,
                _HWND_TOPMOST,
                0, 0, 0, 0,
                _SWP_NOMOVE | _SWP_NOSIZE | _SWP_NOACTIVATE | _SWP_SHOWWINDOW,
            )
        except Exception:
            logger.debug("强制置顶失败", exc_info=True)

    # ── 槽函数（均在 Qt 主线程中执行） ────────────────────────────────────────

    @pyqtSlot(str, str)
    def _on_command(self, message_type: str, action_text: str) -> None:
        """处理指挥指令信号，委托给 AlertManager 显示。"""
        logger.debug("收到指挥指令 type=%s action=%s", message_type, action_text)
        self._alert_manager.show_command(message_type, action_text)

    @pyqtSlot(bool, bool, str, int, str)
    def _on_timer_warn(
        self,
        boss: bool,
        normal: bool,
        spawn_time: str,
        seconds_left: int,
        label: str,
    ) -> None:
        """处理计时预警信号，委托给 AlertManager 显示倒计时。"""
        logger.debug("收到计时预警 label=%s seconds_left=%d", label, seconds_left)
        self._alert_manager.show_timer_warn(boss, normal, spawn_time, seconds_left, label)

    @pyqtSlot(str, int)
    def _on_alert(self, player_class: str, countdown: int) -> None:
        """处理开团预警信号，委托给 AlertManager 显示。"""
        logger.debug("收到开团预警 class=%s countdown=%d", player_class, countdown)
        self._alert_manager.show_engage_alert(player_class, countdown)

    @pyqtSlot(str, str, int)
    def _on_skill_timer(
        self,
        sender_info: str,
        skill_name: str,
        duration: int,
    ) -> None:
        """处理技能计时广播信号，委托给 AlertManager 显示倒计时。"""
        logger.debug(
            "收到技能计时广播 sender=%s name=%s duration=%d",
            sender_info, skill_name, duration,
        )
        self._alert_manager.show_skill_timer(sender_info, skill_name, duration)

    @pyqtSlot(str)
    def _on_status_change(self, status: str) -> None:
        """处理连接状态变更信号，更新左下角状态标签。"""
        logger.info("连接状态变更: %s", status)
        self._update_status_label(status)

    @pyqtSlot(str)
    def _on_send_confirm(self, text: str) -> None:
        """处理本地发送确认信号，显示灰色小字提示。"""
        logger.debug("发送确认: %s", text)
        self._alert_manager.show_send_confirm(text)
