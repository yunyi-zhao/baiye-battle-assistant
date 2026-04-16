"""
服务端 GUI 模块。

提供基于 PyQt6 的服务端管理界面，深色主题，与客户端风格一致。

主要组件：
- ServerThread   : 在独立 QThread 中运行 asyncio 事件循环 + websockets 服务
- LogHandler     : 将 logging 日志通过 Qt Signal 转发到 GUI
- ServerWindow   : 主窗口，含设置、状态、用户列表、日志四个面板
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys
from datetime import datetime
from typing import Optional

from PyQt6.QtCore import (
    QObject,
    QThread,
    Qt,
    pyqtSignal,
)
from PyQt6.QtGui import QColor, QTextCursor
from PyQt6.QtWidgets import (
    QApplication,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

# 确保项目根目录在 sys.path 中
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from app.version import VERSION
from shared.protocol import SERVER_PORT

logger = logging.getLogger(__name__)

# ── 深色主题样式表（与客户端 setup_ui.py 保持一致） ───────────────────────────

_DARK_STYLE = """
QWidget {
    background-color: #1E1E2E;
    color: #CDD6F4;
    font-family: "Microsoft YaHei", "Segoe UI", sans-serif;
    font-size: 13px;
}
QLineEdit {
    background-color: #313244;
    border: 1px solid #45475A;
    border-radius: 4px;
    padding: 5px 8px;
    color: #CDD6F4;
}
QLineEdit:focus {
    border: 1px solid #89B4FA;
}
QLineEdit:disabled {
    background-color: #262637;
    color: #585B70;
    border: 1px solid #313244;
}
QGroupBox {
    border: 1px solid #45475A;
    border-radius: 6px;
    margin-top: 10px;
    padding-top: 8px;
    color: #BAC2DE;
    font-size: 12px;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 4px;
}
QPushButton {
    background-color: #313244;
    border: 1px solid #45475A;
    border-radius: 4px;
    padding: 6px 16px;
    color: #CDD6F4;
}
QPushButton:hover {
    background-color: #45475A;
}
QPushButton:pressed {
    background-color: #585B70;
}
QPushButton:disabled {
    background-color: #262637;
    color: #45475A;
    border: 1px solid #313244;
}
QPushButton#start_btn {
    background-color: #A6E3A1;
    color: #1E1E2E;
    border: none;
    font-size: 13px;
    font-weight: bold;
    padding: 6px 20px;
    border-radius: 4px;
}
QPushButton#start_btn:hover {
    background-color: #94E2D5;
}
QPushButton#start_btn:disabled {
    background-color: #2D3B2D;
    color: #3D5C3D;
}
QPushButton#stop_btn {
    background-color: #F38BA8;
    color: #1E1E2E;
    border: none;
    font-size: 13px;
    font-weight: bold;
    padding: 6px 20px;
    border-radius: 4px;
}
QPushButton#stop_btn:hover {
    background-color: #EBA0AC;
}
QPushButton#stop_btn:disabled {
    background-color: #3B2D33;
    color: #5C3D47;
}
QTableWidget {
    background-color: #181825;
    border: 1px solid #45475A;
    border-radius: 4px;
    gridline-color: #313244;
    color: #CDD6F4;
    selection-background-color: #45475A;
    font-size: 12px;
}
QTableWidget::item {
    padding: 4px 6px;
    border: none;
}
QHeaderView::section {
    background-color: #313244;
    color: #BAC2DE;
    border: none;
    border-right: 1px solid #45475A;
    border-bottom: 1px solid #45475A;
    padding: 4px 6px;
    font-size: 12px;
}
QTextEdit {
    background-color: #181825;
    border: 1px solid #45475A;
    border-radius: 4px;
    color: #A6ADC8;
    font-family: "Consolas", "Microsoft YaHei", monospace;
    font-size: 12px;
}
QScrollBar:vertical {
    background-color: #1E1E2E;
    width: 8px;
    border: none;
}
QScrollBar::handle:vertical {
    background-color: #45475A;
    border-radius: 4px;
    min-height: 20px;
}
QScrollBar::handle:vertical:hover {
    background-color: #585B70;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0;
}
QSpinBox {
    background-color: #313244;
    border: 1px solid #45475A;
    border-radius: 4px;
    padding: 4px 8px;
    color: #CDD6F4;
    font-size: 13px;
    min-width: 50px;
}
QSpinBox:focus {
    border: 1px solid #89B4FA;
}
QSpinBox:disabled {
    background-color: #262637;
    color: #585B70;
}
QSpinBox::up-button {
    subcontrol-origin: border;
    subcontrol-position: top right;
    width: 20px;
    border-left: 1px solid #45475A;
    background-color: #45475A;
    border-top-right-radius: 4px;
}
QSpinBox::up-button:hover {
    background-color: #585B70;
}
QSpinBox::up-arrow {
    width: 8px;
    height: 8px;
    image: none;
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-bottom: 6px solid #CDD6F4;
}
QSpinBox::down-button {
    subcontrol-origin: border;
    subcontrol-position: bottom right;
    width: 20px;
    border-left: 1px solid #45475A;
    background-color: #45475A;
    border-bottom-right-radius: 4px;
}
QSpinBox::down-button:hover {
    background-color: #585B70;
}
QSpinBox::down-arrow {
    width: 8px;
    height: 8px;
    image: none;
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-top: 6px solid #CDD6F4;
}
QLabel#title_label {
    font-size: 16px;
    font-weight: bold;
    color: #CDD6F4;
}
QLabel#subtitle_label {
    font-size: 11px;
    color: #6C7086;
}
QLabel#status_running {
    color: #A6E3A1;
    font-weight: bold;
}
QLabel#status_stopped {
    color: #6C7086;
}
QLabel#status_starting {
    color: #F9E2AF;
    font-weight: bold;
}
"""

# ── 日志 Handler ──────────────────────────────────────────────────────────────

class LogHandler(logging.Handler):
    """
    将 logging 日志记录通过 Qt Signal 转发到 GUI 文本框。

    线程安全：emit() 可以从任意线程调用，Qt Signal 保证跨线程投递。
    """

    def __init__(self, signal: pyqtSignal) -> None:  # type: ignore[type-arg]
        super().__init__()
        self.signal = signal
        fmt = logging.Formatter(
            "[%(asctime)s] %(message)s",
            datefmt="%H:%M:%S",
        )
        self.setFormatter(fmt)

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = self.format(record)
            self.signal.emit(msg)
        except Exception:
            self.handleError(record)


# ── 服务端线程 ────────────────────────────────────────────────────────────────

class ServerThread(QThread):
    """
    在独立 QThread 中运行 asyncio 事件循环 + websockets 服务。

    Signals:
        log_message   : 日志消息，str
        state_updated : 房间状态快照，dict（包含 attack_count / defense_count / members 等）
        started_ok    : 服务器成功启动（携带实际端口号）
        error_occurred: 启动或运行时出错，str 为错误描述
        stopped       : 服务器已完全停止
    """

    log_message   = pyqtSignal(str)
    state_updated = pyqtSignal(dict)
    started_ok    = pyqtSignal(int)    # port
    error_occurred = pyqtSignal(str)
    stopped       = pyqtSignal()

    # 状态轮询间隔（毫秒 → asyncio 内部用秒）
    _POLL_INTERVAL: float = 1.0

    def __init__(self, port: int, password: str, parent=None) -> None:
        super().__init__(parent)
        self._port = port
        self._password = password
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._stop_event: Optional[asyncio.Event] = None
        # 供 GUI 侧读取房间状态（asyncio 线程写、Qt 线程读，通过 Signal 同步）
        self._room_manager = None

    # ── 公共接口 ─────────────────────────────────────────────────────────────

    def stop(self) -> None:
        """线程安全地停止服务端事件循环。"""
        if self._loop is not None and self._stop_event is not None:
            self._loop.call_soon_threadsafe(self._stop_event.set)

    # ── QThread.run() ────────────────────────────────────────────────────────

    def run(self) -> None:
        """在独立线程中启动 asyncio 事件循环，运行服务端。"""
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_until_complete(self._serve())
        except Exception as exc:
            self.error_occurred.emit(f"服务端异常退出: {exc}")
        finally:
            try:
                self._loop.run_until_complete(self._loop.shutdown_asyncgens())
            except Exception:
                pass
            self._loop.close()
            self._loop = None
            self.stopped.emit()

    # ── 内部 asyncio 协程 ─────────────────────────────────────────────────────

    async def _serve(self) -> None:
        """服务端核心协程：初始化模块、启动 WebSocket 服务、周期性广播状态。"""
        import websockets
        import server.main as srv_module

        self._stop_event = asyncio.Event()

        # 设置密码
        srv_module._room_password = self._password
        if self._password:
            srv_module.logger.info("房间密码保护已启用")
        else:
            srv_module.logger.info("房间密码保护未启用（无密码）")

        # 初始化各模块（与 server.main.main() 相同，但改为手动管理）
        from server.room import RoomManager
        from server.connection import ConnectionManager
        from server.router import MessageRouter
        from server.timer_engine import TimerEngine

        srv_module.room_manager = RoomManager()
        srv_module.timer_engine = TimerEngine(
            broadcast_callback=srv_module.broadcast_all
        )
        srv_module.conn_manager = ConnectionManager(srv_module.room_manager)
        srv_module.router = MessageRouter(
            srv_module.room_manager, srv_module.timer_engine
        )
        self._room_manager = srv_module.room_manager

        # 启动后台任务
        asyncio.create_task(srv_module.timer_engine.start())
        asyncio.create_task(srv_module.conn_manager.start())

        # 启动 WebSocket 服务器
        try:
            async with websockets.serve(
                srv_module.handle_connection, "0.0.0.0", self._port
            ):
                srv_module.logger.info(
                    "服务端启动，监听 0.0.0.0:%d", self._port
                )
                self.started_ok.emit(self._port)

                # 状态轮询循环：每秒把房间状态快照发射给 GUI
                while not self._stop_event.is_set():
                    try:
                        await asyncio.wait_for(
                            self._stop_event.wait(),
                            timeout=self._POLL_INTERVAL,
                        )
                    except asyncio.TimeoutError:
                        pass
                    # 发送房间状态快照（无论是否超时都尝试更新）
                    self._emit_state()

                srv_module.logger.info("服务端正在停止...")

        except OSError as exc:
            # 端口占用等错误
            self.error_occurred.emit(f"启动失败: {exc}")
            return

    def _emit_state(self) -> None:
        """将当前房间状态序列化为 dict 并通过 Signal 发送给 GUI。"""
        if self._room_manager is None:
            return
        try:
            state = self._room_manager.get_online_list("all")
            self.state_updated.emit(state)
        except Exception as exc:
            logger.debug("获取房间状态失败（已忽略）: %s", exc)


# ── 主窗口 ────────────────────────────────────────────────────────────────────

class ServerWindow(QMainWindow):
    """
    服务端管理主窗口。

    布局（从上到下）：
    1. 标题区域
    2. 服务器设置（端口 / 密码 / 启动停止按钮）
    3. 服务器状态（运行状态 / 监听地址 / 启动时间）
    4. 在线用户（攻击队 / 防守队，QTableWidget）
    5. 日志（QTextEdit，最多 500 行）
    """

    _MAX_LOG_LINES = 500

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._server_thread: Optional[ServerThread] = None
        self._start_time: Optional[datetime] = None

        self._setup_window()
        self._build_ui()
        self._connect_internal_signals()
        self._install_log_handler()

    # ── 窗口初始化 ────────────────────────────────────────────────────────────

    def _setup_window(self) -> None:
        self.setWindowTitle(f"百业战服务端 v{VERSION}")
        self.setFixedSize(520, 800)
        self.setStyleSheet(_DARK_STYLE)

        # 居中显示
        screen = QApplication.primaryScreen()
        if screen:
            geo = screen.availableGeometry()
            x = geo.center().x() - self.width() // 2
            y = geo.center().y() - self.height() // 2
            self.move(x, y)

    # ── 构建 UI ───────────────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)

        root = QVBoxLayout(central)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        # 1. 标题
        root.addLayout(self._build_title())

        # 2. 服务器设置
        root.addWidget(self._build_settings_group())

        # 3. 服务器状态
        root.addWidget(self._build_status_group())

        # 4. 在线用户
        root.addWidget(self._build_users_group())

        # 5. 日志
        root.addWidget(self._build_log_group())

    def _build_title(self) -> QVBoxLayout:
        layout = QVBoxLayout()
        layout.setSpacing(2)

        title = QLabel("百业战协同助手 - 服务端")
        title.setObjectName("title_label")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)

        subtitle = QLabel("燕云十六声 · 百业战实时协同")
        subtitle.setObjectName("subtitle_label")
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)

        layout.addWidget(title)
        layout.addWidget(subtitle)
        return layout

    def _build_settings_group(self) -> QGroupBox:
        group = QGroupBox("服务器设置")
        vbox = QVBoxLayout(group)
        vbox.setContentsMargins(12, 16, 12, 12)
        vbox.setSpacing(8)

        # 端口行
        port_row = QHBoxLayout()
        port_label = QLabel("端口:")
        port_label.setFixedWidth(40)
        self._port_input = QLineEdit(str(SERVER_PORT))
        self._port_input.setMaximumWidth(80)
        self._port_input.setPlaceholderText("9600")
        port_row.addWidget(port_label)
        port_row.addWidget(self._port_input)
        port_row.addStretch()

        # 密码行
        pwd_row = QHBoxLayout()
        pwd_label = QLabel("密码:")
        pwd_label.setFixedWidth(40)
        self._password_input = QLineEdit()
        self._password_input.setMaximumWidth(180)
        self._password_input.setPlaceholderText("留空则不启用密码")
        self._password_input.setEchoMode(QLineEdit.EchoMode.Password)
        pwd_row.addWidget(pwd_label)
        pwd_row.addWidget(self._password_input)
        pwd_row.addStretch()

        # 小队配置行
        squad_row = QHBoxLayout()
        atk_squad_label = QLabel("进攻小队数:")
        atk_squad_label.setFixedWidth(75)
        self._atk_squads_spin = QSpinBox()
        self._atk_squads_spin.setRange(1, 6)
        self._atk_squads_spin.setValue(3)
        self._atk_squads_spin.setMaximumWidth(80)
        self._atk_squads_spin.setToolTip("进攻方小队数量（1-6），影响客户端小队选项")
        def_squad_label = QLabel("防守小队数:")
        def_squad_label.setFixedWidth(75)
        self._def_squads_spin = QSpinBox()
        self._def_squads_spin.setRange(1, 6)
        self._def_squads_spin.setValue(3)
        self._def_squads_spin.setMaximumWidth(80)
        self._def_squads_spin.setToolTip("防守方小队数量（1-6），影响客户端小队选项")
        squad_row.addWidget(atk_squad_label)
        squad_row.addWidget(self._atk_squads_spin)
        squad_row.addSpacing(16)
        squad_row.addWidget(def_squad_label)
        squad_row.addWidget(self._def_squads_spin)
        squad_row.addStretch()

        # 按钮行
        btn_row = QHBoxLayout()
        self._start_btn = QPushButton("■ 启动服务器")
        self._start_btn.setObjectName("start_btn")
        self._stop_btn = QPushButton("□ 停止")
        self._stop_btn.setObjectName("stop_btn")
        self._stop_btn.setEnabled(False)
        btn_row.addWidget(self._start_btn)
        btn_row.addWidget(self._stop_btn)
        btn_row.addStretch()

        vbox.addLayout(port_row)
        vbox.addLayout(pwd_row)
        vbox.addLayout(squad_row)
        vbox.addLayout(btn_row)
        return group

    def _build_status_group(self) -> QGroupBox:
        group = QGroupBox("服务器状态")
        vbox = QVBoxLayout(group)
        vbox.setContentsMargins(12, 16, 12, 12)
        vbox.setSpacing(6)

        def _row(label_text: str, value_widget: QLabel) -> QHBoxLayout:
            row = QHBoxLayout()
            lbl = QLabel(label_text)
            lbl.setFixedWidth(70)
            lbl.setStyleSheet("color: #6C7086;")
            row.addWidget(lbl)
            row.addWidget(value_widget)
            row.addStretch()
            return row

        self._status_label = QLabel("● 未运行")
        self._status_label.setObjectName("status_stopped")

        self._listen_label = QLabel("—")
        self._listen_label.setStyleSheet("color: #A6ADC8;")

        self._uptime_label = QLabel("—")
        self._uptime_label.setStyleSheet("color: #A6ADC8;")

        vbox.addLayout(_row("状态:", self._status_label))
        vbox.addLayout(_row("监听:", self._listen_label))
        vbox.addLayout(_row("启动时间:", self._uptime_label))
        return group

    def _build_users_group(self) -> QGroupBox:
        group = QGroupBox("在线用户")
        vbox = QVBoxLayout(group)
        vbox.setContentsMargins(12, 14, 12, 10)
        vbox.setSpacing(6)

        # 攻击队标题行
        atk_header_row = QHBoxLayout()
        self._atk_title = QLabel("攻击队 (0/15)   指挥: 无")
        self._atk_title.setStyleSheet("color: #89B4FA; font-weight: bold; font-size: 12px;")
        atk_header_row.addWidget(self._atk_title)
        atk_header_row.addStretch()

        # 攻击队表格
        self._atk_table = self._make_table()

        # 防守队标题行
        def_header_row = QHBoxLayout()
        self._def_title = QLabel("防守队 (0/15)   指挥: 无")
        self._def_title.setStyleSheet("color: #F38BA8; font-weight: bold; font-size: 12px;")
        def_header_row.addWidget(self._def_title)
        def_header_row.addStretch()

        # 防守队表格
        self._def_table = self._make_table()

        vbox.addLayout(atk_header_row)
        vbox.addWidget(self._atk_table)
        vbox.addLayout(def_header_row)
        vbox.addWidget(self._def_table)
        return group

    def _make_table(self) -> QTableWidget:
        """创建统一样式的用户列表 QTableWidget（4列：小队/昵称/职业/角色）。"""
        table = QTableWidget(0, 4)
        table.setHorizontalHeaderLabels(["小队", "昵称", "职业", "角色"])
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        table.setColumnWidth(0, 50)
        table.setColumnWidth(3, 50)
        table.verticalHeader().setVisible(False)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        table.setMinimumHeight(80)
        table.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        return table

    def _build_log_group(self) -> QGroupBox:
        group = QGroupBox("日志")
        vbox = QVBoxLayout(group)
        vbox.setContentsMargins(8, 14, 8, 8)

        self._log_text = QTextEdit()
        self._log_text.setReadOnly(True)
        self._log_text.setMinimumHeight(120)
        self._log_text.setMaximumHeight(180)
        vbox.addWidget(self._log_text)
        return group

    # ── 信号连接 ──────────────────────────────────────────────────────────────

    def _connect_internal_signals(self) -> None:
        self._start_btn.clicked.connect(self._on_start_clicked)
        self._stop_btn.clicked.connect(self._on_stop_clicked)
        self._atk_squads_spin.valueChanged.connect(self._on_squad_config_changed)
        self._def_squads_spin.valueChanged.connect(self._on_squad_config_changed)

    def _on_squad_config_changed(self) -> None:
        """小队数量变化时更新标题中的总人数。"""
        self._update_titles_capacity()

    def _update_titles_capacity(self) -> None:
        """根据当前小队数刷新标题中的总人数上限。"""
        # 从标题文本中提取当前在线人数，保持不变
        atk_text = self._atk_title.text()
        def_text = self._def_title.text()
        # 提取括号中的当前人数
        import re
        atk_match = re.search(r"\((\d+)/", atk_text)
        def_match = re.search(r"\((\d+)/", def_text)
        atk_count = int(atk_match.group(1)) if atk_match else 0
        def_count = int(def_match.group(1)) if def_match else 0
        # 提取指挥信息
        atk_cmd = atk_text.split("指挥:")[1].strip() if "指挥:" in atk_text else "无"
        def_cmd = def_text.split("指挥:")[1].strip() if "指挥:" in def_text else "无"
        # 计算新上限
        atk_max = self._atk_squads_spin.value() * 5
        def_max = self._def_squads_spin.value() * 5
        self._atk_title.setText(f"攻击队 ({atk_count}/{atk_max})   指挥: {atk_cmd}")
        self._def_title.setText(f"防守队 ({def_count}/{def_max})   指挥: {def_cmd}")

    # ── 日志 Handler 安装 ─────────────────────────────────────────────────────

    def _install_log_handler(self) -> None:
        """将自定义 LogHandler 附加到根 logger，捕获所有 server.* 日志。"""
        self._log_signal_emitter = _LogSignalEmitter()
        self._log_signal_emitter.message.connect(self._append_log)

        handler = LogHandler(self._log_signal_emitter.message)
        handler.setLevel(logging.INFO)

        # 挂载到 server 子 logger（以及根 logger 以确保全覆盖）
        for name in ("server", "server.main", "server.room", "server.connection",
                     "server.router", "server.timer_engine", ""):
            lg = logging.getLogger(name)
            lg.addHandler(handler)

        self._log_handler = handler

    # ── 槽函数 ────────────────────────────────────────────────────────────────

    def _on_start_clicked(self) -> None:
        """用户点击"启动服务器"。"""
        # 解析端口
        port_text = self._port_input.text().strip()
        try:
            port = int(port_text)
            if not (1 <= port <= 65535):
                raise ValueError
        except ValueError:
            QMessageBox.warning(self, "输入错误", "端口号必须为 1~65535 之间的整数")
            self._port_input.setFocus()
            return

        password = self._password_input.text()  # 不 strip，保留原始输入

        # 更新 UI 为"启动中"状态
        self._set_ui_starting()
        self._append_log(
            f"[{datetime.now().strftime('%H:%M:%S')}] 正在启动服务器（端口 {port}）..."
        )

        # 创建并启动服务端线程
        self._server_thread = ServerThread(port=port, password=password)
        self._server_thread.log_message.connect(self._append_log)
        self._server_thread.state_updated.connect(self._update_user_table)
        self._server_thread.started_ok.connect(self._on_server_started)
        self._server_thread.error_occurred.connect(self._on_server_error)
        self._server_thread.stopped.connect(self._on_server_stopped)
        self._server_thread.start()

    def _on_stop_clicked(self) -> None:
        """用户点击"停止"。"""
        if self._server_thread is not None and self._server_thread.isRunning():
            self._append_log(
                f"[{datetime.now().strftime('%H:%M:%S')}] 正在停止服务器..."
            )
            self._stop_btn.setEnabled(False)
            self._server_thread.stop()

    def _on_server_started(self, port: int) -> None:
        """服务端成功启动后更新 UI。"""
        self._start_time = datetime.now()
        self._set_ui_running(port)
        self._append_log(
            f"[{self._start_time.strftime('%H:%M:%S')}] 服务器已启动，"
            f"监听 0.0.0.0:{port}"
        )

    def _on_server_error(self, error_msg: str) -> None:
        """服务端发生错误。"""
        self._set_ui_stopped()
        QMessageBox.critical(self, "服务端错误", error_msg)
        self._append_log(
            f"[{datetime.now().strftime('%H:%M:%S')}] 错误: {error_msg}"
        )

    def _on_server_stopped(self) -> None:
        """服务端线程完全停止后更新 UI。"""
        self._set_ui_stopped()
        self._clear_user_tables()
        self._append_log(
            f"[{datetime.now().strftime('%H:%M:%S')}] 服务器已停止"
        )
        self._server_thread = None
        self._start_time = None

    # ── UI 状态管理 ───────────────────────────────────────────────────────────

    def _set_ui_starting(self) -> None:
        """启动中：禁用端口/密码/启动按钮，保持停止按钮禁用。"""
        self._port_input.setEnabled(False)
        self._password_input.setEnabled(False)
        self._start_btn.setEnabled(False)
        self._stop_btn.setEnabled(False)

        self._status_label.setObjectName("status_starting")
        self._status_label.setText("● 启动中...")
        self._status_label.setStyleSheet("color: #F9E2AF; font-weight: bold;")
        self._listen_label.setText("—")
        self._uptime_label.setText("—")

    def _set_ui_running(self, port: int) -> None:
        """运行中：启用停止按钮，禁用端口/密码/启动按钮。"""
        self._port_input.setEnabled(False)
        self._password_input.setEnabled(False)
        self._start_btn.setEnabled(False)
        self._stop_btn.setEnabled(True)

        self._status_label.setObjectName("status_running")
        self._status_label.setText("● 运行中")
        self._status_label.setStyleSheet("color: #A6E3A1; font-weight: bold;")
        self._listen_label.setText(f"0.0.0.0:{port}")
        if self._start_time:
            self._uptime_label.setText(
                self._start_time.strftime("%Y-%m-%d %H:%M:%S")
            )

    def _set_ui_stopped(self) -> None:
        """已停止：恢复所有控件到初始状态。"""
        self._port_input.setEnabled(True)
        self._password_input.setEnabled(True)
        self._start_btn.setEnabled(True)
        self._stop_btn.setEnabled(False)

        self._status_label.setObjectName("status_stopped")
        self._status_label.setText("● 未运行")
        self._status_label.setStyleSheet("color: #6C7086;")
        self._listen_label.setText("—")
        self._uptime_label.setText("—")

    # ── 用户表格更新 ──────────────────────────────────────────────────────────

    def _update_user_table(self, state: dict) -> None:
        """
        根据 RoomManager.get_online_list() 返回的 dict 刷新攻防两队用户表格。

        state 结构（来自 RoomStatePayload.model_dump()）:
            attack_count    : int
            defense_count   : int
            attack_commander: str | None
            defense_commander: str | None
            members         : list[dict]  每个元素含 name/team/role/player_class
        """
        attack_count   = state.get("attack_count", 0)
        defense_count  = state.get("defense_count", 0)
        atk_commander  = state.get("attack_commander") or "无"
        def_commander  = state.get("defense_commander") or "无"
        members        = state.get("members", [])

        # 分拣攻防队成员
        atk_members = [m for m in members if m.get("team") == "attack"]
        def_members = [m for m in members if m.get("team") == "defense"]

        # 更新标题
        atk_max = self._atk_squads_spin.value() * 5
        def_max = self._def_squads_spin.value() * 5
        self._atk_title.setText(
            f"攻击队 ({attack_count}/{atk_max})   指挥: {atk_commander}"
        )
        self._def_title.setText(
            f"防守队 ({defense_count}/{def_max})   指挥: {def_commander}"
        )

        # 填充表格
        self._fill_table(self._atk_table, atk_members, team="attack")
        self._fill_table(self._def_table, def_members, team="defense")

    def _fill_table(self, table: QTableWidget, members: list, team: str = "attack") -> None:
        """将成员列表填入 QTableWidget（4列：小队/昵称/职业/角色）。"""
        table.setRowCount(0)
        squad_prefix = "进攻" if team == "attack" else "防守"
        for m in members:
            if isinstance(m, dict):
                name  = m.get("name", "")
                cls   = m.get("player_class", "")
                role  = "指挥" if m.get("role") == "commander" else "队员"
                squad = m.get("squad", 1)
            else:
                # MemberInfo 对象（运行时不会出现，但防御性处理）
                name  = getattr(m, "name", "")
                cls   = getattr(m, "player_class", "")
                role  = "指挥" if getattr(m, "role", "") == "commander" else "队员"
                squad = getattr(m, "squad", 1)

            squad_text = f"{squad_prefix}{squad}队"

            row = table.rowCount()
            table.insertRow(row)

            squad_item = QTableWidgetItem(squad_text)
            squad_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            name_item = QTableWidgetItem(name)
            cls_item  = QTableWidgetItem(cls)
            role_item = QTableWidgetItem(role)
            role_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

            # 指挥用高亮色
            if role == "指挥":
                for item in (squad_item, name_item, cls_item, role_item):
                    item.setForeground(QColor("#89B4FA"))

            table.setItem(row, 0, squad_item)
            table.setItem(row, 1, name_item)
            table.setItem(row, 2, cls_item)
            table.setItem(row, 3, role_item)

    def _clear_user_tables(self) -> None:
        """清空两队用户表格和标题计数。"""
        self._atk_table.setRowCount(0)
        self._def_table.setRowCount(0)
        atk_max = self._atk_squads_spin.value() * 5
        def_max = self._def_squads_spin.value() * 5
        self._atk_title.setText(f"攻击队 (0/{atk_max})   指挥: 无")
        self._def_title.setText(f"防守队 (0/{def_max})   指挥: 无")

    # ── 日志显示 ──────────────────────────────────────────────────────────────

    def _append_log(self, msg: str) -> None:
        """向日志文本框追加一行，超过上限时删除最旧行。"""
        # 检查行数上限
        doc = self._log_text.document()
        if doc.blockCount() >= self._MAX_LOG_LINES:
            cursor = QTextCursor(doc)
            cursor.movePosition(QTextCursor.MoveOperation.Start)
            cursor.select(QTextCursor.SelectionType.BlockUnderCursor)
            cursor.removeSelectedText()
            cursor.deleteChar()  # 删除残留换行

        # 追加新行
        self._log_text.append(msg)

        # 滚动到底部
        scrollbar = self._log_text.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    # ── 窗口关闭事件 ──────────────────────────────────────────────────────────

    def closeEvent(self, event) -> None:
        """关闭窗口时优雅停止服务端线程。"""
        if self._server_thread is not None and self._server_thread.isRunning():
            self._server_thread.stop()
            # 等待线程结束（最多 5 秒）
            self._server_thread.wait(5000)
        # 移除日志 Handler 避免悬挂引用
        if hasattr(self, "_log_handler"):
            for name in ("server", "server.main", "server.room",
                         "server.connection", "server.router",
                         "server.timer_engine", ""):
                logging.getLogger(name).removeHandler(self._log_handler)
        event.accept()


# ── 辅助：独立的信号发射器（避免 LogHandler 直接继承 QObject）──────────────

class _LogSignalEmitter(QObject):
    """持有日志 Signal 的 QObject，供 LogHandler 使用。"""
    message = pyqtSignal(str)


# ── 入口函数 ──────────────────────────────────────────────────────────────────

def run_gui() -> None:
    """启动服务端 GUI 应用。"""
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("百业战服务端")
    app.setOrganizationName("YanyunTools")

    window = ServerWindow()
    window.show()

    sys.exit(app.exec())
