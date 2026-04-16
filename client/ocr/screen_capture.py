"""
屏幕截图模块。
使用 mss 库截取屏幕指定区域，或截取全屏（用于校准展示）。
mss 是跨平台的高性能截屏库，无需依赖平台特定 API。
"""

import logging
from typing import Optional

import mss
import mss.tools
from PIL import Image

logger = logging.getLogger(__name__)


class ScreenCapture:
    """截取屏幕指定区域。使用 mss 库实现，线程安全（每次调用时创建独立的 mss 上下文）。"""

    def __init__(self, region: dict) -> None:
        """
        初始化截图器。

        Args:
            region: 截取区域，格式为
                    {"left": int, "top": int, "width": int, "height": int}
                    坐标以屏幕左上角为原点，单位为像素。
        """
        self._region: dict = dict(region)
        logger.debug(
            "ScreenCapture 初始化：region=%s",
            self._region,
        )

    @property
    def region(self) -> dict:
        """当前截取区域（只读副本）。"""
        return dict(self._region)

    @region.setter
    def region(self, value: dict) -> None:
        """更新截取区域（校准后调用）。"""
        self._region = dict(value)
        logger.info("截取区域已更新：%s", self._region)

    def capture(self) -> Optional[Image.Image]:
        """
        截取 region 指定的屏幕区域。

        Returns:
            PIL.Image.Image，RGBA 模式；截图失败时返回 None 并记录日志。
        """
        try:
            with mss.mss() as sct:
                # mss 要求 region dict 的键与 Monitor 格式一致：left/top/width/height
                screenshot = sct.grab(self._region)
                # mss 截图为 BGRA 格式，使用 PIL 转换为 RGBA
                img = Image.frombytes(
                    "RGB",
                    screenshot.size,
                    screenshot.bgra,
                    "raw",
                    "BGRX",
                )
            logger.debug(
                "截图成功：size=%s region=%s",
                img.size,
                self._region,
            )
            return img
        except Exception as exc:
            logger.error("截图失败：region=%s error=%s", self._region, exc)
            return None

    def capture_full_screen(self, monitor_index: int = 1) -> Optional[Image.Image]:
        """
        截取全屏，用于校准时作为背景展示。

        Args:
            monitor_index: 显示器编号，1 表示主显示器（mss 约定）。

        Returns:
            PIL.Image.Image；失败时返回 None。
        """
        try:
            with mss.mss() as sct:
                # mss.monitors[0] 是所有屏幕的联合区域，mss.monitors[1] 是主屏幕
                monitor = sct.monitors[monitor_index]
                screenshot = sct.grab(monitor)
                img = Image.frombytes(
                    "RGB",
                    screenshot.size,
                    screenshot.bgra,
                    "raw",
                    "BGRX",
                )
            logger.debug("全屏截图成功：size=%s monitor=%d", img.size, monitor_index)
            return img
        except IndexError:
            logger.error("显示器编号 %d 不存在", monitor_index)
            return None
        except Exception as exc:
            logger.error("全屏截图失败：error=%s", exc)
            return None
