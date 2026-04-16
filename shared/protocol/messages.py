# 协议消息类型定义
# 使用 Pydantic v2 确保序列化/反序列化的类型安全
# 每个消息必须包含 type, team, sender, timestamp 四个基础字段

import time
from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field


class MessageType(str, Enum):
    """消息类型枚举，继承 str 以便直接 JSON 序列化为字符串"""

    # 连接管理
    JOIN = "join"
    LEAVE = "leave"
    HEARTBEAT = "heartbeat"
    HEARTBEAT_ACK = "hb_ack"

    # 指挥指令（仅 commander 角色可发送）
    CMD_CHARGE = "cmd_charge"      # 进攻
    CMD_DEFEND = "cmd_defend"      # 防守
    CMD_RALLY = "cmd_rally"        # 集合

    # 职业预警（特定职业可发，如陌刀开团预警）
    ALERT_ENGAGE = "alert_engage"

    # 技能计时广播（任何成员可发，转发给同队全员）
    SKILL_TIMER = "skill_timer"

    # 计时系统
    TIMER_SYNC = "timer_sync"      # 客户端OCR上报游戏当前时间
    TIMER_WARN = "timer_warn"      # 服务端广播野怪刷新预警

    # 房间状态
    ROOM_STATE = "room_state"      # 服务端广播当前在线列表


class BaseMessage(BaseModel):
    """所有消息的基类，定义必须携带的公共字段"""

    type: MessageType
    team: str                                      # "attack" | "defense" | "all"（服务端广播时使用）
    sender: str                                    # 发送者昵称，服务端发送时为 "server"
    timestamp: float = Field(default_factory=time.time)  # Unix时间戳，秒


# ── 连接管理消息 ──────────────────────────────────────────────────────────────

class JoinPayload(BaseModel):
    """加入房间时携带的个人信息"""
    role: str           # "commander" | "member"
    name: str           # 玩家昵称
    player_class: str   # 游戏职业，如 "陌刀"、"通用"
    password: str = ""  # 房间密码，默认空字符串表示不需要密码
    squad: int = 1      # 小队编号，从1开始


class JoinMessage(BaseMessage):
    """客户端加入房间时发送，WebSocket握手后的第一条消息"""
    type: MessageType = MessageType.JOIN
    payload: JoinPayload


class LeaveMessage(BaseMessage):
    """客户端主动离开时发送"""
    type: MessageType = MessageType.LEAVE


class HeartbeatMessage(BaseMessage):
    """客户端定时发送心跳，保持连接活跃"""
    type: MessageType = MessageType.HEARTBEAT


class HeartbeatAckMessage(BaseMessage):
    """服务端回复心跳确认"""
    type: MessageType = MessageType.HEARTBEAT_ACK


# ── 指挥指令消息 ──────────────────────────────────────────────────────────────

class CommandPayload(BaseModel):
    """指挥指令的附加信息"""
    action: str                      # 指令动作描述，如 "全员进攻"
    target: Optional[str] = None     # 可选目标（保留字段，供扩展使用）


class CommandMessage(BaseMessage):
    """
    指挥指令消息，涵盖所有 CMD_* 类型。
    服务端校验发送者必须是 commander，否则忽略。
    """
    type: MessageType   # CMD_CHARGE | CMD_DEFEND | CMD_RALLY
    payload: CommandPayload


# ── 职业预警消息 ──────────────────────────────────────────────────────────────

class AlertPayload(BaseModel):
    """职业预警的附加信息"""
    player_class: str   # 发出预警的职业，如 "陌刀"
    countdown: int      # 倒计时秒数，如开团预警5秒后进攻


class AlertMessage(BaseMessage):
    """职业预警消息，由特定职业玩家发送"""
    type: MessageType = MessageType.ALERT_ENGAGE
    payload: AlertPayload


# ── 技能计时广播消息 ──────────────────────────────────────────────────────────

class SkillTimerPayload(BaseModel):
    """技能计时负载"""
    skill_name: str = "技能"        # 显示名称（玩家自定义）
    duration: int = 9               # 持续时间秒数
    player_class: str = "通用"      # 玩家职业（用于显示）


class SkillTimerMessage(BaseMessage):
    """技能计时广播消息"""
    type: MessageType = MessageType.SKILL_TIMER
    payload: SkillTimerPayload = Field(default_factory=SkillTimerPayload)


# ── 计时系统消息 ──────────────────────────────────────────────────────────────

class TimerSyncPayload(BaseModel):
    """OCR识别到的游戏时间"""
    game_seconds: float   # 游戏倒计时剩余秒数，如 "15:30" 对应 930.0


class TimerSyncMessage(BaseMessage):
    """
    客户端指挥端OCR识别游戏时间后上报给服务端。
    服务端用此数据校准本地计时器，不转发给其他客户端。
    """
    type: MessageType = MessageType.TIMER_SYNC
    payload: TimerSyncPayload


class TimerWarnPayload(BaseModel):
    """野怪刷新提醒的详细信息"""
    boss: bool          # 本次刷新是否包含Boss
    normal: bool        # 本次刷新是否包含普通野怪
    spawn_time: str     # 刷新时间点，格式 "MM:SS"，如 "15:00"
    seconds_left: int   # 距离刷新还剩多少秒（通常为 TIMER_WARN_ADVANCE = 30）
    label: str          # 人类可读的提醒文本，如 "15分钟Boss+野怪"


class TimerWarnMessage(BaseMessage):
    """
    服务端计时引擎在野怪刷新前 TIMER_WARN_ADVANCE 秒广播给全体玩家。
    team 字段为 "all" 表示两队都要收到。
    """
    type: MessageType = MessageType.TIMER_WARN
    payload: TimerWarnPayload


# ── 房间状态消息 ──────────────────────────────────────────────────────────────

class MemberInfo(BaseModel):
    """单个在线成员的信息快照"""
    name: str
    team: str
    role: str
    player_class: str
    squad: int = 1  # 小队编号，从1开始


class RoomStatePayload(BaseModel):
    """当前房间在线状态快照"""
    attack_count: int                       # 攻击队在线人数
    defense_count: int                      # 防守队在线人数
    attack_commander: Optional[str] = None  # 攻击队指挥昵称，无指挥则为 None
    defense_commander: Optional[str] = None # 防守队指挥昵称，无指挥则为 None
    members: list[MemberInfo] = Field(default_factory=list)  # 全体在线成员列表


class RoomStateMessage(BaseMessage):
    """
    服务端在有人加入/离开时广播，或客户端请求时回复。
    让所有人了解当前队伍人数和指挥是否在线。
    """
    type: MessageType = MessageType.ROOM_STATE
    payload: RoomStatePayload
