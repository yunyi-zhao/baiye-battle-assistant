# 协议序列化/反序列化工具
# 提供 serialize / deserialize 两个公共函数，是消息传输的统一入口
# 内部通过 MESSAGE_TYPE_MAP 将 MessageType 枚举值映射到对应的 Pydantic 模型类

import json
import logging
from typing import Optional

from .messages import (
    BaseMessage,
    MessageType,
    JoinMessage,
    LeaveMessage,
    HeartbeatMessage,
    HeartbeatAckMessage,
    CommandMessage,
    AlertMessage,
    SkillTimerMessage,
    TimerSyncMessage,
    TimerWarnMessage,
    RoomStateMessage,
)

logger = logging.getLogger(__name__)

# MessageType -> Pydantic 模型类的映射表
# 反序列化时通过 JSON 中的 "type" 字段查表，确定用哪个模型解析
MESSAGE_TYPE_MAP: dict[MessageType, type[BaseMessage]] = {
    MessageType.JOIN:           JoinMessage,
    MessageType.LEAVE:          LeaveMessage,
    MessageType.HEARTBEAT:      HeartbeatMessage,
    MessageType.HEARTBEAT_ACK:  HeartbeatAckMessage,

    # 所有指挥指令共用同一个 CommandMessage 模型
    MessageType.CMD_CHARGE:     CommandMessage,
    MessageType.CMD_DEFEND:     CommandMessage,
    MessageType.CMD_RALLY:      CommandMessage,

    MessageType.ALERT_ENGAGE:   AlertMessage,

    MessageType.SKILL_TIMER:    SkillTimerMessage,

    MessageType.TIMER_SYNC:     TimerSyncMessage,
    MessageType.TIMER_WARN:     TimerWarnMessage,

    MessageType.ROOM_STATE:     RoomStateMessage,
}


def serialize(msg: BaseMessage) -> str:
    """
    将 Pydantic 消息对象序列化为 JSON 字符串。

    使用 model_dump(mode="json") 确保枚举值输出为字符串，
    而非 Python 枚举对象，符合 JSON 规范。

    Args:
        msg: 任意继承自 BaseMessage 的消息对象

    Returns:
        JSON 字符串，可直接通过 WebSocket 发送
    """
    return msg.model_dump_json()


def deserialize(data: str) -> Optional[BaseMessage]:
    """
    将 JSON 字符串反序列化为对应的 Pydantic 消息对象。

    解析流程：
    1. 解析 JSON，提取 "type" 字段
    2. 通过 MESSAGE_TYPE_MAP 查找对应的模型类
    3. 用该模型类解析完整 JSON，进行字段校验

    Args:
        data: 从 WebSocket 收到的原始 JSON 字符串

    Returns:
        对应的消息对象；解析失败时返回 None（不抛出异常）
    """
    # 第一步：解析原始 JSON，提取 type 字段
    try:
        raw: dict = json.loads(data)
    except json.JSONDecodeError as exc:
        logger.warning("JSON解析失败，非法消息被丢弃: %s | 原始数据: %.200s", exc, data)
        return None

    # 第二步：提取并校验 type 字段
    raw_type = raw.get("type")
    if raw_type is None:
        logger.warning("消息缺少 'type' 字段，被丢弃: %.200s", data)
        return None

    try:
        msg_type = MessageType(raw_type)
    except ValueError:
        logger.warning("未知消息类型 '%s'，被丢弃: %.200s", raw_type, data)
        return None

    # 第三步：查表，找到对应的 Pydantic 模型类
    model_class = MESSAGE_TYPE_MAP.get(msg_type)
    if model_class is None:
        # 理论上不会走到这里，因为 MessageType 枚举和映射表是同步维护的
        logger.error("消息类型 '%s' 在 MESSAGE_TYPE_MAP 中无对应模型，被丢弃", msg_type)
        return None

    # 第四步：用 Pydantic 模型解析并校验字段
    try:
        return model_class.model_validate(raw)
    except Exception as exc:
        logger.warning(
            "消息字段校验失败，类型=%s，错误=%s | 原始数据: %.200s",
            msg_type, exc, data
        )
        return None
