# 消息路由模块
# 根据消息类型和发送者权限，决定转发目标或执行服务端逻辑
#
# 路由规则：
# | 消息类型     | 发送者要求      | 转发目标                        |
# |-------------|---------------|-------------------------------|
# | CMD_*       | 必须是 commander | 同队全员（含自己）               |
# | ALERT_*     | 任何成员        | 同队全员（含自己）               |
# | SKILL_*     | 任何成员        | 同队全员（含自己）               |
# | TIMER_SYNC  | commander      | 不转发，服务端处理（更新计时引擎） |
# | TIMER_WARN  | 服务端生成      | 全部两队所有人（由计时引擎广播）   |
# | HEARTBEAT   | 任何人          | 回复 HEARTBEAT_ACK 给发送者     |
# | JOIN/LEAVE  | 任何人          | 由 main.py 专门处理             |

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Any

from shared.protocol import (
    MessageType,
    BaseMessage,
    CommandMessage,
    AlertMessage,
    TimerSyncMessage,
    HeartbeatAckMessage,
    RoomStateMessage,
    RoomStatePayload,
    serialize,
)

if TYPE_CHECKING:
    from server.room import RoomManager
    from server.timer_engine import TimerEngine

logger = logging.getLogger(__name__)

# CMD_* 消息类型集合
_CMD_TYPES: frozenset[MessageType] = frozenset({
    MessageType.CMD_CHARGE,
    MessageType.CMD_DEFEND,
    MessageType.CMD_RALLY,
})

# ALERT_* 消息类型集合
_ALERT_TYPES: frozenset[MessageType] = frozenset({
    MessageType.ALERT_ENGAGE,
})

# SKILL_* 消息类型集合（任何成员可发送，转发给同队全员）
_SKILL_TYPES: frozenset[MessageType] = frozenset({
    MessageType.SKILL_TIMER,
})


