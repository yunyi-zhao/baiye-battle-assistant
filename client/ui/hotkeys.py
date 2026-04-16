"""
全局快捷键管理模块。

HotkeyManager 使用 pynput.keyboard.GlobalHotKeys 注册系统级快捷键，
即使游戏窗口处于前台焦点也能捕获按键。

工作流程：
    按下快捷键
        → pynput 回调（在 pynput 线程中）
        → 构造协议消息
        → send_callback(message)  将消息发送到网络层
        → signals.send_confirmed.emit(...)  通过信号更新 UI（线程安全）

重要约束：
- pynput 回调在 pynput 的独立线程中运行，禁止直接操作 Qt Widget
- 所有 UI 反馈必须通过 Signal.emit() 切回 Qt 主线程
- start() / stop() 是幂等的，多次调用安全
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Optional

from pynput.keyboard import GlobalHotKeys

from shared.protocol import (
    CommandMessage,
    CommandPayload,
    AlertMessage,
    AlertPayload,
    SkillTimerMessage,
    SkillTimerPayload,
    MessageType,
)
from .signals import AppSignals

logger = logging.getLogger(__name__)

# ── 快捷键定义 ─────────────────────────────────────────────────────────────────
#
# 键名遵循 pynput GlobalHotKeys 格式：
#   <ctrl>  — Ctrl 修饰键
#   <shift> — Shift 修饰键
#
# 指挥快捷键（仅 commander 角色注册）
COMMANDER_HOTKEYS: dict[str, tuple[MessageType, str]] = {
    "<ctrl>+1": (MessageType.CMD_CHARGE, "进攻"),
    "<ctrl>+2": (MessageType.CMD_DEFEND, "防守"),
    "<ctrl>+3": (MessageType.CMD_RALLY,  "集合"),
}

# 快捷键触发后的冷却时间（秒），防止误触重复发送
_COOLDOWN_SECONDS: float = 1.0


class HotkeyManager:
    """
    全局快捷键管理器。

    根据角色（commander / member）注册不同的快捷键组合。
    所有角色均可注册技能计时快捷键（如已配置）。
    快捷键触发后同时执行：
    1. 通过 send_callback 发送网络消息
    2. 通过 signals.send_confirmed 发出本地 UI 反馈
    """

    def __init__(
        self,
        role: str,
        send_callback: Callable,
        signals: AppSignals,
        team: str = "attack",
        name: str = "player",
        player_class: str = "通用",
        skill_key: str = "",
        skill_name: str = "",
        skill_duration: int = 0,
    ) -> None:
        """
        Args:
            role:           "commander" | "member"
            send_callback:  接受 BaseMessage 参数的可调用对象
            signals:        AppSignals 实例，用于发出 UI 反馈信号
            team:           队伍标识，用于构造消息的 team 字段
            name:           玩家昵称，用于构造消息的 sender 字段
            player_class:   游戏职业
            skill_key:      技能计时按键，如 "z"，空字符串表示不启用
            skill_name:     技能显示名称，如 "真气护盾"
            skill_duration: 技能持续时间秒数，0 表示不启用
        """
        self._role = role
        self._send_callback = send_callback
        self._signals = signals
        self._team = team
        self._name = name
        self._player_class = player_class
        self._skill_key = skill_key
        self._skill_name = skill_name
        self._skill_duration = skill_duration

        # pynput GlobalHotKeys 实例，start() 时创建
        self._hotkeys: Optional[GlobalHotKeys] = None

        # 各快捷键的上次触发时间，用于冷却判断
        self._last_trigger_time: dict[str, float] = {}

    # ── 公共接口 ──────────────────────────────────────────────────────────────

    def setup_commander_hotkeys(self) -> dict[str, Callable]:
        """
        构造指挥快捷键的 pynput 回调映射表。

        快捷键：
            Ctrl+1 → CMD_CHARGE (进攻)
            Ctrl+2 → CMD_DEFEND (防守)
            Ctrl+3 → CMD_RALLY  (集合)

        Returns:
            符合 GlobalHotKeys 格式的 {热键字符串: 回调函数} 字典
        """
        mapping: dict[str, Callable] = {}
        for hotkey_str, (msg_type, action_text) in COMMANDER_HOTKEYS.items():
            mapping[hotkey_str] = self._make_command_handler(
                hotkey_str, msg_type, action_text
            )
        return mapping

    def setup_skill_timer_hotkey(self) -> dict[str, Callable]:
        """
        注册技能计时快捷键（如果已配置）。

        按键格式：用户配置的单个字符键如 "z"，pynput GlobalHotKeys 直接支持。

        Returns:
            符合 GlobalHotKeys 格式的 {热键字符串: 回调函数} 字典；
            未配置时返回空字典。
        """
        if not self._skill_key or self._skill_duration <= 0:
            return {}

        def _handler():
            if not self._check_cooldown("skill_timer"):
                return
            try:
                msg = SkillTimerMessage(
                    team=self._team,
                    sender=self._name,
                    payload=SkillTimerPayload(
                        skill_name=self._skill_name,
                        duration=self._skill_duration,
                        player_class=self._player_class,
                    ),
                )
                self._send_callback(msg)
                self._signals.send_confirmed.emit(
                    f"已发送：{self._skill_name} {self._skill_duration}s"
                )
            except Exception as exc:
                logger.error("技能计时快捷键处理异常: %s", exc)

        return {self._skill_key: _handler}

    def start(self) -> None:
        """
        启动全局快捷键监听。

        根据 role 注册对应的快捷键集合，并追加技能计时快捷键（如有）。
        若已启动，先停止再重新启动（幂等）。
        """
        self.stop()

        hotkey_map: dict[str, Callable] = {}

        # 指挥快捷键（Ctrl+1/2/3）仅 commander 注册
        if self._role == "commander":
            hotkey_map.update(self.setup_commander_hotkeys())
            logger.info("注册指挥快捷键: %s", list(COMMANDER_HOTKEYS.keys()))

        # 退出快捷键：Ctrl+Shift+Q（所有角色均可）
        def _quit_handler():
            logger.info("快捷键触发: Ctrl+Shift+Q → 退出应用")
            self._signals.quit_requested.emit()
        hotkey_map["<ctrl>+<shift>+q"] = _quit_handler

        # 技能计时快捷键：所有角色均可，根据配置决定是否注册
        skill_map = self.setup_skill_timer_hotkey()
        if skill_map:
            hotkey_map.update(skill_map)
            logger.info(
                "注册技能计时快捷键: key=%s name=%s duration=%ds",
                self._skill_key,
                self._skill_name,
                self._skill_duration,
            )

        if not hotkey_map:
            logger.warning("快捷键映射为空，跳过启动")
            return

        try:
            self._hotkeys = GlobalHotKeys(hotkey_map)
            self._hotkeys.start()
            logger.info("全局快捷键监听已启动 (role=%s)", self._role)
        except Exception as exc:
            logger.error("启动全局快捷键失败: %s", exc)
            self._hotkeys = None

    def stop(self) -> None:
        """
        停止全局快捷键监听并释放资源。

        幂等，未启动时调用安全。
        """
        if self._hotkeys is not None:
            try:
                self._hotkeys.stop()
                logger.info("全局快捷键监听已停止")
            except Exception as exc:
                logger.debug("停止快捷键监听时发生异常（可忽略）: %s", exc)
            finally:
                self._hotkeys = None

    # ── 内部处理器工厂 ────────────────────────────────────────────────────────

    def _make_command_handler(
        self,
        hotkey_str: str,
        msg_type: MessageType,
        action_text: str,
    ) -> Callable:
        """
        为单个指挥快捷键创建 pynput 回调函数。

        返回的闭包在 pynput 线程中执行：
        1. 冷却检查，防止抖动触发
        2. 构造 CommandMessage
        3. 调用 send_callback 发送消息
        4. emit send_confirmed 信号（线程安全）

        Args:
            hotkey_str:  pynput 格式的热键字符串，用于冷却 key
            msg_type:    MessageType 枚举值
            action_text: 指令动作描述，如 "全员进攻"

        Returns:
            无参数的可调用对象
        """
        def _handler() -> None:
            if not self._check_cooldown(hotkey_str):
                return

            logger.info("快捷键触发: %s → %s", hotkey_str, action_text)

            try:
                msg = CommandMessage(
                    type=msg_type,
                    team=self._team,
                    sender=self._name,
                    payload=CommandPayload(
                        action=action_text,
                        target=None,
                    ),
                )
                self._send_callback(msg)
                # UI 反馈：通过信号切回 Qt 主线程
                self._signals.send_confirmed.emit(f"已发送：{action_text}")
            except Exception as exc:
                logger.error("快捷键处理异常 hotkey=%s error=%s", hotkey_str, exc)

        return _handler

    # ── 冷却机制 ──────────────────────────────────────────────────────────────

    def _check_cooldown(self, hotkey_str: str) -> bool:
        """
        检查快捷键是否在冷却中。

        Args:
            hotkey_str: 快捷键标识符

        Returns:
            True  — 冷却结束，可以触发
            False — 仍在冷却中，本次触发被忽略
        """
        now = time.monotonic()
        last = self._last_trigger_time.get(hotkey_str, 0.0)
        if now - last < _COOLDOWN_SECONDS:
            logger.debug("快捷键 %s 冷却中，忽略本次触发", hotkey_str)
            return False
        self._last_trigger_time[hotkey_str] = now
        return True
