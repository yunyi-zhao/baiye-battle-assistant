"""
网络线程模块。

NetworkThread 在独立线程中运行 asyncio 事件循环，
与 PyQt6 主线程通过 asyncio.run_coroutine_threadsafe 安全通信。

重要约束：
- 消息回调在 asyncio 线程中触发，不可直接操作 Qt Widget
- 如需更新 UI，必须通过 Qt Signal/Slot 或 QMetaObject.invokeMethod 切回主线程
- NetworkThread 设为 daemon=True，随主线程退出自动终止
"""

import asyncio
import logging
import threading
from concurrent.futures import Future
from typing import Any, Coroutine, Optional

from .ws_client import ClientNetwork

logger = logging.getLogger(__name__)


class NetworkThread(threading.Thread):
    """
    在独立线程中运行 asyncio 事件循环。

    PyQt6 主线程通过 schedule() 方法将协程提交到此事件循环中执行，
    实现线程安全的跨线程协程调度。

    使用示例（在 PyQt6 主线程中）：
        thread = NetworkThread()
        thread.start()

        # 等待事件循环就绪
        thread.wait_ready()

        # 调度连接（线程安全）
        thread.schedule(thread.client.connect("ws://...", "attack", "我的昵称", "member", "通用"))

        # 调度发送消息（线程安全）
        thread.schedule(thread.client.send(some_message))
    """

    def __init__(self) -> None:
        super().__init__(daemon=True, name="NetworkThread")
        # asyncio 事件循环，在 run() 中初始化，外部可通过此句柄提交任务
        self.loop: Optional[asyncio.AbstractEventLoop] = None
        # 客户端实例，在 run() 中初始化
        self.client: Optional[ClientNetwork] = None
        # 用于通知外部线程"事件循环已就绪"的事件
        self._ready_event: threading.Event = threading.Event()

    def run(self) -> None:
        """
        线程入口：创建并运行专属 asyncio 事件循环。

        loop.run_forever() 持续运行直到 loop.stop() 被调用。
        由于 daemon=True，主线程退出时此线程会自动终止。
        """
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        self.client = ClientNetwork()

        logger.info("网络线程已启动，asyncio 事件循环就绪")
        # 通知等待方事件循环已可用
        self._ready_event.set()

        try:
            self.loop.run_forever()
        except Exception as exc:
            logger.error("asyncio 事件循环异常退出: %s", exc)
        finally:
            # 清理未完成的任务
            try:
                pending = asyncio.all_tasks(self.loop)
                if pending:
                    logger.debug("取消 %d 个未完成任务", len(pending))
                    for task in pending:
                        task.cancel()
                    self.loop.run_until_complete(
                        asyncio.gather(*pending, return_exceptions=True)
                    )
            except Exception as exc:
                logger.debug("清理任务时发生异常（可忽略）: %s", exc)
            finally:
                self.loop.close()
                logger.info("网络线程已退出，asyncio 事件循环已关闭")

    def wait_ready(self, timeout: float = 5.0) -> bool:
        """
        阻塞调用线程直到事件循环就绪，或超时。

        建议在 start() 之后、首次调用 schedule() 之前调用。

        Args:
            timeout: 最大等待秒数，默认 5 秒

        Returns:
            True 表示就绪，False 表示超时
        """
        ready = self._ready_event.wait(timeout=timeout)
        if not ready:
            logger.warning("等待网络线程就绪超时（%.1f 秒）", timeout)
        return ready

    def schedule(self, coro: Coroutine[Any, Any, Any]) -> Future:
        """
        从任意线程（通常是 PyQt6 主线程）安全地将协程提交到网络线程的事件循环。

        此方法是线程安全的，可以在 Qt 主线程中直接调用。
        返回的 Future 可用于获取协程结果（通常可忽略）。

        注意：不要在网络线程内部调用此方法，会造成死锁。
        在 asyncio 线程中应直接 await 或 create_task。

        Args:
            coro: 要执行的协程对象，如 client.send(msg) 的调用结果

        Returns:
            concurrent.futures.Future，可通过 .result() 获取返回值（会阻塞）

        Raises:
            RuntimeError: 如果网络线程尚未启动或事件循环未就绪
        """
        if self.loop is None or not self.loop.is_running():
            raise RuntimeError("网络线程事件循环尚未就绪，请先调用 start() 并等待 wait_ready()")

        future = asyncio.run_coroutine_threadsafe(coro, self.loop)
        logger.debug("协程已提交到网络线程")
        return future

    def stop(self) -> None:
        """
        停止事件循环，使网络线程退出。

        在主动退出应用时调用（通常在 QApplication.aboutToQuit 信号中）。
        """
        if self.loop is not None and self.loop.is_running():
            logger.info("正在停止网络线程事件循环")
            self.loop.call_soon_threadsafe(self.loop.stop)
