# 连接管理模块
# 负责心跳检测、掉线判定与处理

from __future__ import annotations

import asyncio
import logging
import time
from typing import TYPE_CHECKING, Any

from shared.protocol import (
    HEARTBEAT_INTERVAL,
    HEARTBEAT_TIMEOUT,
    MessageType,
    HeartbeatAckMessage,
    RoomStateMessage,
    RoomStatePayload,
    MemberInfo,
    serialize,
)

if TYPE_CHECKING:
    from server.room import RoomManager

logger = logging.getLogger(__name__)


class ConnectionManager:
    """
    管理所有活跃连接的心跳状态。

    - 每 HEARTBEAT_INTERVAL 秒向所有连接发送 HEARTBEAT 消息
    - 超过 HEARTBEAT_TIMEOUT 秒未收到任何消息（包括心跳回复）的连接视为掉线
    - 掉线后从房间移除并广播更新后的 ROOM_STATE
    """

    def __init__(self, room_manager: "RoomManager") -> None:
        self._rooms = room_manager
        # ws -> 最后一次收到任何消息的 monotonic 时间戳
        self._last_seen: dict[Any, float] = {}

    # ── 外部接口 ──────────────────────────────────────────────────────────────

    def register(self, ws: Any) -> None:
        """注册新连接，初始化心跳计时"""
        self._last_seen[ws] = time.monotonic()
        logger.debug("连接已注册: %s", _ws_id(ws))

    def unregister(self, ws: Any) -> None:
        """注销连接，清除心跳记录"""
        self._last_seen.pop(ws, None)
        logger.debug("连接已注销: %s", _ws_id(ws))

    def touch(self, ws: Any) -> None:
        """更新连接的最后活跃时间（收到任何消息时调用）"""
        self._last_seen[ws] = time.monotonic()

    async def start(self) -> None:
        """
        在 asyncio 事件循环中启动心跳循环。
        每 HEARTBEAT_INTERVAL 秒执行一轮：
        1. 向所有连接发送 HEARTBEAT
        2. 检测超时连接并踢出
        """
        logger.info("心跳管理器已启动（间隔=%ds，超时=%ds）", HEARTBEAT_INTERVAL, HEARTBEAT_TIMEOUT)
        while True:
            await asyncio.sleep(HEARTBEAT_INTERVAL)
            await self._beat()

    # ── 内部逻辑 ──────────────────────────────────────────────────────────────

    async def _beat(self) -> None:
        """执行单轮心跳：发送 HEARTBEAT 并检测超时"""
        now = time.monotonic()
        all_conns = list(self._last_seen.keys())

        # 1. 找出超时连接
        timed_out = [
            ws for ws in all_conns
            if now - self._last_seen.get(ws, now) > HEARTBEAT_TIMEOUT
        ]

        # 2. 踢出超时连接
        for ws in timed_out:
            logger.warning(
                "连接 %s 超过 %d 秒无响应，视为掉线",
                _ws_id(ws),
                HEARTBEAT_TIMEOUT,
            )
            await self._handle_disconnect(ws)

        # 3. 向剩余连接发送心跳
        active_conns = [ws for ws in all_conns if ws not in timed_out]
        if active_conns:
            hb_msg = HeartbeatAckMessage(
                type=MessageType.HEARTBEAT_ACK,
                team="all",
                sender="server",
            )
            # 注意：此处发送的是 HEARTBEAT（ping），客户端回复 HEARTBEAT_ACK
            # 按协议设计，服务端主动发送的心跳复用 HeartbeatAckMessage 类型
            # 实际上应发送 HeartbeatMessage，但协议中无 sender="server" 的专用类
            # 这里发送 hb_ack 作为服务端 ping，客户端收到后更新活跃时间即可
            from shared.protocol import HeartbeatMessage
            ping_msg = HeartbeatMessage(
                type=MessageType.HEARTBEAT,
                team="all",
                sender="server",
            )
            json_str = serialize(ping_msg)
            await _broadcast_to(active_conns, json_str)

    async def _handle_disconnect(self, ws: Any) -> None:
        """
        处理掉线：
        1. 关闭 WebSocket 连接
        2. 注销心跳记录
        3. 从房间移除
        4. 广播更新后的 ROOM_STATE
        """
        # 注销心跳（防止重复处理）
        self.unregister(ws)

        # 从房间移除
        self._rooms.leave(ws)

        # 尝试关闭底层连接（可能已断开，忽略异常）
        try:
            await ws.close()
        except Exception:
            pass

        # 广播最新房间状态
        await self._broadcast_room_state()

    async def _broadcast_room_state(self) -> None:
        """向所有在线连接广播当前房间状态"""
        all_conns = self._rooms.get_all_connections()
        if not all_conns:
            return

        state_dict = self._rooms.get_online_list("all")
        payload = RoomStatePayload(**state_dict)
        msg = RoomStateMessage(
            type=MessageType.ROOM_STATE,
            team="all",
            sender="server",
            payload=payload,
        )
        json_str = serialize(msg)
        logger.info(
            "广播 ROOM_STATE：攻%d人 防%d人",
            payload.attack_count,
            payload.defense_count,
        )
        await _broadcast_to(all_conns, json_str)


# ── 工具函数 ───────────────────────────────────────────────────────────────────

def _ws_id(ws: Any) -> str:
    """返回连接的可读标识，用于日志"""
    try:
        remote = ws.remote_address
        return f"{remote[0]}:{remote[1]}" if remote else repr(ws)
    except Exception:
        return repr(ws)


async def _broadcast_to(conns: list, json_str: str) -> None:
    """
    并发向多个连接发送消息。
    单个连接 send 失败不影响其他连接。
    """
    async def _safe_send(ws: Any) -> None:
        try:
            await ws.send(json_str)
        except Exception as exc:
            logger.debug("向 %s 发送失败（已忽略）: %s", _ws_id(ws), exc)

    await asyncio.gather(*(_safe_send(ws) for ws in conns))
