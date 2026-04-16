# 屏幕时间识别模块公共接口导出
# 上层模块（App Shell、Settings UI）统一从此处 import

from .screen_capture import ScreenCapture
from .time_recognizer import TimeRecognizer
from .runner import OCRRunner
from .calibrator import Calibrator

__all__ = [
    "ScreenCapture",
    "TimeRecognizer",
    "OCRRunner",
    "Calibrator",
]
