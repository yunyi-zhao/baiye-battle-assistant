"""
UI 样式常量和屏幕位置计算工具。

所有颜色、字体、动画参数统一在此维护，便于调整视觉效果而无需修改业务逻辑。
"""

from PyQt6.QtCore import QPoint, QRect
from PyQt6.QtGui import QColor

# ── 字体 ──────────────────────────────────────────────────────────────────────

FONT_FAMILY: str = "Microsoft YaHei"   # 微软雅黑，保证中文显示清晰

# ── 阴影/描边参数 ──────────────────────────────────────────────────────────────

SHADOW_COLOR: QColor = QColor(0, 0, 0, 200)   # 黑色描边底色，高透明度确保可读性
SHADOW_BLUR: int = 4                           # 描边模糊半径（像素）

# ── 状态指示器颜色 ─────────────────────────────────────────────────────────────

STATUS_COLOR_CONNECTED: str = "#00CC44"      # 绿色：已连接
STATUS_COLOR_RECONNECTING: str = "#FFCC00"  # 黄色：重连中
STATUS_COLOR_DISCONNECTED: str = "#FF3333"  # 红色：断开连接

# ── 发送确认小字样式 ───────────────────────────────────────────────────────────

CONFIRM_COLOR: str = "#AAAAAA"   # 灰色小字，低调不抢主信息
CONFIRM_SIZE: int = 18
CONFIRM_DURATION: int = 2000     # 显示 2 秒后淡出

# ── 提醒样式配置字典 ───────────────────────────────────────────────────────────
#
# 每条配置的字段说明：
#   text     — 默认显示文本（可被运行时参数覆盖）
#   color    — 文字颜色，十六进制字符串
#   size     — 字号（像素点）
#   blink    — 是否启用闪烁动画
#   duration — 显示时长（毫秒），不含淡入淡出时间
#
ALERT_STYLES: dict[str, dict] = {
    # 指挥指令
    "cmd_charge": {
        "text": "进攻",
        "color": "#FF4444",
        "size": 60,
        "blink": True,
        "duration": 3000,
    },
    "cmd_defend": {
        "text": "防守",
        "color": "#4488FF",
        "size": 60,
        "blink": True,
        "duration": 3000,
    },
    "cmd_rally": {
        "text": "集合",
        "color": "#44FF44",
        "size": 60,
        "blink": False,
        "duration": 3000,
    },
    # 技能计时广播（仅颜色/字号/闪烁，文本由运行时生成）
    "skill_timer": {
        "color": "#00CCFF",    # 青色
        "size": 48,
        "blink": False,
    },
    # 计时警告（仅颜色/字号/闪烁，文本由运行时生成）
    "timer_boss": {
        "color": "#FF3333",
        "size": 60,
        "blink": True,
    },
    "timer_normal": {
        "color": "#FFCC00",
        "size": 48,
        "blink": False,
    },
    # 开团预警
    "alert_engage": {
        "color": "#FF8800",
        "size": 48,
        "blink": True,
    },
}

# ── 动画时长常量（毫秒） ─────────────────────────────────────────────────────────

FADE_IN_DURATION: int = 200    # 淡入时长
FADE_OUT_DURATION: int = 500   # 淡出时长

# 闪烁周期：亮/暗各半个周期
BLINK_PERIOD: int = 600        # 总周期毫秒（亮 300ms + 暗 300ms）

# ── 垂直排列间距 ───────────────────────────────────────────────────────────────

ALERT_VERTICAL_GAP: int = 10   # 多条提醒之间的像素间距


# ── 位置计算函数 ───────────────────────────────────────────────────────────────

def center_upper(screen_rect: QRect) -> QPoint:
    """
    返回屏幕 20% 高度处的水平居中坐标。

    用于指挥指令（进攻/防守/集合等），在顶部UI下方、视野上方。
    """
    x = screen_rect.center().x()
    y = screen_rect.top() + int(screen_rect.height() * 0.20)
    return QPoint(x, y)


def center(screen_rect: QRect) -> QPoint:
    """
    返回屏幕 28% 高度处的水平居中坐标。

    用于开团预警，在指挥指令下方。
    """
    x = screen_rect.center().x()
    y = screen_rect.top() + int(screen_rect.height() * 0.28)
    return QPoint(x, y)


def center_low(screen_rect: QRect) -> QPoint:
    """
    返回屏幕 36% 高度处的水平居中坐标。

    用于野怪/Boss刷新倒计时，在视野上半部分。
    """
    x = screen_rect.center().x()
    y = screen_rect.top() + int(screen_rect.height() * 0.36)
    return QPoint(x, y)
