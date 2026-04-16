"""
客户端主入口模块。

启动流程：
1. 加载配置（AppConfig）
2. 启动网络线程（NetworkThread）
3. 显示设置界面（SetupWindow）
4. 用户点击加入 → 连接服务端
5. 连接成功 → 隐藏设置界面 → 启动覆盖层（OverlayWindow）
6. 如果是指挥 → 启动热键监听（HotkeyManager） + OCR（如果启用）
7. 如果是队员 → 仅覆盖层接收模式
8. 退出时清理：断开连接、停热键、停OCR、关Overlay、存配置

消息分发：
  网络线程回调（asyncio 线程）→ AppSignals.emit（线程安全）→ Qt 主线程槽函数
"""

from __future__ import annotations

import atexit
import logging
import os
os.environ["PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK"] = "True"
import sys
from typing import Optional

# 确保项目根目录在 sys.path 中，支持直接运行此文件
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from PyQt6.QtWidgets import QApplication, QMessageBox

from PyQt6.QtCore import pyqtSignal, QObject

from shared.protocol import (
    BaseMessage,
    MessageType,
    CommandMessage,
    AlertMessage,
    SkillTimerMessage,
    TimerWarnMessage,
    RoomStateMessage,
)
from client.network import NetworkThread
from client.ui.signals import AppSignals

from app.config import AppConfig
from app.setup_ui import SetupWindow


class _InternalSignals(QObject):
    """
    AppController 内部使用的私有信号，与 AppSignals（公开信号桥）隔离。

    connected_init — 连接成功，通知主线程执行 UI 切换
    connection_failed — 连接断开，通知主线程恢复设置界面按钮
    auth_failed — 密码错误，通知主线程弹窗提示并恢复设置界面
    """
    connected_init = pyqtSignal()
    connection_failed = pyqtSignal()
    auth_failed = pyqtSignal()

# ── 可选导入：client/ui/overlay、hotkeys 和 client/ocr 可能由其他 Agent 创建中 ──

try:
    from client.ui.overlay import OverlayWindow
    _OVERLAY_AVAILABLE = True
except ImportError:
    OverlayWindow = None  # type: ignore[assignment,misc]
    _OVERLAY_AVAILABLE = False

try:
    from client.ui.hotkeys import HotkeyManager
    _HOTKEYS_AVAILABLE = True
except ImportError:
    HotkeyManager = None  # type: ignore[assignment,misc]
    _HOTKEYS_AVAILABLE = False

try:
    from client.ocr import ScreenCapture, OCRRunner, Calibrator
    _OCR_AVAILABLE = True
except ImportError:
    ScreenCapture = None  # type: ignore[assignment,misc]
    OCRRunner = None      # type: ignore[assignment,misc]
    Calibrator = None     # type: ignore[assignment,misc]
    _OCR_AVAILABLE = False

try:
    from client.monitor import TeamMonitor
    _TEAM_MONITOR_AVAILABLE = True
except ImportError:
    TeamMonitor = None  # type: ignore[assignment]
    _TEAM_MONITOR_AVAILABLE = False

# ── 日志配置 ──────────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] [%(levelname)s] [%(name)s] %(message)s",
    datefmt="%H:%M:%S",
    stream=sys.stdout,
)
logger = logging.getLogger(__name__)


# ── 应用控制器 ────────────────────────────────────────────────────────────────

