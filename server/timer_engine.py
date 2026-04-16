# 计时引擎模块
# 接收 OCR 上报的游戏倒计时，驱动野怪刷新提醒广播
#
# 设计原则：
# - 每秒 tick 一次，自行递减本地倒计时
# - OCR 上报时进行时间校正（偏差 >3s 直接校正，≤3s 平滑校正）
# - 距野怪刷新 TIMER_WARN_ADVANCE 秒时广播 TIMER_WARN
# - 已发过提醒的刷新点不重复发送

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Optional

from shared.protocol import (
    SPAWN_SCHEDULE,
    TIMER_WARN_ADVANCE,
    MessageType,
    TimerWarnMessage,
    TimerWarnPayload,
    serialize,
)

logger = logging.getLogger(__name__)

# 平滑校正速率：每 tick 最多修正多少秒
_SMOOTH_RATE: float = 0.1
# OCR 超时阈值：超过此秒数没有上报则记录警告日志
_OCR_TIMEOUT: float = 10.0
# 直接校正阈值：偏差超过此秒数直接跳变
_HARD_CORRECT_THRESHOLD: float = 3.0


def _fmt_seconds(seconds: float) -> str:
    """将秒数格式化为 MM:SS 字符串，用于消息的 spawn_time 字段"""
    s = max(0, int(round(seconds)))
    return f"{s // 60:02d}:{s % 60:02d}"


class TimerEngine:
    """
    游戏倒计时引擎。

    由 main.py 在服务启动时创建，通过 start() 在 asyncio 事件循环中运行。
    需要外部注入 broadcast_callback，引擎在需要广播时调用它。
    """

    def __init__(
        self,
        broadcast_callback: Callable[[str], Awaitable[None]],
    ) -> None:
        """
        Args:
            broadcast_callback: 异步函数，接受序列化后的 JSON 字符串，
                                 负责将消息发给全部在线连接
        """
        self._broadcast = broadcast_callback

        # 当前游戏倒计时（秒），None 表示尚未收到任何 OCR 上报
        self._game_seconds: Optional[float] = None

        # 上次 OCR 上报的 wall-clock 时间戳
        self._last_ocr_time: Optional[float] = None

        # 已发送过 TIMER_WARN 的刷新点集合（使用 spawn_time 秒数作为 key）
        self._warned_spawns: set[int] = set()

        # 用于平滑校正的目标值（当偏差 ≤ 阈值时使用）
        self._smooth_target: Optional[float] = None

        # 引擎运行标志
        self._running: bool = False

    # ── 外部接口 ──────────────────────────────────────────────────────────────

    def update_from_ocr(self, game_seconds: float) -> None:
        """
        接收 OCR 上报的游戏倒计时秒数，校正本地计时器。

        偏差 > HARD_CORRECT_THRESHOLD：直接跳变（硬校正）
        偏差 ≤ HARD_CORRECT_THRESHOLD：设置平滑校正目标（软校正）
        """
        now = time.monotonic()
        self._last_ocr_time = now

        if self._game_seconds is None:
            # 首次收到 OCR 数据，直接初始化
            self._game_seconds = game_seconds
            self._smooth_target = None
            logger.info(
                "计时引擎初始化：游戏时间 = %s", _fmt_seconds(game_seconds)
            )
            return

        diff = abs(self._game_seconds - game_seconds)

        if diff > _HARD_CORRECT_THRESHOLD:
            logger.info(
                "时间偏差较大(%.1fs)，硬校正: %s -> %s",
                diff,
                _fmt_seconds(self._game_seconds),
                _fmt_seconds(game_seconds),
            )
            self._game_seconds = game_seconds
            self._smooth_target = None
        else:
            # 偏差在容忍范围内，设置平滑目标
            self._smooth_target = game_seconds
            logger.debug(
                "设置平滑校正目标: 当前=%.1f 目标=%.1f 偏差=%.2fs",
                self._game_seconds,
                game_seconds,
                diff,
            )

    async def start(self) -> None:
        """在 asyncio 事件循环中启动计时引擎，每秒 tick 一次"""
        self._running = True
        logger.info("计时引擎已启动")
        while self._running:
            await asyncio.sleep(1.0)
            await self._tick()

    def stop(self) -> None:
        """停止计时引擎"""
        self._running = False
        logger.info("计时引擎已停止")

    # ── 内部逻辑 ──────────────────────────────────────────────────────────────

    async def _tick(self) -> None:
        """
        每秒执行一次：
        1. 检查 OCR 上报超时
        2. 递减本地倒计时
        3. 应用平滑校正
        4. 检查是否需要发送 TIMER_WARN
        """
        if self._game_seconds is None:
            # 尚未收到任何 OCR 数据，静默等待
            return

        now = time.monotonic()

        # 检查 OCR 上报超时
        if self._last_ocr_time is not None:
            elapsed = now - self._last_ocr_time
            if elapsed > _OCR_TIMEOUT:
                logger.debug(
                    "OCR 已 %.0f 秒未上报，继续使用本地倒计时 (%s)",
                    elapsed,
                    _fmt_seconds(self._game_seconds),
                )

        # 递减倒计时（每 tick 减 1 秒）
        self._game_seconds = max(0.0, self._game_seconds - 1.0)

        # 平滑校正：每 tick 向目标靠近一步
        if self._smooth_target is not None:
            diff = self._smooth_target - self._game_seconds
            if abs(diff) < 0.05:
                # 已收敛，清除目标
                self._smooth_target = None
            else:
                step = _SMOOTH_RATE if diff > 0 else -_SMOOTH_RATE
                self._game_seconds += step
                logger.debug(
                    "平滑校正中: 当前=%.2f 目标=%.2f 步长=%.2f",
                    self._game_seconds,
                    self._smooth_target,
                    step,
                )

        # 检查是否需要广播 TIMER_WARN
        await self._check_spawn_warnings()

    async def _check_spawn_warnings(self) -> None:
        """
        遍历 SPAWN_SCHEDULE，检查是否有刷新点距当前倒计时恰好等于
        TIMER_WARN_ADVANCE 秒（允许 ±0.6s 容差），且尚未发送过提醒。
        """
        if self._game_seconds is None:
            return

        for entry in SPAWN_SCHEDULE:
            spawn_time: int = entry["time"]   # 刷新发生时的游戏倒计时秒数

            if spawn_time in self._warned_spawns:
                continue

            # 距刷新还有多少秒
            seconds_left = self._game_seconds - spawn_time

            # 当本地倒计时恰好在提醒窗口内时触发
            if TIMER_WARN_ADVANCE - 0.6 <= seconds_left <= TIMER_WARN_ADVANCE + 0.6:
                await self._send_warn(entry, int(round(seconds_left)))
                self._warned_spawns.add(spawn_time)

    async def _send_warn(self, entry: dict, seconds_left: int) -> None:
        """构造并广播 TIMER_WARN 消息"""
        payload = TimerWarnPayload(
            boss=entry["boss"],
            normal=entry["normal"],
            spawn_time=_fmt_seconds(entry["time"]),
            seconds_left=seconds_left,
            label=entry["label"],
        )
        msg = TimerWarnMessage(
            type=MessageType.TIMER_WARN,
            team="all",
            sender="server",
            payload=payload,
        )
        json_str = serialize(msg)
        logger.info(
            "广播野怪刷新预警: %s（%d秒后刷新）",
            entry["label"],
            seconds_left,
        )
        await self._broadcast(json_str)
