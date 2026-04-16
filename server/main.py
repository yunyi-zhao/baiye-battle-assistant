# 服务端主入口
# 启动 WebSocket 服务器，监听 0.0.0.0:9600
#
# 连接生命周期：
# 1. WebSocket 握手成功 → 注册心跳 → 等待 JOIN 消息（10秒超时）
# 2. 收到 JOIN → 加入房间 → 广播 ROOM_STATE → 进入主消息循环
# 3. 收到任何消息 → touch 心跳 → 反序列化 → 路由
# 4. 连接断开（正常/异常）→ leave 房间 → 注销心跳 → 广播 ROOM_STATE

from __future__ import annotations

import asyncio
import json
import logging
import sys
from typing import Any

import websockets
from websockets.server import WebSocketServerProtocol

from shared.protocol import (
    SERVER_PORT,
    MessageType,
    JoinMessage,
    RoomStateMessage,
    RoomStatePayload,
    deserialize,
    serialize,
)
from server.room import RoomManager
from server.connection import ConnectionManager, _broadcast_to, _ws_id
from server.router import MessageRouter
from server.timer_engine import TimerEngine

# ── 日志配置 ──────────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] [%(levelname)s] [%(name)s] %(message)s",
    datefmt="%H:%M:%S",
    stream=sys.stdout,
)
logger = logging.getLogger(__name__)

# ── 全局单例（在 main() 中初始化） ────────────────────────────────────────────

room_manager: RoomManager
conn_manager: ConnectionManager
timer_engine: TimerEngine
router: MessageRouter

# 房间密码，空字符串表示不需要密码
_room_password: str = ""

# JOIN 消息等待超时（秒）
_JOIN_TIMEOUT: float = 10.0


# ── 广播工具 ──────────────────────────────────────────────────────────────────

async def broadcast_room_state() -> None:
    """向所有在线连接广播当前房间状态"""
    all_conns = room_manager.get_all_connections()
    if not all_conns:
        return

    state_dict = room_manager.get_online_list("all")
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


async def broadcast_all(json_str: str) -> None:
    """向所有在线连接广播消息（供 TimerEngine 使用）"""
    all_conns = room_manager.get_all_connections()
    if all_conns:
        await _broadcast_to(all_conns, json_str)


# ── 连接处理器 ────────────────────────────────────────────────────────────────

async def handle_connection(ws: WebSocketServerProtocol) -> None:
    """
    处理单个 WebSocket 连接的完整生命周期。
    此函数由 websockets.serve 为每个新连接创建一个 Task。
    """
    addr = _ws_id(ws)
    logger.info("新连接: %s", addr)

    # 注册心跳
    conn_manager.register(ws)

    try:
        # ── 阶段1：等待 JOIN 消息（10秒超时）────────────────────────────────
        try:
            raw = await asyncio.wait_for(ws.recv(), timeout=_JOIN_TIMEOUT)
        except asyncio.TimeoutError:
            logger.warning("%s 在 %.0f 秒内未发送 JOIN，断开连接", addr, _JOIN_TIMEOUT)
            return
        except websockets.ConnectionClosed:
            logger.info("%s 在 JOIN 握手阶段断开", addr)
            return

        # 更新心跳时间
        conn_manager.touch(ws)

        # 反序列化并验证是 JOIN 消息
        msg = deserialize(raw)
        if msg is None or msg.type != MessageType.JOIN:
            logger.warning(
                "%s 首条消息不是 JOIN（实际: %s），断开连接",
                addr,
                msg.type if msg else "解析失败",
            )
            return

        if not isinstance(msg, JoinMessage):
            logger.warning("%s JOIN 消息格式异常，断开连接", addr)
            return

        join_msg: JoinMessage = msg
        team = join_msg.team
        role = join_msg.payload.role
        name = join_msg.payload.name
        player_class = join_msg.payload.player_class
        squad = join_msg.payload.squad

        # ── 密码校验 ───────────────────────────────────────────────────────────
        if _room_password:  # 服务端设置了密码才校验
            client_password = join_msg.payload.password
            if client_password != _room_password:
                logger.warning(
                    "%s 密码错误（name=%s），拒绝加入并断开连接",
                    addr, name,
                )
                try:
                    await ws.close(4001, "密码错误")
                except Exception:
                    pass
                return

        # 加入房间
        success = room_manager.join(ws, team, role, name, player_class, squad=squad)
        if not success:
            logger.warning(
                "%s 加入失败（team=%s role=%s name=%s），断开连接",
                addr, team, role, name,
            )
            return

        logger.info(
            "%s 已加入：%s队 %s '%s'(%s)",
            addr, team, role, name, player_class,
        )

        # 广播更新后的房间状态
        await broadcast_room_state()

        # ── 阶段2：主消息循环 ─────────────────────────────────────────────────
        async for raw in ws:
            # 更新心跳活跃时间
            conn_manager.touch(ws)

            # 反序列化
            parsed = deserialize(raw)
            if parsed is None:
                logger.debug("%s 收到无法解析的消息，已忽略", addr)
                continue

            # 跳过再次收到的 JOIN 消息（不应发生，但防御性处理）
            if parsed.type == MessageType.JOIN:
                logger.debug("%s 在已加入状态发送了 JOIN，已忽略", addr)
                continue

            # LEAVE 消息：主动离开
            if parsed.type == MessageType.LEAVE:
                logger.info("%s 主动发送 LEAVE", addr)
                break

            # 其他消息路由
            await router.route(ws, parsed)

    except websockets.ConnectionClosed as exc:
        logger.info("%s 连接已关闭: code=%s reason=%s", addr, exc.code, exc.reason)
    except Exception as exc:
        logger.exception("%s 连接处理异常: %s", addr, exc)
    finally:
        # ── 清理 ──────────────────────────────────────────────────────────────
        conn_manager.unregister(ws)
        room_manager.leave(ws)
        logger.info("%s 连接已清理", addr)

        # 广播更新后的房间状态（只有该连接曾成功加入时才有意义，
        # 但即使没有加入也无害：get_all_connections() 不会包含已离开的连接）
        await broadcast_room_state()


# ── 主函数 ────────────────────────────────────────────────────────────────────

async def main(room_password: str = "") -> None:
    """服务端异步主函数"""
    global room_manager, conn_manager, timer_engine, router, _room_password

    # 设置房间密码
    _room_password = room_password
    if _room_password:
        logger.info("房间密码保护已启用")
    else:
        logger.info("房间密码保护未启用（无密码）")

    # 初始化各模块
    room_manager = RoomManager()
    timer_engine = TimerEngine(broadcast_callback=broadcast_all)
    conn_manager = ConnectionManager(room_manager)
    router = MessageRouter(room_manager, timer_engine)

    # 启动计时引擎（后台任务）
    asyncio.create_task(timer_engine.start())

    # 启动心跳管理器（后台任务）
    asyncio.create_task(conn_manager.start())

    # 启动 WebSocket 服务器
    logger.info("服务端启动，监听 0.0.0.0:%d", SERVER_PORT)
    async with websockets.serve(handle_connection, "0.0.0.0", SERVER_PORT):
        logger.info("等待连接中... 按 Ctrl+C 退出")
        await asyncio.Future()  # 永久阻塞，直到被中断


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("服务端已停止")
