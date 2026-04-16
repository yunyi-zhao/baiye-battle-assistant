"""
重连策略模块
实现指数退避算法，连接断开时控制重连间隔，避免频繁重试对服务端造成压力。
"""

import logging

logger = logging.getLogger(__name__)


class ReconnectPolicy:
    """
    指数退避重连策略。

    重连间隔从 INITIAL_DELAY 开始，每次失败后乘以 BACKOFF_FACTOR，
    上限为 MAX_DELAY。重连成功后调用 reset() 归零。
    """

    INITIAL_DELAY: float = 1.0    # 首次重连等待秒数
    MAX_DELAY: float = 30.0       # 最大等待秒数
    BACKOFF_FACTOR: float = 2.0   # 每次失败后的倍增系数

    def __init__(self) -> None:
        self._delay: float = self.INITIAL_DELAY
        self._attempt: int = 0

    def next_delay(self) -> float:
        """
        返回本次应等待的秒数，并为下一次计算增加退避延迟。

        首次调用返回 INITIAL_DELAY (1.0s)，
        之后每次翻倍直到 MAX_DELAY (30.0s)。
        """
        current = self._delay
        self._attempt += 1
        # 计算下一次的延迟，不超过最大值
        self._delay = min(self._delay * self.BACKOFF_FACTOR, self.MAX_DELAY)
        logger.debug(
            "重连退避：第 %d 次，等待 %.1f 秒（下次 %.1f 秒）",
            self._attempt, current, self._delay,
        )
        return current

    def reset(self) -> None:
        """
        重连成功后调用，将退避计数器恢复到初始状态。
        """
        logger.debug("重连策略已重置，第 %d 次重连后成功", self._attempt)
        self._delay = self.INITIAL_DELAY
        self._attempt = 0

    @property
    def attempt_count(self) -> int:
        """已经尝试的重连次数（只读）。"""
        return self._attempt