class MessageRouter:
    """
    消息路由器，依赖 RoomManager 做权限校验和目标查找，
    依赖 TimerEngine 处理 TIMER_SYNC。
    """

    def __init__(
        self,
        room_manager: "RoomManager",
        timer_engine: "TimerEngine",
    ) -> None:
        self._rooms = room_manager
        self._timer = timer_engine

    async def route(self, ws: Any, msg: BaseMessage) -> None:
        """
        路由入口：根据消息类型分发到对应的处理函数。

        Args:
            ws:  消息来源的 WebSocket 连接
            msg: 已反序列化的消息对象
        """
        mtype = msg.type

        if mtype in _CMD_TYPES:
            await self._handle_command(ws, msg)

        elif mtype in _ALERT_TYPES:
            await self._handle_alert(ws, msg)

        elif mtype in _SKILL_TYPES:
            await self._handle_skill(ws, msg)

        elif mtype == MessageType.TIMER_SYNC:
            await self._handle_timer_sync(ws, msg)

        elif mtype == MessageType.HEARTBEAT:
            await self._handle_heartbeat(ws, msg)

        elif mtype in (MessageType.JOIN, MessageType.LEAVE,
                       MessageType.HEARTBEAT_ACK, MessageType.ROOM_STATE,
                       MessageType.TIMER_WARN):
            # JOIN/LEAVE 由 main.py 专门处理，不进入路由
            # HEARTBEAT_ACK、ROOM_STATE、TIMER_WARN 是服务端下行消息，
            # 客户端不应上行发送，忽略并记录
            logger.debug("收到不应由客户端发送的消息类型 '%s'，已忽略", mtype)

        else:
            logger.warning("未知消息类型 '%s'，已忽略", mtype)

    # ── 处理函数 ──────────────────────────────────────────────────────────────

    async def _handle_command(self, ws: Any, msg: BaseMessage) -> None:
        """
        处理 CMD_* 消息。
        权限校验：发送者必须是 commander；否则忽略并记录日志。
        转发目标：同队全员（含自己）。
        """
        if not self._rooms.is_commander(ws):
            room = self._rooms.get_room(ws)
            team = room.team if room else "未知"
            sender_name = msg.sender
            logger.warning(
                "权限拒绝：非指挥 '%s'(%s队) 尝试发送 %s，已忽略",
                sender_name,
                team,
                msg.type,
            )
            return

        room = self._rooms.get_room(ws)
        if room is None:
            logger.warning("CMD消息发送者不在任何房间，已忽略: %s", msg.type)
            return

        team_conns = self._rooms.get_team_connections(room.team)
        json_str = serialize(msg)
        logger.info(
            "[%s队] 指挥 '%s' 发送 %s，转发给 %d 人",
            room.team,
            msg.sender,
            msg.type,
            len(team_conns),
        )
        await _broadcast_to(team_conns, json_str)

    async def _handle_alert(self, ws: Any, msg: BaseMessage) -> None:
        """
        处理 ALERT_* 消息。
        任何成员均可发送；转发给同队全员（含自己）。
        """
        room = self._rooms.get_room(ws)
        if room is None:
            logger.warning("ALERT消息发送者不在任何房间，已忽略: %s", msg.type)
            return

        team_conns = self._rooms.get_team_connections(room.team)
        json_str = serialize(msg)
        logger.info(
            "[%s队] '%s' 发送 %s，转发给 %d 人",
            room.team,
            msg.sender,
            msg.type,
            len(team_conns),
        )
        await _broadcast_to(team_conns, json_str)

    async def _handle_skill(self, ws: Any, msg: BaseMessage) -> None:
        """
        处理 SKILL_* 消息（技能配合提醒）。
        任何成员均可发送；转发给同队全员（含自己）。
        """
        room = self._rooms.get_room(ws)
        if room is None:
            logger.warning("SKILL消息发送者不在任何房间，已忽略: %s", msg.type)
            return

        team_conns = self._rooms.get_team_connections(room.team)
        json_str = serialize(msg)
        logger.info(
            "[%s队] '%s' 发送 %s，转发给 %d 人",
            room.team,
            msg.sender,
            msg.type,
            len(team_conns),
        )
        await _broadcast_to(team_conns, json_str)

    async def _handle_timer_sync(self, ws: Any, msg: BaseMessage) -> None:
        """
        处理 TIMER_SYNC 消息（OCR上报）。
        只接受 commander 发送；更新计时引擎，不转发。
        """
        if not self._rooms.is_commander(ws):
            logger.warning(
                "权限拒绝：非指挥 '%s' 尝试发送 TIMER_SYNC，已忽略",
                msg.sender,
            )
            return

        if not isinstance(msg, TimerSyncMessage):
            logger.warning("TIMER_SYNC 消息类型不匹配，已忽略")
            return

        game_seconds = msg.payload.game_seconds
        logger.debug(
            "收到 TIMER_SYNC：游戏时间 = %s（来自 '%s'）",
            _fmt_seconds(game_seconds),
            msg.sender,
        )
        self._timer.update_from_ocr(game_seconds)

    async def _handle_heartbeat(self, ws: Any, msg: BaseMessage) -> None:
        """
        处理 HEARTBEAT 消息。
        回复 HEARTBEAT_ACK 给发送者。
        """
        ack = HeartbeatAckMessage(
            type=MessageType.HEARTBEAT_ACK,
            team=msg.team,
            sender="server",
        )
        json_str = serialize(ack)
        try:
            await ws.send(json_str)
        except Exception as exc:
            logger.debug("回复 HEARTBEAT_ACK 失败（连接可能已断开）: %s", exc)


# ── 工具函数 ───────────────────────────────────────────────────────────────────

def _fmt_seconds(seconds: float) -> str:
    """将秒数格式化为 MM:SS，用于日志输出"""
    s = max(0, int(round(seconds)))
    return f"{s // 60:02d}:{s % 60:02d}"


async def _broadcast_to(conns: list, json_str: str) -> None:
    """
    并发向多个连接发送消息。
    单个连接 send 失败不影响其他连接。
    """
    async def _safe_send(ws: Any) -> None:
        try:
            await ws.send(json_str)
        except Exception as exc:
            logger.debug("发送失败（已忽略）: %s", exc)

    await asyncio.gather(*(_safe_send(ws) for ws in conns))
