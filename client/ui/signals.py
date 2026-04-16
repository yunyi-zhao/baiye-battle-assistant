"""
Qt Signal 定义模块。

AppSignals 充当网络线程与 Qt 主线程之间的信号桥接。
网络层回调运行在 asyncio 线程，直接操作 Qt Widget 会崩溃；
通过 emit 信号的方式，Qt 事件系统会自动在主线程中回调槽函数。

使用方式：
    signals = AppSignals()
    network.on_message(lambda msg: signals.command_received.emit(...))
    overlay = OverlayWindow(signals)   # 内部 connect 信号到槽
"""

from PyQt6.QtCore import QObject, pyqtSignal


class AppSignals(QObject):
    """
    网络线程 → UI 线程的信号桥接对象。

    所有字段均为 pyqtSignal，emit 调用线程安全，
    槽函数始终在主线程中被调用。
    """

    # 收到指挥指令（CMD_CHARGE / CMD_DEFEND / CMD_RALLY）
    # 参数：(message_type, action_text)
    #   message_type — MessageType 枚举值的字符串形式，如 "cmd_charge"
    #   action_text  — payload.action 字段，如 "进攻"
    command_received = pyqtSignal(str, str)

    # 收到野怪刷新计时提醒（TIMER_WARN）
    # 参数：(boss, normal, spawn_time, seconds_left, label)
    #   boss         — 本次是否包含 Boss
    #   normal       — 本次是否包含普通野怪
    #   spawn_time   — 刷新时间点字符串，如 "15:00"
    #   seconds_left — 距刷新剩余秒数
    #   label        — 人类可读文本，如 "15分钟Boss+野怪"
    timer_warn_received = pyqtSignal(bool, bool, str, int, str)

    # 收到职业开团预警（ALERT_ENGAGE）
    # 参数：(player_class, countdown)
    #   player_class — 发出预警的职业，如 "陌刀"
    #   countdown    — 预警倒计时秒数
    alert_received = pyqtSignal(str, int)

    # 连接状态变更
    # 参数：status — "connected" | "reconnecting" | "disconnected"
    status_changed = pyqtSignal(str)

    # 房间状态更新（ROOM_STATE）
    # 参数：state_dict — RoomStatePayload 的 dict 表示
    room_state_updated = pyqtSignal(dict)

    # 收到技能计时广播（SKILL_TIMER）
    # 参数：(sender_info, skill_name, duration)
    #   sender_info — 发送者信息，格式如 "玩家名(职业)"
    #   skill_name  — 技能名称，如 "真气护盾"
    #   duration    — 持续时间秒数
    skill_timer_received = pyqtSignal(str, str, int)

    # 本地发送确认反馈（快捷键触发后立刻显示，无需等服务器回包）
    # 参数：text — 确认文本，如 "已发送：进攻"
    send_confirmed = pyqtSignal(str)

    # 请求退出应用（Ctrl+Shift+Q 触发）
    quit_requested = pyqtSignal()
