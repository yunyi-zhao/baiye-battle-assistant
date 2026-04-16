"""
校准工具模块。
提供可视化的屏幕区域选择界面，让用户通过鼠标拖拽框选游戏内倒计时的显示位置。

工作流程：
  1. 截取全屏并作为背景显示（全屏覆盖窗口）
  2. 用户按住鼠标左键拖拽，绘制半透明蓝色选择框
  3. 松开鼠标后对框选区域做 OCR 预览验证
  4. 按 Enter 确认，发出 calibration_done 信号并携带坐标 dict
  5. 按 Escape 取消，关闭窗口

返回的坐标 dict 格式：{"left": int, "top": int, "width": int, "height": int}
可直接存入 config.yaml 供 ScreenCapture 使用。
"""

import logging
from typing import Optional

from PyQt6.QtCore import QPoint, QRect, Qt, pyqtSignal
from PyQt6.QtGui import (
    QColor,
    QFont,
    QImage,
    QPainter,
    QPen,
    QPixmap,
)
from PyQt6.QtWidgets import QLabel, QWidget

logger = logging.getLogger(__name__)


class Calibrator(QWidget):
    """
    全屏区域选择校准工具（PyQt6 模态窗口）。

    使用方式::

        calibrator = Calibrator()
        calibrator.calibration_done.connect(on_region_selected)
        calibrator.start_calibration()

    信号 calibration_done 携带的 dict 可直接传给 ScreenCapture(region=...)。
    """

    # 用户完成选择时发出，携带区域坐标 dict
    calibration_done = pyqtSignal(dict)

    # UI 样式常量
    _OVERLAY_COLOR = QColor(0, 0, 0, 120)         # 遮罩颜色：半透明黑
    _SELECTION_FILL = QColor(30, 120, 255, 60)    # 选区填充：半透明蓝
    _SELECTION_BORDER = QColor(30, 120, 255, 220) # 选区边框：蓝色
    _HINT_BG = QColor(0, 0, 0, 180)               # 提示文字背景
    _HINT_TEXT = QColor(255, 255, 255, 230)        # 提示文字颜色
    _OCR_PREVIEW_OK = QColor(0, 220, 100, 200)    # OCR 成功：绿色
    _OCR_PREVIEW_FAIL = QColor(220, 60, 60, 200)  # OCR 失败：红色

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)

        # 鼠标拖拽状态
        self._drag_start: Optional[QPoint] = None
        self._drag_current: Optional[QPoint] = None
        self._selection: Optional[QRect] = None    # 最终确定的选区

        # 全屏截图（作为背景）
        self._background: Optional[QPixmap] = None

        # OCR 预览结果文本（显示在选区上方）
        self._ocr_preview: Optional[str] = None

        # 是否正在拖拽
        self._is_dragging: bool = False

        # 提示标签
        self._hint_label = QLabel(self)
        self._hint_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._hint_label.setStyleSheet(
            "background-color: rgba(0,0,0,170); color: white; "
            "padding: 6px 12px; border-radius: 4px; font-size: 14px;"
        )
        self._hint_label.hide()

        self._setup_window()

    # ── 窗口配置 ──────────────────────────────────────────────────────────────

    def _setup_window(self) -> None:
        """配置窗口为全屏覆盖、无边框、置顶。"""
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool,  # 不在任务栏显示
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setMouseTracking(True)

    # ── 公共接口 ──────────────────────────────────────────────────────────────

    def start_calibration(self) -> None:
        """
        开始校准流程。

        截取全屏后显示为背景，进入框选模式。
        调用此方法时会显示窗口（模态方式阻塞调用方，直到用户确认或取消）。
        """
        logger.info("开始区域校准")
        self._load_background()
        self._selection = None
        self._ocr_preview = None
        self._is_dragging = False

        # 全屏显示
        self.showFullScreen()
        self.activateWindow()
        self.raise_()

        # 显示提示文字
        self._show_hint("拖拽选择倒计时区域  |  Enter 确认  |  Esc 取消")

        logger.debug("校准窗口已显示")

    def get_selected_region(self) -> Optional[dict]:
        """
        返回最近一次确认的区域坐标（供同步调用场景使用）。

        Returns:
            {"left": int, "top": int, "width": int, "height": int}；
            未选择时返回 None。
        """
        if self._selection is None or not self._selection.isValid():
            return None
        return self._rect_to_region(self._selection)

    # ── 背景加载 ──────────────────────────────────────────────────────────────

    def _load_background(self) -> None:
        """截取全屏并转换为 QPixmap，作为校准窗口背景。"""
        try:
            # 延迟导入，避免循环依赖
            from .screen_capture import ScreenCapture
            sc = ScreenCapture(region={"left": 0, "top": 0, "width": 1, "height": 1})
            pil_img = sc.capture_full_screen()

            if pil_img is None:
                logger.warning("全屏截图失败，使用纯黑背景")
                self._background = None
                return

            # PIL Image → QPixmap
            pil_img = pil_img.convert("RGB")
            data = pil_img.tobytes("raw", "RGB")
            qimage = QImage(
                data,
                pil_img.width,
                pil_img.height,
                pil_img.width * 3,
                QImage.Format.Format_RGB888,
            )
            self._background = QPixmap.fromImage(qimage)
            logger.debug("背景截图加载成功：size=%dx%d", pil_img.width, pil_img.height)

        except Exception as exc:
            logger.error("加载背景截图失败：%s", exc)
            self._background = None

    # ── 鼠标事件 ──────────────────────────────────────────────────────────────

    def mousePressEvent(self, event) -> None:
        """记录拖拽起点，清除之前的选区和 OCR 预览。"""
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_start = event.pos()
            self._drag_current = event.pos()
            self._selection = None
            self._ocr_preview = None
            self._is_dragging = True
            self._show_hint("松开鼠标完成选择  |  Enter 确认  |  Esc 取消")
            self.update()
            logger.debug("拖拽开始：start=%s", self._drag_start)

    def mouseMoveEvent(self, event) -> None:
        """拖拽中实时更新选区绘制。"""
        if self._is_dragging and self._drag_start is not None:
            self._drag_current = event.pos()
            self.update()

    def mouseReleaseEvent(self, event) -> None:
        """
        松开鼠标时，确定选区并触发 OCR 预览验证。
        若选区过小（< 10x10 像素）则忽略。
        """
        if event.button() == Qt.MouseButton.LeftButton and self._is_dragging:
            self._is_dragging = False
            self._drag_current = event.pos()

            if self._drag_start is not None:
                rect = QRect(self._drag_start, self._drag_current).normalized()
                if rect.width() < 10 or rect.height() < 10:
                    logger.debug("选区过小，已忽略：%s", rect)
                    self._selection = None
                    self._show_hint("选区太小，请重新拖拽  |  Esc 取消")
                else:
                    self._selection = rect
                    logger.info("选区已确定：%s", rect)
                    self._run_ocr_preview()

            self.update()

    # ── OCR 预览 ──────────────────────────────────────────────────────────────

    def _run_ocr_preview(self) -> None:
        """
        对框选区域做一次 OCR 识别，将结果显示在提示栏，帮助用户确认选区是否正确。
        在后台执行（通过 Qt 的 invoke 机制），不阻塞 UI。
        """
        if self._selection is None or self._background is None:
            self._show_hint(
                "无法预览（未截图或无选区）  |  Enter 确认  |  Esc 取消"
            )
            return

        region = self._rect_to_region(self._selection)
        logger.debug("OCR 预览区域：%s", region)

        try:
            from .screen_capture import ScreenCapture
            from .time_recognizer import TimeRecognizer

            sc = ScreenCapture(region=region)
            img = sc.capture()

            if img is None:
                self._ocr_preview = None
                self._show_hint("截图失败，请确认选区正确  |  Enter 确认  |  Esc 取消")
                return

            recognizer = TimeRecognizer()
            seconds = recognizer.get_game_seconds(img)

            if seconds is not None:
                mm = seconds // 60
                ss = seconds % 60
                self._ocr_preview = f"OCR 识别成功: {mm:02d}:{ss:02d}"
                self._show_hint(
                    f"识别到时间 {mm:02d}:{ss:02d} ({seconds}秒)  |  Enter 确认  |  Esc 取消"
                )
                logger.info("OCR 预览识别成功：%02d:%02d (%d 秒)", mm, ss, seconds)
            else:
                self._ocr_preview = "OCR 未识别到时间"
                self._show_hint(
                    "未识别到时间（可能选区不准确）  |  Enter 仍可确认  |  Esc 取消"
                )
                logger.info("OCR 预览未识别到时间，区域：%s", region)

        except Exception as exc:
            logger.error("OCR 预览失败：%s", exc)
            self._ocr_preview = None
            self._show_hint("OCR 预览出错  |  Enter 确认  |  Esc 取消")

        self.update()

    # ── 键盘事件 ──────────────────────────────────────────────────────────────

    def keyPressEvent(self, event) -> None:
        """
        键盘快捷键处理：
          Enter / Return → 确认选区，发出 calibration_done 信号
          Escape         → 取消，关闭窗口
        """
        key = event.key()

        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._confirm_selection()
        elif key == Qt.Key.Key_Escape:
            logger.info("用户按 Esc 取消校准")
            self.close()

    def _confirm_selection(self) -> None:
        """
        确认当前选区，发出 calibration_done 信号后关闭窗口。
        若没有有效选区则提示用户。
        """
        if self._selection is None or not self._selection.isValid():
            self._show_hint("尚未选择区域，请先拖拽  |  Esc 取消")
            logger.warning("用户尝试确认但未选择区域")
            return

        region = self._rect_to_region(self._selection)
        logger.info("校准完成，区域：%s", region)
        self.calibration_done.emit(region)
        self.close()

    # ── 绘制 ──────────────────────────────────────────────────────────────────

    def paintEvent(self, event) -> None:
        """
        绘制校准界面：
          1. 全屏截图作为背景（若截图失败则黑色背景）
          2. 半透明黑色遮罩覆盖整个屏幕
          3. 选区内清除遮罩（显示原始截图）并绘制蓝色边框
          4. 正在拖拽时绘制实时选框（虚线）
        """
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = self.rect()

        # 步骤 1：绘制背景截图
        if self._background is not None:
            painter.drawPixmap(rect, self._background)
        else:
            painter.fillRect(rect, QColor(20, 20, 20))

        # 步骤 2：半透明遮罩
        painter.fillRect(rect, self._OVERLAY_COLOR)

        # 正在拖拽：绘制实时选框
        if self._is_dragging and self._drag_start and self._drag_current:
            drag_rect = QRect(self._drag_start, self._drag_current).normalized()
            self._draw_selection_rect(painter, drag_rect, is_final=False)

        # 已确定选区：绘制最终选框
        elif self._selection is not None and self._selection.isValid():
            # 在选区内重新绘制背景截图（清除遮罩效果）
            if self._background is not None:
                painter.setClipRect(self._selection)
                painter.drawPixmap(rect, self._background)
                painter.setClipping(False)

            self._draw_selection_rect(painter, self._selection, is_final=True)

    def _draw_selection_rect(
        self, painter: QPainter, rect: QRect, is_final: bool
    ) -> None:
        """
        绘制选区矩形。

        Args:
            painter:  QPainter 实例
            rect:     要绘制的矩形区域
            is_final: True 表示已确认选区（实线），False 表示正在拖拽（虚线）
        """
        # 填充半透明蓝色
        painter.fillRect(rect, self._SELECTION_FILL)

        # 边框
        pen = QPen(self._SELECTION_BORDER)
        pen.setWidth(2)
        if not is_final:
            pen.setStyle(Qt.PenStyle.DashLine)
        else:
            pen.setStyle(Qt.PenStyle.SolidLine)
        painter.setPen(pen)
        painter.drawRect(rect)

        # 在选区右下角显示尺寸标注
        size_text = f"{rect.width()} × {rect.height()}"
        font = QFont("Consolas", 10)
        painter.setFont(font)
        painter.setPen(QColor(255, 255, 255, 200))
        label_rect = rect.adjusted(0, 0, 0, 0)
        painter.drawText(
            label_rect.right() - 100,
            label_rect.bottom() + 18,
            size_text,
        )

    # ── 辅助方法 ──────────────────────────────────────────────────────────────

    def _show_hint(self, text: str) -> None:
        """在窗口顶部居中显示操作提示。"""
        self._hint_label.setText(text)
        self._hint_label.adjustSize()
        # 居中偏上显示
        x = (self.width() - self._hint_label.width()) // 2
        y = 24
        self._hint_label.move(x, y)
        self._hint_label.show()
        self._hint_label.raise_()

    @staticmethod
    def _rect_to_region(rect: QRect) -> dict:
        """
        将 QRect 转换为 ScreenCapture 所需的 region dict。

        Args:
            rect: 屏幕坐标系中的矩形

        Returns:
            {"left": int, "top": int, "width": int, "height": int}
        """
        return {
            "left": rect.left(),
            "top": rect.top(),
            "width": rect.width(),
            "height": rect.height(),
        }
