"""
OCR 运行循环模块。
定时截屏 → OCR 识别 → 构建 TimerSyncMessage → 调用发送回调，形成完整的上报闭环。

关键设计：
  - 截屏和 OCR 在 asyncio executor（线程池）中运行，不阻塞事件循环和 UI 线程
  - 最小截屏间隔 2 秒（硬性下限，防止高频截屏消耗资源）
  - 连续 3 次识别失败时记录警告日志，但不中断循环
  - 主动停止时等待当前 OCR 任务完成，不强行中断
"""

import asyncio
import logging
import threading
import time
from collections.abc import Callable
from typing import Optional

from shared.protocol import (
    TimerSyncMessage,
    TimerSyncPayload,
)

from .screen_capture import ScreenCapture
from .time_recognizer import TimeRecognizer

logger = logging.getLogger(__name__)

# 截屏间隔最小值（秒），避免过于频繁截屏消耗资源
_MIN_INTERVAL: float = 2.0

# 连续失败多少次后触发警告日志
_FAIL_WARN_THRESHOLD: int = 3


class OCRRunner:
    """
    定时截屏 → OCR识别 → 上报 TimerSyncMessage 的运行循环。

    使用示例::

        runner = OCRRunner(
            capture=ScreenCapture(region=region),
            recognizer=TimeRecognizer(),
            send_callback=network.send,       # async def send(msg) -> bool
            interval=3.0,
        )
        runner.start()     # 在当前 asyncio 事件循环中启动
        # ... 之后
        runner.stop()
    """

    def __init__(
        self,
        capture: ScreenCapture,
        recognizer: TimeRecognizer,
        send_callback: Callable,
        interval: float = 3.0,
        team: str = "",
        sender: str = "",
    ) -> None:
        """
        初始化 OCR 运行器。

        Args:
            capture:       ScreenCapture 实例，负责截屏
            recognizer:    TimeRecognizer 实例，负责 OCR 识别
            send_callback: 异步发送函数，签名为 async def (TimerSyncMessage) -> bool
                           或同步发送函数（会自动 await 区分）
            interval:      截屏间隔秒数，不低于 _MIN_INTERVAL (2.0)
            team:          消息所属队伍标识（"attack" | "defense"），用于构造消息
            sender:        发送者昵称，用于构造消息
        """
        self._capture = capture
        self._recognizer = recognizer
        self._send_callback = send_callback
        self._interval: float = max(interval, _MIN_INTERVAL)
        self._team: str = team
        self._sender: str = sender

        self._running: bool = False
        self._fail_count: int = 0          # 连续识别失败次数
        self._total_success: int = 0       # 累计成功识别次数
        self._total_attempts: int = 0      # 累计识别尝试次数

        # 运行任务句柄，用于外部等待和取消
        self._task: Optional[asyncio.Task] = None

        if interval < _MIN_INTERVAL:
            logger.warning(
                "传入间隔 %.1f 秒低于最小值 %.1f 秒，已自动调整",
                interval, _MIN_INTERVAL,
            )

        logger.info(
            "OCRRunner 初始化：interval=%.1f team=%r sender=%r",
            self._interval, team, sender,
        )

    # ── 公共接口 ──────────────────────────────────────────────────────────────

    def start(self) -> None:
        """
        启动 OCR 循环。

        在独立的 daemon 线程中运行，避免 PaddleOCR 阻塞 asyncio 事件循环。
        """
        if self._running:
            logger.warning("OCRRunner 已在运行，忽略重复 start()")
            return

        self._running = True
        self._fail_count = 0

        self._thread = threading.Thread(
            target=self._run_loop,
            name="ocr_runner",
            daemon=True,
        )
        self._thread.start()
        logger.info("OCRRunner 已启动（独立线程），间隔 %.1f 秒", self._interval)

    def stop(self) -> None:
        """
        停止 OCR 循环。

        设置 _running=False 使主循环在下次迭代时退出。
        不强行取消任务，允许当前正在执行的 OCR 操作自然完成。
        """
        if not self._running:
            logger.debug("OCRRunner 未在运行，stop() 无效果")
            return

        logger.info(
            "OCRRunner 停止：累计尝试 %d 次，成功 %d 次",
            self._total_attempts, self._total_success,
        )
        self._running = False

    def _run_loop(self) -> None:
        """
        OCR 主循环（在独立线程中运行）。

        每隔 interval 秒执行一次截屏 + OCR + 发送。
        PaddleOCR v3.x 内部有复杂的初始化和推理流程，
        在 asyncio executor 中可能死锁，因此使用独立线程。
        """
        logger.info("OCR 主循环启动（线程: %s）", threading.current_thread().name)

        while self._running:
            tick_start = time.monotonic()

            self._ocr_tick()

            elapsed = time.monotonic() - tick_start
            sleep_time = max(0.0, self._interval - elapsed)

            if sleep_time > 0 and self._running:
                time.sleep(sleep_time)

        logger.info("OCR 主循环已退出")

    async def run(self) -> None:
        """兼容旧接口：异步版本，内部调用 start()。"""
        self.start()

    # ── 内部 OCR 单次执行 ─────────────────────────────────────────────────────

    def _ocr_tick(self) -> None:
        """执行一次截屏 → OCR → 发送的完整流程。"""
        self._total_attempts += 1

        try:
            game_seconds = self._capture_and_recognize()

            if game_seconds is None:
                # 识别失败
                self._fail_count += 1
                if self._fail_count >= _FAIL_WARN_THRESHOLD:
                    logger.warning(
                        "OCR 已连续 %d 次识别失败，请检查截图区域设置",
                        self._fail_count,
                    )
                return

            # 识别成功：重置失败计数
            self._fail_count = 0
            self._total_success += 1

            logger.info(
                "OCR 识别成功：game_seconds=%d（%02d:%02d）",
                game_seconds,
                game_seconds // 60,
                game_seconds % 60,
            )

            # 构造 TimerSyncMessage 并发送
            self._send_timer_sync_threadsafe(game_seconds)

        except Exception as exc:
            # 捕获一切意外异常，静默跳过（不弹窗、不中断）
            self._fail_count += 1
            logger.error("OCR tick 异常（静默跳过）：%s", exc, exc_info=True)

    def _capture_and_recognize(self) -> Optional[int]:
        """
        在线程池中执行的同步函数：截屏 + OCR。

        Returns:
            游戏剩余秒数；失败时返回 None。
        """
        img = self._capture.capture()
        if img is None:
            logger.debug("截图返回 None，跳过本次识别")
            return None

        return self._recognizer.get_game_seconds(img)

    def _send_timer_sync_threadsafe(self, game_seconds: int) -> None:
        """
        构造 TimerSyncMessage 并通过回调发送（线程安全）。

        Args:
            game_seconds: OCR 识别到的游戏剩余秒数
        """
        msg = TimerSyncMessage(
            team=self._team,
            sender=self._sender,
            payload=TimerSyncPayload(game_seconds=float(game_seconds)),
        )

        try:
            self._send_callback(msg)
            logger.debug("TimerSyncMessage 已提交：game_seconds=%d", game_seconds)
        except Exception as exc:
            logger.error("TimerSyncMessage 发送异常：%s", exc)

    # ── 只读属性 ──────────────────────────────────────────────────────────────

    @property
    def is_running(self) -> bool:
        """OCR 循环是否正在运行（只读）。"""
        return self._running

    @property
    def fail_count(self) -> int:
        """当前连续失败次数（只读）。"""
        return self._fail_count

    @property
    def stats(self) -> dict:
        """运行统计信息（只读）。"""
        return {
            "total_attempts": self._total_attempts,
            "total_success": self._total_success,
            "fail_count": self._fail_count,
            "success_rate": (
                self._total_success / self._total_attempts
                if self._total_attempts > 0
                else 0.0
            ),
        }
