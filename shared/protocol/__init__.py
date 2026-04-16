# 协议层公共接口导出
# 其他模块统一从此处 import，无需关心内部文件结构

from .constants import (
    SERVER_PORT,
    HEARTBEAT_INTERVAL,
    HEARTBEAT_TIMEOUT,
    TIMER_WARN_ADVANCE,
    OCR_REPORT_INTERVAL,
    SPAWN_SCHEDULE,
    TEAMS,
    ROLES,
    PLAYER_CLASSES,
)

from .messages import (
    MessageType,
    BaseMessage,
    JoinPayload,
    JoinMessage,
    LeaveMessage,
    HeartbeatMessage,
    HeartbeatAckMessage,
    CommandPayload,
    CommandMessage,
    AlertPayload,
    AlertMessage,
    SkillTimerPayload,
    SkillTimerMessage,
    TimerSyncPayload,
    TimerSyncMessage,
    TimerWarnPayload,
    TimerWarnMessage,
    MemberInfo,
    RoomStatePayload,
    RoomStateMessage,
)

from .serializer import (
    serialize,
    deserialize,
    MESSAGE_TYPE_MAP,
)

__all__ = [
    # 常量
    "SERVER_PORT",
    "HEARTBEAT_INTERVAL",
    "HEARTBEAT_TIMEOUT",
    "TIMER_WARN_ADVANCE",
    "OCR_REPORT_INTERVAL",
    "SPAWN_SCHEDULE",
    "TEAMS",
    "ROLES",
    "PLAYER_CLASSES",
    # 枚举
    "MessageType",
    # 消息基类
    "BaseMessage",
    # 连接管理
    "JoinPayload",
    "JoinMessage",
    "LeaveMessage",
    "HeartbeatMessage",
    "HeartbeatAckMessage",
    # 指挥指令
    "CommandPayload",
    "CommandMessage",
    # 职业预警
    "AlertPayload",
    "AlertMessage",
    # 技能计时广播
    "SkillTimerPayload",
    "SkillTimerMessage",
    # 计时系统
    "TimerSyncPayload",
    "TimerSyncMessage",
    "TimerWarnPayload",
    "TimerWarnMessage",
    # 房间状态
    "MemberInfo",
    "RoomStatePayload",
    "RoomStateMessage",
    # 序列化工具
    "serialize",
    "deserialize",
    "MESSAGE_TYPE_MAP",
]
