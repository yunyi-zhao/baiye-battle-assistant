"""
提醒 Widget 和 AlertManager 模块。

AlertWidget  — 单个提醒的显示 Widget，支持淡入/淡出/闪烁/倒计时。
AlertManager — 统筹所有活跃的提醒，处理垂直排列，避免互相遮挡。

关键设计：
- 每个 AlertWidget 独立管理自己的动画生命周期，结束时 emit finished 信号。
- AlertManager 收到 finished 后移除 Widget 并重新排列剩余提醒。
- Widget 创建时父对象为 OverlayWindow，坐标在屏幕坐标系中绝对定位。
- 所有操作均在 Qt 主线程中执行（由 Signal/Slot 保证）。
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from PyQt6.QtCore import (
    QPoint,
    QPropertyAnimation,
    QSequentialAnimationGroup,
    QTimer,
    Qt,
    pyqtSignal,
)
from PyQt6.QtGui import QColor, QFont
from PyQt6.QtWidgets import (
    QApplication,
    QGraphicsDropShadowEffect,
    QGraphicsOpacityEffect,
    QLabel,
    QWidget,
)

from .styles import (
    ALERT_STYLES,
    ALERT_VERTICAL_GAP,
    BLINK_PERIOD,
    CONFIRM_COLOR,
    CONFIRM_DURATION,
    CONFIRM_SIZE,
    FADE_IN_DURATION,
    FADE_OUT_DURATION,
    FONT_FAMILY,
    SHADOW_BLUR,
    SHADOW_COLOR,
    center,
    center_low,
    center_upper,
)

if TYPE_CHECKING:
    pass

logger = logging.getLogger(__name__)


class AlertWidget(QLabel):
    """
    单个提醒的显示 Widget。

    生命周期：
        show_alert / show_countdown 被调用
            → 淡入
            → 主显示阶段（可选闪烁）
            → 淡出
            → emit finished → AlertManager 销毁此 Widget
    """

    # 动画结束后通知 AlertManager 回收此 Widget
    finished = pyqtSignal(object)   # 传递 self 供 manager 定位

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # 透明度效果，用于淡入/淡出动画
        self._opacity_effect = QGraphicsOpacityEffect(self)
        self._opacity_effect.setOpacity(0.0)
        self.setGraphicsEffect(self._opacity_effect)

        # 黑色描边效果，提升文字在任意背景下的可读性
        self._shadow = QGraphicsDropShadowEffect(self)
        self._shadow.setColor(SHADOW_COLOR)
        self._shadow.setBlurRadius(SHADOW_BLUR)
        self._shadow.setOffset(1, 1)

        # 闪烁定时器
        self._blink_timer = QTimer(self)
        self._blink_timer.timeout.connect(self._toggle_blink)
        self._blink_visible = True

        # 倒计时定时器（show_countdown 使用）
        self._countdown_timer = QTimer(self)
        self._countdown_timer.setInterval(1000)
        self._countdown_timer.timeout.connect(self._tick_countdown)

        self._countdown_seconds: int = 0
        self._countdown_template: str = ""
        self._style_config: dict = {}

        # 淡出动画
        self._fade_out_anim: QPropertyAnimation | None = None

    # ── 公共接口 ──────────────────────────────────────────────────────────────

    def show_alert(self, text: str, style_config: dict) -> None:
        """
        显示一次性提醒。

        流程：设置文本样式 → 自动尺寸 → 淡入 → 可选闪烁 → 淡出。

        Args:
            text:         显示的文字内容
            style_config: ALERT_STYLES 中的配置条目
        """
        self._style_config = style_config
        self._apply_text_style(text, style_config)
        self.adjustSize()
        self.show()

        duration = style_config.get("duration", 3000)
        blink = style_config.get("blink", False)

        self._start_life_cycle(duration, blink)

    def show_countdown(self, template: str, seconds: int, style_config: dict) -> None:
        """
        显示带倒计时的提醒，每秒更新文字。

        Args:
            template:     含 {seconds} 占位符的文本模板，
                          如 "Boss刷新倒计时 {seconds}s"
            seconds:      初始倒计时秒数
            style_config: ALERT_STYLES 中的配置条目
        """
        self._countdown_template = template
        self._countdown_seconds = seconds
        self._style_config = style_config

        display_text = template.format(seconds=seconds)
        self._apply_text_style(display_text, style_config)
        self.adjustSize()
        self.show()

        blink = style_config.get("blink", False)

        # 倒计时每秒更新，total duration = seconds * 1000
        total_ms = seconds * 1000
        self._countdown_timer.start()
        self._start_life_cycle(total_ms, blink)

    # ── 内部实现 ──────────────────────────────────────────────────────────────

    def _apply_text_style(self, text: str, style_config: dict) -> None:
        """应用文字内容、字体、颜色，并设置半透明黑色背景底框。"""
        self.setText(text)

        font = QFont(FONT_FAMILY)
        font.setPixelSize(style_config.get("size", 48))
        font.setBold(True)
        self.setFont(font)

        color = style_config.get("color", "#FFFFFF")
        # 半透明黑色背景底框提升可读性，搭配黑色描边双重保障
        self.setStyleSheet(
            f"color: {color};"
            "background-color: rgba(0, 0, 0, 120);"
            "border-radius: 6px;"
            "padding: 4px 12px;"
        )

    def _start_life_cycle(self, display_ms: int, blink: bool) -> None:
        """
        启动淡入 → 主显示 → 淡出的完整生命周期。

        Args:
            display_ms: 主显示阶段时长（毫秒），不含淡入淡出
            blink:      是否在主显示阶段启用闪烁
        """
        # 淡入动画
        fade_in = QPropertyAnimation(self._opacity_effect, b"opacity", self)
        fade_in.setDuration(FADE_IN_DURATION)
        fade_in.setStartValue(0.0)
        fade_in.setEndValue(1.0)

        # 主显示阶段结束后，启动闪烁（如需）并安排淡出
        def _on_fade_in_done() -> None:
            if blink:
                self._blink_timer.start(BLINK_PERIOD // 2)
            # 主显示时间结束后触发淡出
            QTimer.singleShot(display_ms, self._start_fade_out)

        fade_in.finished.connect(_on_fade_in_done)
        fade_in.start()

    def _start_fade_out(self) -> None:
        """停止闪烁、停止倒计时，开始淡出动画。"""
        self._blink_timer.stop()
        self._countdown_timer.stop()
        # 淡出时确保完全可见（闪烁可能处于半透明状态）
        self._opacity_effect.setOpacity(1.0)

        self._fade_out_anim = QPropertyAnimation(self._opacity_effect, b"opacity", self)
        self._fade_out_anim.setDuration(FADE_OUT_DURATION)
        self._fade_out_anim.setStartValue(1.0)
        self._fade_out_anim.setEndValue(0.0)
        self._fade_out_anim.finished.connect(self._on_animation_done)
        self._fade_out_anim.start()

    def _on_animation_done(self) -> None:
        """淡出完成，通知 AlertManager 回收并销毁此 Widget。"""
        self.hide()
        self.finished.emit(self)

    def _toggle_blink(self) -> None:
        """闪烁定时器回调：切换完全可见与半透明之间。"""
        self._blink_visible = not self._blink_visible
        self._opacity_effect.setOpacity(1.0 if self._blink_visible else 0.2)

    def _tick_countdown(self) -> None:
        """倒计时定时器回调：每秒减一并更新显示文本。"""
        self._countdown_seconds = max(0, self._countdown_seconds - 1)
        display_text = self._countdown_template.format(seconds=self._countdown_seconds)
        self._apply_text_style(display_text, self._style_config)
        self.adjustSize()


# ── AlertManager ──────────────────────────────────────────────────────────────

class AlertManager:
    """
    统筹所有活跃的提醒 Widget。

    职责：
    - 根据提醒类型选择样式和屏幕位置
    - 同时存在多个提醒时垂直排列，避免互相遮挡
    - 提醒结束后及时销毁 Widget，防止内存泄漏
    """

    def __init__(self, parent: QWidget) -> None:
        """
        Args:
            parent: 覆盖层主 Widget（OverlayWindow），作为所有提醒的父对象
        """
        self._parent = parent
        # 当前活跃的提醒列表，按创建顺序排列
        self._active_alerts: list[AlertWidget] = []

    # ── 公共接口（由 OverlayWindow 的槽函数调用） ─────────────────────────────

    def show_command(self, msg_type: str, action_text: str) -> None:
        """
        显示指挥指令提醒（CMD_* 类型）。

        Args:
            msg_type:    MessageType 字符串，如 "cmd_charge"
            action_text: payload.action 字段，如 "进攻"；
                         样式中有预设 text 则优先使用预设，否则回退到 action_text
        """
        style = ALERT_STYLES.get(msg_type, ALERT_STYLES.get("alert_engage", {}))
        text = style.get("text", action_text)
        self._create_and_show(text, style, position="upper")

    def show_skill_timer(self, sender_info: str, skill_name: str, duration: int) -> None:
        """
        显示技能计时倒计时。

        Args:
            sender_info: 发送者信息，格式如 "玩家名(职业)"
            skill_name:  技能名称，如 "真气护盾"
            duration:    持续时间秒数
        """
        style = ALERT_STYLES.get("skill_timer", {})
        template = f"{sender_info} {skill_name}\n{{seconds}}s"
        self._create_countdown(template, duration, style, position="low")

    def show_timer_warn(
        self,
        boss: bool,
        normal: bool,
        spawn_time: str,
        seconds_left: int,
        label: str,
    ) -> None:
        """
        显示野怪刷新倒计时提醒。

        Boss 和普通野怪使用不同样式；若二者均有，Boss 样式优先显示在上方。

        Args:
            boss:         是否有 Boss 刷新
            normal:       是否有普通野怪刷新
            spawn_time:   刷新时间点字符串，如 "15:00"
            seconds_left: 距刷新剩余秒数
            label:        人类可读标签，如 "15分钟Boss+野怪"
        """
        if boss:
            style = ALERT_STYLES["timer_boss"]
            template = f"【Boss】{label}\n刷新倒计时 {{seconds}}s"
            self._create_countdown(template, seconds_left, style, position="low")

        if normal and not boss:
            # 仅普通野怪时使用次要样式
            style = ALERT_STYLES["timer_normal"]
            template = f"【野怪】{label}\n刷新倒计时 {{seconds}}s"
            self._create_countdown(template, seconds_left, style, position="low")

    def show_engage_alert(self, player_class: str, countdown: int) -> None:
        """
        显示职业开团预警（ALERT_ENGAGE）。

        Args:
            player_class: 发出预警的职业，如 "陌刀"
            countdown:    预警倒计时秒数
        """
        style = ALERT_STYLES["alert_engage"]
        template = f"【预警】{player_class} 开团\n{{seconds}}s 后进攻！"
        self._create_countdown(template, countdown, style, position="center")

    def show_send_confirm(self, text: str) -> None:
        """
        显示本地发送确认的小字提示（灰色，低调）。

        Args:
            text: 确认文本，如 "已发送：全员进攻"
        """
        confirm_style = {
            "color": CONFIRM_COLOR,
            "size": CONFIRM_SIZE,
            "blink": False,
            "duration": CONFIRM_DURATION,
        }
        self._create_and_show(text, confirm_style, position="confirm")

    # ── 内部工厂方法 ──────────────────────────────────────────────────────────

    def _create_and_show(
        self,
        text: str,
        style_config: dict,
        position: str,
    ) -> None:
        """创建 AlertWidget，定位，并启动显示动画。"""
        widget = self._make_widget()
        widget.show_alert(text, style_config)
        self._position_widget(widget, position)

    def _create_countdown(
        self,
        template: str,
        seconds: int,
        style_config: dict,
        position: str,
    ) -> None:
        """创建带倒计时的 AlertWidget，定位，并启动显示动画。"""
        widget = self._make_widget()
        widget.show_countdown(template, seconds, style_config)
        self._position_widget(widget, position)

    def _make_widget(self) -> AlertWidget:
        """
        创建新的 AlertWidget，注册回收回调，并加入活跃列表。
        """
        widget = AlertWidget(self._parent)
        widget.finished.connect(self._on_alert_finished)
        self._active_alerts.append(widget)
        return widget

    def _position_widget(self, widget: AlertWidget, position: str) -> None:
        """
        将 Widget 定位到屏幕指定区域。

        position 取值：
          "top"     — 屏幕上方 1/4 处，水平居中
          "center"  — 屏幕正中央
          "low"     — 屏幕中央偏下 65%
          "confirm" — 左下角（发送确认小字）

        若该区域已有其他活跃提醒，则向下偏移避免遮挡。
        """
        screen_rect = QApplication.primaryScreen().geometry()

        if position == "upper":
            anchor = center_upper(screen_rect)
        elif position == "center":
            anchor = center(screen_rect)
        elif position == "low":
            anchor = center_low(screen_rect)
        elif position == "confirm":
            # 左下角固定位置，不参与垂直排列
            margin = 20
            x = screen_rect.left() + margin
            y = screen_rect.bottom() - 60
            widget.move(x, y)
            widget.raise_()
            return
        else:
            anchor = center_upper(screen_rect)

        # 计算此 Widget 实际应放置的 y，避免与同位置的已有提醒重叠
        # anchor 是期望的中心点，转为左上角坐标
        widget_x = anchor.x() - widget.width() // 2
        widget_y = anchor.y() - widget.height() // 2

        # 找出所有在相近 x 区域的活跃提醒，计算最低已占用 y
        occupied_bottom = self._find_occupied_bottom(anchor.x(), widget_y)
        if occupied_bottom > widget_y:
            widget_y = occupied_bottom + ALERT_VERTICAL_GAP

        widget.move(widget_x, widget_y)
        widget.raise_()

    def _find_occupied_bottom(self, center_x: int, desired_y: int) -> int:
        """
        在 x 轴方向与 center_x 重叠的活跃提醒中，找出最低的底边 y 坐标。

        返回值若小于 desired_y，表示无占用，调用方保持原 y 不变。
        """
        bottom = desired_y - 1  # 初始值确保"无占用"时条件不触发
        for w in self._active_alerts:
            if not w.isVisible():
                continue
            # 简单判断：只要 Widget 水平范围有重叠就视为竞争
            w_right = w.x() + w.width()
            w_left = w.x()
            if w_left <= center_x <= w_right:
                w_bottom = w.y() + w.height()
                if w_bottom > bottom:
                    bottom = w_bottom
        return bottom

    def _on_alert_finished(self, widget: AlertWidget) -> None:
        """AlertWidget 淡出完成后的回收回调。"""
        if widget in self._active_alerts:
            self._active_alerts.remove(widget)
        widget.deleteLater()
        logger.debug("AlertWidget 已销毁，当前活跃数量: %d", len(self._active_alerts))