class AppController:
    """
    应用生命周期控制器。

    协调配置、网络、UI、OCR 各组件的初始化、运行和清理。
    持有所有组件的引用，确保退出时可以逐一清理。
    """

    def __init__(self) -> None:
        # 配置
        self._config: AppConfig = AppConfig()
        # Qt Signals 桥接对象（公开，供 OverlayWindow 等订阅）
        self._signals: AppSignals = AppSignals()
        # 内部私有信号（仅 AppController 自己使用，不对外暴露）
        self._internal: _InternalSignals = _InternalSignals()
        # 网络线程
        self._network: Optional[NetworkThread] = None
        # 设置窗口
        self._setup_win: Optional[SetupWindow] = None
        # 覆盖层窗口
        self._overlay: Optional[OverlayWindow] = None  # type: ignore[type-arg]
        # 热键管理器
        self._hotkeys: Optional[HotkeyManager] = None  # type: ignore[type-arg]
        # OCR 运行器
        self._ocr: Optional[OCRRunner] = None  # type: ignore[type-arg]
        # 当前连接配置（join 成功后保存）
        self._current_config: Optional[dict] = None
        # 是否已完成连接（防止重复初始化）
        self._joined: bool = False
        # 队伍状态监测器
        self._team_monitor: Optional["TeamMonitor"] = None

    # ── 启动 ───────────────────────────────────────────────────────────────────

    def start(self) -> None:
        """初始化各组件，显示设置窗口。"""
        # 加载配置
        self._config.load()
        logger.info("配置加载完成: %s", self._config)

        # 启动网络线程
        self._network = NetworkThread()
        self._network.start()
        if not self._network.wait_ready(timeout=5.0):
            logger.error("网络线程启动超时，退出")
            sys.exit(1)

        # 注册消息和状态回调（在 asyncio 线程中触发，通过 emit 转到 Qt 主线程）
        self._network.client.on_message(self._on_network_message)
        self._network.client.on_status_change(self._on_status_change)

        # 创建设置窗口
        self._setup_win = SetupWindow(self._config)
        self._setup_win.join_requested.connect(self._on_join_requested)
        self._setup_win.ocr_calibrate_requested.connect(self._on_ocr_calibrate)
        self._setup_win.show()

        logger.info("设置窗口已显示")

    # ── 网络回调（asyncio 线程） ───────────────────────────────────────────────

    def _on_network_message(self, msg: BaseMessage) -> None:
        """
        网络消息回调，在 asyncio 线程中被调用。

        根据消息类型发射对应的 Qt Signal，由 Qt 事件系统切回主线程处理。
        直接操作 Qt Widget 会崩溃，必须通过 Signal 转发。
        """
        try:
            if msg.type in (
                MessageType.CMD_CHARGE,
                MessageType.CMD_DEFEND,
                MessageType.CMD_RALLY,
            ):
                cmd_msg = msg  # type: ignore[assignment]
                action = ""
                if isinstance(cmd_msg, CommandMessage):
                    action = cmd_msg.payload.action
                elif hasattr(cmd_msg, "payload") and hasattr(cmd_msg.payload, "action"):
                    action = cmd_msg.payload.action
                self._signals.command_received.emit(msg.type.value, action)

            elif msg.type == MessageType.SKILL_TIMER:
                if isinstance(msg, SkillTimerMessage):
                    p = msg.payload
                    sender_info = f"{msg.sender}({p.player_class})"
                    self._signals.skill_timer_received.emit(sender_info, p.skill_name, p.duration)
                elif hasattr(msg, "payload"):
                    p = msg.payload
                    sender_info = f"{msg.sender}({getattr(p, 'player_class', '')})"
                    self._signals.skill_timer_received.emit(
                        sender_info,
                        getattr(p, "skill_name", "技能"),
                        getattr(p, "duration", 0),
                    )

            elif msg.type == MessageType.ALERT_ENGAGE:
                if isinstance(msg, AlertMessage):
                    self._signals.alert_received.emit(
                        msg.payload.player_class,
                        msg.payload.countdown,
                    )
                elif hasattr(msg, "payload"):
                    self._signals.alert_received.emit(
                        getattr(msg.payload, "player_class", ""),
                        getattr(msg.payload, "countdown", 0),
                    )

            elif msg.type == MessageType.TIMER_WARN:
                if isinstance(msg, TimerWarnMessage):
                    p = msg.payload
                    self._signals.timer_warn_received.emit(
                        p.boss,
                        p.normal,
                        p.spawn_time,
                        p.seconds_left,
                        p.label,
                    )
                elif hasattr(msg, "payload"):
                    p = msg.payload
                    self._signals.timer_warn_received.emit(
                        getattr(p, "boss", False),
                        getattr(p, "normal", False),
                        getattr(p, "spawn_time", ""),
                        getattr(p, "seconds_left", 0),
                        getattr(p, "label", ""),
                    )

            elif msg.type == MessageType.ROOM_STATE:
                if isinstance(msg, RoomStateMessage):
                    state_dict = msg.payload.model_dump()
                else:
                    state_dict = {}
                    if hasattr(msg, "payload"):
                        try:
                            state_dict = msg.payload.model_dump()
                        except Exception:
                            state_dict = {}
                self._signals.room_state_updated.emit(state_dict)

        except Exception as exc:
            logger.error("消息分发异常 type=%s error=%s", msg.type, exc)

    def _on_status_change(self, status: str) -> None:
        """
        连接状态变更回调，在 asyncio 线程中被调用。

        通过 Signal 转发到 Qt 主线程：
        - status_changed（公开）→ OverlayWindow 等外部订阅者
        - _internal 信号（私有）→ AppController 自身的 UI 切换逻辑

        两套 Signal 相互独立，避免控制指令污染业务信号。
        """
        logger.info("连接状态: %s", status)

        # 向外部（OverlayWindow 等）广播连接状态
        self._signals.status_changed.emit(status)

        if status == "connected" and not self._joined:
            # 发射私有信号，切回 Qt 主线程执行 UI 初始化
            self._internal.connected_init.emit()

        elif status == "auth_failed":
            # 密码错误：停止重连，通知主线程弹窗并恢复设置界面
            self._internal.auth_failed.emit()

        elif status in ("disconnected", "reconnecting"):
            # 仅在设置窗口还可见时（即连接失败/断线未完成进入游戏）才恢复按钮
            self._internal.connection_failed.emit()

    # ── Qt 主线程槽函数 ───────────────────────────────────────────────────────

    def _on_join_requested(self, config_dict: dict) -> None:
        """
        用户点击"加入战场"，更新配置并发起连接。

        此方法在 Qt 主线程中执行（由 Signal 触发）。
        """
        # 更新配置
        self._config.server_url = config_dict["server_url"]
        self._config.name = config_dict["name"]
        self._config.team = config_dict["team"]
        self._config.role = config_dict["role"]
        self._config.player_class = config_dict["player_class"]
        self._config.squad = config_dict.get("squad", 1)
        self._config.skill_timer_key = config_dict.get("skill_timer_key", "")
        self._config.skill_timer_name = config_dict.get("skill_timer_name", "技能")
        self._config.skill_timer_duration = config_dict.get("skill_timer_duration", 0)
        self._current_config = config_dict

        logger.info("发起连接: %s", config_dict)

        # 将连接操作提交到网络线程
        self._network.schedule(
            self._network.client.connect(
                server_url=config_dict["server_url"],
                team=config_dict["team"],
                name=config_dict["name"],
                role=config_dict["role"],
                player_class=config_dict["player_class"],
                password=config_dict.get("room_password", ""),
                squad=config_dict.get("squad", 1),
            )
        )

        # 连接结果通过 _on_status_change 回调通知，再转到主线程处理

    def _on_connected(self) -> None:
        """
        连接成功后在主线程中执行的初始化。

        隐藏设置界面，根据角色启动对应组件。
        """
        if self._joined:
            return
        self._joined = True

        logger.info("连接成功，初始化游戏内组件")

        # 切换设置窗口为状态面板（保持显示，可通过X关闭退出）
        if self._setup_win is not None and self._current_config is not None:
            self._setup_win.switch_to_connected_view(self._current_config)

        role = self._config.role
        is_commander = (role == "commander")

        # 启动覆盖层
        if _OVERLAY_AVAILABLE:
            try:
                self._overlay = OverlayWindow(self._signals)
                self._overlay.show()
                logger.info("覆盖层已启动")
            except Exception as exc:
                logger.error("覆盖层启动失败: %s", exc)
        else:
            logger.warning("OverlayWindow 不可用（模块未就绪）")

        # 启动热键管理器（所有角色，指挥享有指挥快捷键，所有人可用技能计时键）
        if _HOTKEYS_AVAILABLE:
            try:
                def _send_msg_sync(msg):
                    """同步封装：将消息发送协程提交到网络线程事件循环。"""
                    try:
                        self._network.schedule(self._network.client.send(msg))
                    except Exception as exc:
                        logger.error("发送消息失败: %s", exc)

                self._hotkeys = HotkeyManager(
                    role=self._config.role,
                    send_callback=_send_msg_sync,
                    signals=self._signals,
                    team=self._config.team,
                    name=self._config.name,
                    player_class=self._config.player_class,
                    skill_key=self._config.skill_timer_key,
                    skill_name=self._config.skill_timer_name,
                    skill_duration=self._config.skill_timer_duration,
                )
                self._hotkeys.start()
                logger.info("热键管理器已启动")
            except Exception as exc:
                logger.error("热键管理器启动失败: %s", exc)
        else:
            logger.warning("HotkeyManager 不可用（模块未就绪）")

        # 启动队伍状态监测（所有角色均可使用）
        self._start_team_monitor()

        if is_commander:
            self._start_commander_components()
        else:
            logger.info("队员模式：仅覆盖层接收")

    def _start_team_monitor(self) -> None:
        """启动队伍状态监测器。"""
        if not _TEAM_MONITOR_AVAILABLE:
            logger.warning("TeamMonitor 模块不可用，跳过队伍监测启动")
            return
        try:
            # 使用 OCR 配置的显示器索引；未配置时默认主显示器
            monitor_index = getattr(self._config, "ocr_monitor", 1) or 1
            self._team_monitor = TeamMonitor(
                signals=self._signals,
                monitor_index=monitor_index,
                interval=2.0,
            )
            self._team_monitor.start()
            logger.info("TeamMonitor 已启动，monitor=%d", monitor_index)
        except Exception as exc:
            logger.error("TeamMonitor 启动失败: %s", exc)

    def _start_commander_components(self) -> None:
        """指挥专用组件：OCR（如启用）。"""
        # 启动 OCR（如果已启用且区域已校准）
        if self._config.ocr_enabled and self._config.ocr_region is not None:
            self._start_ocr()

    def _start_ocr(self) -> None:
        """启动 OCR 运行器。"""
        if not _OCR_AVAILABLE:
            logger.warning("OCR 模块不可用（模块未就绪）")
            return

        try:
            capture = ScreenCapture(self._config.ocr_region)
            self._ocr = OCRRunner(
                capture=capture,
                network=self._network,
                config=self._config,
            )
            self._ocr.start()
            logger.info("OCR 运行器已启动，区域=%s", self._config.ocr_region)
        except Exception as exc:
            logger.error("OCR 启动失败: %s", exc)

    def _on_connection_failed(self) -> None:
        """
        连接断开时恢复设置界面（仅在尚未完成入场时生效）。

        若已成功加入（_joined=True），断线由 OverlayWindow 的 status_changed 槽处理，
        此处不再重新打开设置窗口，避免干扰正在进行的游戏界面。
        """
        if self._joined:
            # 已经进入游戏，断线由覆盖层处理，不回到设置界面
            return
        if self._setup_win is not None:
            self._setup_win.restore_join_button()
            self._setup_win.show()

    def _on_auth_failed(self) -> None:
        """
        密码错误时恢复设置界面并弹窗提示。

        此时客户端已停止自动重连，用户需重新输入正确密码再点击加入。
        """
        if self._setup_win is not None:
            self._setup_win.restore_join_button()
            self._setup_win.show()
            QMessageBox.warning(
                self._setup_win,
                "连接被拒绝",
                "密码错误，服务端已拒绝连接。\n请检查房间密码后重试。",
            )

    def _on_ocr_calibrate(self) -> None:
        """OCR 区域校准请求（指挥专用）。"""
        if not _OCR_AVAILABLE:
            QMessageBox.information(
                self._setup_win,
                "提示",
                "OCR 模块尚未就绪，请确认已安装 paddleocr 等依赖。",
            )
            return

        try:
            calibrator = Calibrator()
            region = calibrator.run()  # 启动交互式区域选择
            if region:
                self._config.ocr_region = region
                self._config.ocr_enabled = True
                self._config.save()
                logger.info("OCR 区域已校准: %s", region)
                QMessageBox.information(
                    self._setup_win,
                    "校准成功",
                    f"识别区域已设置：\n左={region['left']} 上={region['top']} "
                    f"宽={region['width']} 高={region['height']}",
                )
        except Exception as exc:
            logger.error("OCR 校准失败: %s", exc)
            QMessageBox.warning(self._setup_win, "校准失败", str(exc))

    # ── 内部信号连接（主线程） ─────────────────────────────────────────────────

    def _connect_status_dispatcher(self) -> None:
        """
        将内部私有信号连接到对应的主线程槽函数。

        内部信号（_internal）仅由 AppController 使用，
        与公开的 status_changed 信号（供 OverlayWindow 等外部订阅）完全分离。
        """
        self._internal.connected_init.connect(self._on_connected)
        self._internal.connection_failed.connect(self._on_connection_failed)
        self._internal.auth_failed.connect(self._on_auth_failed)

    # ── 清理 ────────────────────────────────────────────────────────────────────

    def cleanup(self) -> None:
        """
        退出时清理所有组件。

        按照逆初始化顺序：停 OCR → 停热键 → 关 Overlay → 断网络 → 存配置。
        此方法应在 QApplication.aboutToQuit 或 atexit 中调用。
        """
        logger.info("开始清理所有组件...")

        # 1. 停止 OCR
        if self._ocr is not None:
            try:
                self._ocr.stop()
                logger.info("OCR 已停止")
            except Exception as exc:
                logger.debug("OCR 停止时发生异常（可忽略）: %s", exc)
            self._ocr = None

        # 2. 停止队伍状态监测
        if self._team_monitor is not None:
            try:
                self._team_monitor.stop()
                logger.info("TeamMonitor 已停止")
            except Exception as exc:
                logger.debug("TeamMonitor 停止时发生异常（可忽略）: %s", exc)
            self._team_monitor = None

        # 3. 停止热键监听
        if self._hotkeys is not None:
            try:
                self._hotkeys.stop()
                logger.info("热键监听已停止")
            except Exception as exc:
                logger.debug("热键停止时发生异常（可忽略）: %s", exc)
            self._hotkeys = None

        # 4. 关闭覆盖层
        if self._overlay is not None:
            try:
                self._overlay.close()
                logger.info("覆盖层已关闭")
            except Exception as exc:
                logger.debug("覆盖层关闭时发生异常（可忽略）: %s", exc)
            self._overlay = None

        # 5. 断开网络（发送 LeaveMessage）
        if self._network is not None:
            try:
                if self._network.client is not None and self._network.client.is_connected:
                    self._network.schedule(self._network.client.disconnect())
                self._network.stop()
                logger.info("网络连接已断开")
            except Exception as exc:
                logger.debug("网络断开时发生异常（可忽略）: %s", exc)
            self._network = None

        # 6. 保存配置
        try:
            self._config.save()
            logger.info("配置已保存")
        except Exception as exc:
            logger.debug("配置保存时发生异常（可忽略）: %s", exc)

        logger.info("清理完成")


# ── 主函数 ────────────────────────────────────────────────────────────────────

def main() -> None:
    """客户端程序入口。"""
    app = QApplication(sys.argv)
    app.setApplicationName("百业战协同助手")
    app.setOrganizationName("YanyunTools")

    # 创建应用控制器
    controller = AppController()

    # 连接状态分发（必须在 start() 之前，确保 signal 已经连接好）
    controller._connect_status_dispatcher()

    # 连接退出快捷键信号（Ctrl+Shift+Q）
    controller._signals.quit_requested.connect(app.quit)

    # 注册退出清理（双重保险：Qt 信号 + atexit）
    app.aboutToQuit.connect(controller.cleanup)
    atexit.register(controller.cleanup)

    # 启动应用
    controller.start()

    # 后台检查更新
    try:
        from app.updater import check_for_updates
        _update_checker = check_for_updates()
    except Exception:
        pass  # 更新检查失败不影响正常使用

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
