"""
WebSocket 客户端核心模块。

ClientNetwork 运行在独立的 asyncio 事件循环中（与 PyQt6 UI 线程分离），
对外暴露回调注册接口，上层模块（Overlay、Hotkeys）通过回调接收消息和状态变更。
"""

import asyncio
import logging
import time
from collections.abc import Callable
from typing import Optional

import websockets
from websockets.exceptions import ConnectionClosed, WebSocketException

from shared.protocol import (
    BaseMessage,
    HeartbeatMessage,
    JoinMessage,
    JoinPayload,
    LeaveMessage,
    MessageType,
    deserialize,
    serialize,
    HEARTBEAT_INTERVAL,
    HEARTBEAT_TIMEOUT,
)
from .reconnect import ReconnectPolicy

logger = logging.getLogger(__name__)

# 连接状态常量，传递给 on_status_change 回调
STATUS_CONNECTED = "connected"
STATUS_RECONNECTING = "reconnecting"
STATUS_DISCONNECTED = "disconnected"
STATUS_AUTH_FAILED = "auth_failed"


class ClientNetwork:
    """
    WebSocket 客户端，提供连接管理和消息收发。

    运行在独立的 asyncio 事件循环中（与 PyQt6 UI 线程分离）。
    上层模块通过 on_message / on_status_change 注册回调来获取消息和状态。

    线程安全说明：
    - 所有 async 方法必须在同一个 asyncio 事件循环中调用
    - 回调函数在 asyncio 线程中被触发，不可直接操作 Qt Widget
    """

    def __init__(self) -> None:
        # WebSocket 连接对象，未连接时为 None
        self._ws: Optional[websockets.WebSocketClientProtocol] = None

        # 上层注册的回调列表
        self._message_callbacks: list[Callable[[BaseMessage], None]] = []
        self._status_callbacks: list[Callable[[str], None]] = []

        # 连接状态标志
        self._connected: bool = False

        # 是否应该继续运行（主动断开时设置为 False，阻止自动重连）
        self._running: bool = False

        # 认证失败标志（密码错误时置 True，阻止自动重连）
        self._auth_failed: bool = False

        # 保存连接参数，用于断线重连时重新加入
        self._server_url: str = ""
        self._team: str = ""
        self._name: str = ""
        self._role: str = ""
        self._player_class: str = ""
        self._password: str = ""
        self._squad: int = 1

        # 心跳相关：记录最后一次收到 HEARTBEAT_ACK 的时间戳
        self._last_ack_time: float = 0.0

        # 重连策略
        self._reconnect_policy: ReconnectPolicy = ReconnectPolicy()

        # 内部任务句柄，用于取消
        self._recv_task: Optional[asyncio.Task] = None
        self._heartbeat_task: Optional[asyncio.Task] = None

    # ── 公共接口 ──────────────────────────────────────────────────────────────

    async def connect(
        self,
        server_url: str,
        team: str,
        name: str,
        role: str,
        player_class: str,
        password: str = "",
        squad: int = 1,
    ) -> bool:
        """
        连接服务端并发送 JoinMessage。

        成功返回 True，失败返回 False。
        连接成功后会自动启动接收循环和心跳循环。
        断线后会按重连策略自动重连，无需上层再次调用。

        Args:
            server_url:   服务端 WebSocket 地址，如 "ws://192.168.1.1:9600"
            team:         队伍标识 "attack" | "defense"
            name:         玩家昵称
            role:         角色 "commander" | "member"
            player_class: 游戏职业，如 "陌刀"、"通用"
            password:     房间密码，默认空字符串表示无密码
            squad:        小队编号，从1开始，默认1
        """
        # 保存参数用于重连
        self._server_url = server_url
        self._team = team
        self._name = name
        self._role = role
        self._player_class = player_class
        self._password = password
        self._squad = squad
        self._running = True
        self._auth_failed = False

        return await self._do_connect()

    async def send(self, message: BaseMessage) -> bool:
        """
        发送消息到服务端。

        连接未建立或已断开时返回 False，消息被丢弃（不入队）。
        发送失败时捕获异常并返回 False，不向上层抛出。

        Args:
            message: 任意继承自 BaseMessage 的消息对象

        Returns:
            True 表示发送成功，False 表示连接不可用或发送失败
        """
        if not self._connected or self._ws is None:
            logger.warning("发送失败：当前未连接，消息丢弃 type=%s", message.type)
            return False

        try:
            data = serialize(message)
            await self._ws.send(data)
            logger.debug("消息已发送 type=%s len=%d", message.type, len(data))
            return True
        except ConnectionClosed:
            logger.warning("发送失败：连接已关闭 type=%s", message.type)
            self._connected = False
            return False
        except Exception as exc:
            logger.error("发送异常 type=%s error=%s", message.type, exc)
            return False

    def on_message(self, callback: Callable[[BaseMessage], None]) -> None:
        """
        注册消息回调。

        收到服务端消息并反序列化成功后，依次触发所有已注册的回调。
        回调在 asyncio 线程中执行，不可直接操作 Qt Widget。

        Args:
            callback: 接受一个 BaseMessage 参数的可调用对象
        """
        self._message_callbacks.append(callback)

    def on_status_change(self, callback: Callable[[str], None]) -> None:
        """
        注册连接状态变更回调。

        状态值为以下三种之一：
        - "connected"     — 连接建立并完成 JoinMessage 握手
        - "reconnecting"  — 连接断开，正在尝试重连
        - "disconnected"  — 主动断开或重连放弃（当前实现永不放弃）

        Args:
            callback: 接受一个 str 状态值的可调用对象
        """
        self._status_callbacks.append(callback)

    async def disconnect(self) -> None:
        """
        主动断开连接。

        发送 LeaveMessage 后关闭 WebSocket，取消内部任务。
        设置 _running=False 阻止自动重连。
        """
        logger.info("主动断开连接")
        self._running = False

        # 尽力发送 LeaveMessage，失败时忽略
        if self._connected and self._ws is not None:
            try:
                leave_msg = LeaveMessage(
                    team=self._team,
                    sender=self._name,
                )
                await self._ws.send(serialize(leave_msg))
            except Exception as exc:
                logger.debug("发送 LeaveMessage 失败（可忽略）: %s", exc)

        await self._close_connection()
        self._notify_status(STATUS_DISCONNECTED)

    @property
    def is_connected(self) -> bool:
        """当前是否已连接（只读属性）。"""
        return self._connected

    # ── 内部连接管理 ──────────────────────────────────────────────────────────

    async def _do_connect(self) -> bool:
        """
        执行一次实际的 WebSocket 连接尝试。

        成功时：发送 JoinMessage，启动接收和心跳任务，返回 True。
        失败时：返回 False，由调用方决定是否重连。
        """
        try:
            logger.info("正在连接服务端: %s", self._server_url)
            self._ws = await websockets.connect(
                self._server_url,
                open_timeout=10,       # 连接超时 10 秒
                close_timeout=5,       # 关闭超时 5 秒
                ping_interval=None,    # 禁用 websockets 内置 ping，改用自定义心跳
                ping_timeout=None,
            )
        except (OSError, WebSocketException, asyncio.TimeoutError) as exc:
            logger.warning("连接失败: %s", exc)
            return False
        except Exception as exc:
            logger.error("连接时发生未预期异常: %s", exc)
            return False

        # 连接建立，发送 JoinMessage
        join_ok = await self._send_join()
        if not join_ok:
            await self._close_connection()
            return False

        # 等待服务端响应：ROOM_STATE 表示加入成功，连接关闭表示被拒绝（密码错误等）
        try:
            resp = await asyncio.wait_for(self._ws.recv(), timeout=5.0)
            from shared.protocol import deserialize as _deser
            resp_msg = _deser(resp)
            if resp_msg is None:
                logger.warning("服务端响应无法解析，断开连接")
                await self._close_connection()
                return False
            # 把第一条响应消息分发给回调
            self._notify_message(resp_msg)
        except asyncio.TimeoutError:
            logger.warning("等待服务端确认超时")
            await self._close_connection()
            return False
        except ConnectionClosed as exc:
            # 服务端主动关闭——可能是密码错误
            if exc.rcvd and exc.rcvd.code == 4001:
                logger.warning("服务端拒绝连接：密码错误（code=4001）")
                self._auth_failed = True
                self._notify_status(STATUS_AUTH_FAILED)
            else:
                logger.warning("服务端在握手阶段关闭连接: %s", exc)
            return False

        # 标记已连接，重置重连计数
        self._connected = True
        self._last_ack_time = time.monotonic()
        self._reconnect_policy.reset()
        self._notify_status(STATUS_CONNECTED)
        logger.info("连接成功，已加入房间 team=%s name=%s role=%s", self._team, self._name, self._role)

        # 启动接收循环和心跳循环（作为独立 Task 运行）
        self._recv_task = asyncio.create_task(self._recv_loop(), name="recv_loop")
        self._heartbeat_task = asyncio.create_task(self._heartbeat_loop(), name="heartbeat_loop")

        return True

    async def _send_join(self) -> bool:
        """发送 JoinMessage，失败返回 False。"""
        try:
            join_msg = JoinMessage(
                team=self._team,
                sender=self._name,
                payload=JoinPayload(
                    role=self._role,
                    name=self._name,
                    player_class=self._player_class,
                    password=self._password,
                    squad=self._squad,
                ),
            )
            await self._ws.send(serialize(join_msg))
            logger.debug("JoinMessage 已发送")
            return True
        except Exception as exc:
            logger.error("发送 JoinMessage 失败: %s", exc)
            return False

    async def _close_connection(self) -> None:
        """
        安全关闭 WebSocket 连接并取消内部任务。
        无论什么状态调用都不会抛出异常。
        """
        self._connected = False

        # 取消内部任务
        for task in (self._recv_task, self._heartbeat_task):
            if task is not None and not task.done():
                task.cancel()
                try:
                    await task
                except (asyncio.CancelledError, Exception):
                    pass
        self._recv_task = None
        self._heartbeat_task = None

        # 关闭 WebSocket
        if self._ws is not None:
            try:
                await self._ws.close()
            except Exception:
                pass
            self._ws = None

    async def _reconnect_loop(self) -> None:
        """
        断线后持续尝试重连，直到成功或 _running 被设为 False。

        使用指数退避策略控制重试间隔。
        每次重连前通知状态为 "reconnecting"。
        """
        self._notify_status(STATUS_RECONNECTING)

        while self._running:
            delay = self._reconnect_policy.next_delay()
            logger.info(
                "%.1f 秒后尝试第 %d 次重连...",
                delay,
                self._reconnect_policy.attempt_count,
            )
            await asyncio.sleep(delay)

            if not self._running:
                break

            success = await self._do_connect()
            if success:
                logger.info("重连成功")
                return
            if self._auth_failed:
                logger.info("认证失败，停止重连")
                return

        logger.info("重连循环已停止（_running=False）")
        self._notify_status(STATUS_DISCONNECTED)

    # ── 接收循环 ──────────────────────────────────────────────────────────────

    async def _recv_loop(self) -> None:
        """
        持续从 WebSocket 接收消息，反序列化后触发回调。

        收到 HEARTBEAT_ACK 时更新最后活跃时间戳。
        连接断开时退出循环并触发重连。
        """
        logger.debug("接收循环启动")
        try:
            async for raw in self._ws:
                if not isinstance(raw, str):
                    # 忽略二进制帧
                    continue

                msg = deserialize(raw)
                if msg is None:
                    # deserialize 内部已记录日志，此处跳过
                    continue

                # 心跳 ACK 特殊处理：更新活跃时间
                if msg.type == MessageType.HEARTBEAT_ACK:
                    self._last_ack_time = time.monotonic()
                    logger.debug("收到 HEARTBEAT_ACK")
                    # 同样触发回调，让上层也能感知（上层可选择忽略）
                    self._notify_message(msg)
                    continue

                logger.debug("收到消息 type=%s sender=%s", msg.type, msg.sender)
                self._notify_message(msg)

        except asyncio.CancelledError:
            # 任务被主动取消（disconnect 时），正常退出
            logger.debug("接收循环被取消")
            return
        except ConnectionClosed as exc:
            logger.warning("WebSocket 连接关闭: %s", exc)
            # 检测服务端以 close code 4001 拒绝（密码错误）
            if exc.rcvd is not None and exc.rcvd.code == 4001:
                logger.warning("服务端拒绝连接：密码错误（code=4001），停止重连")
                self._auth_failed = True
        except Exception as exc:
            logger.error("接收循环异常: %s", exc)
        finally:
            logger.debug("接收循环退出")

        # 连接断开，如果仍在运行且不是认证失败则触发重连
        self._connected = False
        if self._auth_failed:
            # 认证失败：不重连，通知上层显示"密码错误"
            self._running = False
            if self._ws is not None:
                try:
                    await self._ws.close()
                except Exception:
                    pass
                self._ws = None
            self._notify_status(STATUS_AUTH_FAILED)
        elif self._running:
            # 取消心跳任务（它可能也在等待，避免两个任务竞争重连）
            if self._heartbeat_task and not self._heartbeat_task.done():
                self._heartbeat_task.cancel()
            # 清理 ws 对象
            if self._ws is not None:
                try:
                    await self._ws.close()
                except Exception:
                    pass
                self._ws = None
            asyncio.create_task(self._reconnect_loop(), name="reconnect_loop")

    # ── 心跳循环 ──────────────────────────────────────────────────────────────

    async def _heartbeat_loop(self) -> None:
        """
        每 HEARTBEAT_INTERVAL 秒发送一次心跳消息。

        若超过 HEARTBEAT_TIMEOUT 秒未收到 HEARTBEAT_ACK，
        认为连接已静默断开，主动关闭并触发重连。
        """
        logger.debug("心跳循环启动（间隔 %ds，超时 %ds）", HEARTBEAT_INTERVAL, HEARTBEAT_TIMEOUT)
        try:
            while self._connected:
                await asyncio.sleep(HEARTBEAT_INTERVAL)

                if not self._connected:
                    break

                # 检查是否超时（距上次 ACK 超过 HEARTBEAT_TIMEOUT 秒）
                elapsed = time.monotonic() - self._last_ack_time
                if elapsed > HEARTBEAT_TIMEOUT:
                    logger.warning(
                        "心跳超时：%.1f 秒未收到 ACK（阈值 %d 秒），触发重连",
                        elapsed, HEARTBEAT_TIMEOUT,
                    )
                    self._connected = False
                    # 关闭 ws，让接收循环也退出
                    if self._ws is not None:
                        try:
                            await self._ws.close()
                        except Exception:
                            pass
                        self._ws = None
                    if self._running:
                        asyncio.create_task(self._reconnect_loop(), name="reconnect_loop")
                    return

                # 发送心跳
                hb_msg = HeartbeatMessage(
                    team=self._team,
                    sender=self._name,
                )
                sent = await self.send(hb_msg)
                if sent:
                    logger.debug("心跳已发送")
                else:
                    logger.warning("心跳发送失败，连接可能已断开")

        except asyncio.CancelledError:
            logger.debug("心跳循环被取消")
        except Exception as exc:
            logger.error("心跳循环异常: %s", exc)
        finally:
            logger.debug("心跳循环退出")

    # ── 回调通知 ──────────────────────────────────────────────────────────────

    def _notify_message(self, msg: BaseMessage) -> None:
        """依次触发所有消息回调，单个回调异常不影响其他回调。"""
        for cb in self._message_callbacks:
            try:
                cb(msg)
            except Exception as exc:
                logger.error("消息回调异常 type=%s error=%s", msg.type, exc)

    def _notify_status(self, status: str) -> None:
        """依次触发所有状态变更回调，单个回调异常不影响其他回调。"""
        logger.info("连接状态变更: %s", status)
        for cb in self._status_callbacks:
            try:
                cb(status)
            except Exception as exc:
                logger.error("状态回调异常 status=%s error=%s", status, exc)
