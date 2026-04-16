"""
离线版客户端入口。

不需要服务器连接，所有功能本地运行：
- OCR 识别游戏倒计时
- 本地 TimerEngine 驱动野怪/Boss刷新提醒
- Overlay 覆盖层显示

设置界面精简：只需选择OCR屏幕即可开始。
"""

from __future__ import annotations

import atexit
import logging
import os
# 跳过 PaddleOCR 启动时的网络连通性检查，加速启动
os.environ["PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK"] = "True"
import sys
import threading
import time
from typing import Optional

# 确保项目根目录在 sys.path 中，支持直接运行此文件
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)
from PyQt6.QtCore import Qt, QTimer, pyqtSignal, QObject

from app.version import VERSION
from app.config import AppConfig
from client.ui.signals import AppSignals
from shared.protocol.constants import SPAWN_SCHEDULE, TIMER_WARN_ADVANCE

# ── 可选导入 ──────────────────────────────────────────────────────────────────

try:
    from client.ui.overlay import OverlayWindow
    _OVERLAY_AVAILABLE = True
except ImportError:
    OverlayWindow = None  # type: ignore[assignment,misc]
    _OVERLAY_AVAILABLE = False

try:
    from pynput.keyboard import GlobalHotKeys
    _HOTKEYS_AVAILABLE = True
except ImportError:
    GlobalHotKeys = None  # type: ignore[assignment]
    _HOTKEYS_AVAILABLE = False

try:
    from client.ocr import ScreenCapture, TimeRecognizer
    _OCR_AVAILABLE = True
except ImportError:
    ScreenCapture = None  # type: ignore[assignment]
    TimeRecognizer = None  # type: ignore[assignment]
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

# ── 深色主题样式表（复用客户端样式） ─────────────────────────────────────────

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
    min-width: 200px;
}
QLineEdit:focus {
    border: 1px solid #89B4FA;
}
QComboBox {
    background-color: #313244;
    border: 1px solid #45475A;
    border-radius: 4px;
    padding: 5px 8px;
    color: #CDD6F4;
    min-width: 200px;
}
QComboBox::drop-down {
    border: none;
    padding-right: 8px;
}
QComboBox QAbstractItemView {
    background-color: #313244;
    border: 1px solid #45475A;
    color: #CDD6F4;
    selection-background-color: #45475A;
}
QGroupBox {
    border: 1px solid #45475A;
    border-radius: 6px;
    margin-top: 12px;
    padding-top: 10px;
    padding-left: 4px;
    padding-right: 4px;
    padding-bottom: 4px;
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
QPushButton#start_btn {
    background-color: #89B4FA;
    color: #1E1E2E;
    border: none;
    font-size: 15px;
    font-weight: bold;
    padding: 10px 0;
    border-radius: 6px;
}
QPushButton#start_btn:hover {
    background-color: #B4BEFE;
}
QPushButton#start_btn:pressed {
    background-color: #74C7EC;
}
QLabel#title_label {
    font-size: 18px;
    font-weight: bold;
    color: #CDD6F4;
}
QLabel#subtitle_label {
    font-size: 11px;
    color: #6C7086;
}
QScrollBar:vertical {
    background-color: #1E1E2E;
    width: 8px;
    border-radius: 4px;
}
QScrollBar::handle:vertical {
    background-color: #45475A;
    border-radius: 4px;
    min-height: 20px;
}
QScrollBar::handle:vertical:hover {
    background-color: #585B70;
}
QScrollBar::add-line:vertical,
QScrollBar::sub-line:vertical {
    height: 0px;
}
"""

# ── 本地计时引擎 ──────────────────────────────────────────────────────────────


class LocalTimerEngine:
    """
    本地计时引擎，不依赖网络。

    接收 OCR 上报的游戏时间，本地以 QTimer 每秒递减，
    在野怪刷新前 TIMER_WARN_ADVANCE 秒通过 signals 发射提醒。
    必须在 Qt 主线程中调用 start()，QTimer 要求在主线程创建。
    """

    def __init__(self, signals: AppSignals) -> None:
        self._signals = signals
        self._game_seconds: Optional[float] = None
        self._warned_spawns: set[int] = set()
        self._running: bool = False
        self._timer: Optional[QTimer] = None

    def start(self) -> None:
        """在 Qt 主线程中启动每秒 tick 的 QTimer。"""
        self._running = True
        self._timer = QTimer()
        self._timer.timeout.connect(self._tick)
        self._timer.start(1000)
        logger.info("LocalTimerEngine 已启动")

    def stop(self) -> None:
        """停止 QTimer。"""
        if self._timer is not None:
            self._timer.stop()
            self._timer = None
        self._running = False
        logger.info("LocalTimerEngine 已停止")

    def update_time(self, game_seconds: float) -> None:
        """
        OCR 线程上报识别到的游戏剩余秒数。

        若与本地时间偏差超过 3 秒则强制同步，否则保持本地计时
        （避免 OCR 抖动导致计时跳变）。
        此方法可在非主线程调用，仅修改浮点数（GIL 保护）。
        """
        if self._game_seconds is None:
            self._game_seconds = game_seconds
            logger.info("LocalTimerEngine 初始时间: %.0f 秒", game_seconds)
            return
        diff = abs(self._game_seconds - game_seconds)
        if diff > 3:
            logger.info(
                "LocalTimerEngine 时间偏差 %.1f 秒，强制同步: %.0f → %.0f",
                diff, self._game_seconds, game_seconds,
            )
            self._game_seconds = game_seconds

    def _tick(self) -> None:
        """每秒由 QTimer 在主线程调用，递减计时并检查是否需要发出提醒。"""
        if self._game_seconds is None:
            return
        self._game_seconds = max(0.0, self._game_seconds - 1.0)
        self._check_warnings()

    def _check_warnings(self) -> None:
        """
        检查当前游戏时间是否触发野怪提醒。

        对 SPAWN_SCHEDULE 中每个条目，当距刷新时间剩余
        [TIMER_WARN_ADVANCE-1, TIMER_WARN_ADVANCE+1] 秒区间内触发一次提醒，
        之后标记为已提醒，不再重复。
        """
        for entry in SPAWN_SCHEDULE:
            spawn_time = entry["time"]
            if spawn_time in self._warned_spawns:
                continue
            seconds_left = self._game_seconds - spawn_time
            if TIMER_WARN_ADVANCE - 1 <= seconds_left <= TIMER_WARN_ADVANCE + 1:
                logger.info(
                    "触发野怪提醒: label=%s spawn_time=%d seconds_left=%.0f",
                    entry["label"], spawn_time, seconds_left,
                )
                self._signals.timer_warn_received.emit(
                    bool(entry["boss"]),
                    bool(entry["normal"]),
                    f"{spawn_time // 60:02d}:{spawn_time % 60:02d}",
                    int(seconds_left),
                    entry["label"],
                )
                self._warned_spawns.add(spawn_time)


# ── 离线版技能计时热键管理器 ──────────────────────────────────────────────────


class OfflineHotkeyManager:
    """离线版快捷键管理器，仅注册退出快捷键 Ctrl+Shift+Q。"""

    def __init__(self, signals: AppSignals) -> None:
        self._signals = signals
        self._hotkeys: Optional[GlobalHotKeys] = None

    def start(self) -> None:
        if not _HOTKEYS_AVAILABLE:
            logger.warning("pynput 不可用，跳过热键启动")
            return
        self.stop()

        def _quit_handler() -> None:
            logger.info("快捷键触发: Ctrl+Shift+Q → 退出应用")
            self._signals.quit_requested.emit()

        try:
            self._hotkeys = GlobalHotKeys({"<ctrl>+<shift>+q": _quit_handler})
            self._hotkeys.start()
            logger.info("离线版热键监听已启动")
        except Exception as exc:
            logger.error("启动热键监听失败: %s", exc)
            self._hotkeys = None

    def stop(self) -> None:
        """停止全局快捷键监听（幂等）。"""
        if self._hotkeys is not None:
            try:
                self._hotkeys.stop()
                logger.info("离线版热键监听已停止")
            except Exception as exc:
                logger.debug("停止热键监听时发生异常（可忽略）: %s", exc)
            finally:
                self._hotkeys = None


# ── 离线版 OCR 驱动器 ─────────────────────────────────────────────────────────


class OfflineOCRDriver:
    """
    离线版 OCR 驱动：定时截屏 → 识别 → 上报给 LocalTimerEngine。

    在独立 daemon 线程中运行，避免阻塞 Qt 主线程。
    识别结果直接调用 timer_engine.update_time()，不走网络。
    """

    _MIN_INTERVAL: float = 2.0
    _FAIL_WARN_THRESHOLD: int = 3

    def __init__(
        self,
        capture: "ScreenCapture",
        recognizer: "TimeRecognizer",
        timer_engine: LocalTimerEngine,
        interval: float = 3.0,
    ) -> None:
        self._capture = capture
        self._recognizer = recognizer
        self._timer_engine = timer_engine
        self._interval = max(interval, self._MIN_INTERVAL)
        self._running: bool = False
        self._fail_count: int = 0
        self._total_attempts: int = 0
        self._total_success: int = 0
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        """在 daemon 线程中启动 OCR 循环。"""
        if self._running:
            logger.warning("OfflineOCRDriver 已在运行，忽略重复 start()")
            return
        self._running = True
        self._fail_count = 0
        self._thread = threading.Thread(
            target=self._run_loop,
            name="offline_ocr",
            daemon=True,
        )
        self._thread.start()
        logger.info("OfflineOCRDriver 已启动，间隔 %.1f 秒", self._interval)

    def stop(self) -> None:
        """停止 OCR 循环（设置标志，等待线程自然退出）。"""
        if not self._running:
            return
        logger.info(
            "OfflineOCRDriver 停止：总尝试 %d 次，成功 %d 次",
            self._total_attempts, self._total_success,
        )
        self._running = False

    def _run_loop(self) -> None:
        """OCR 主循环（在独立线程中运行）。"""
        logger.info("OfflineOCR 主循环启动")
        while self._running:
            tick_start = time.monotonic()
            self._ocr_tick()
            elapsed = time.monotonic() - tick_start
            sleep_time = max(0.0, self._interval - elapsed)
            if sleep_time > 0 and self._running:
                time.sleep(sleep_time)
        logger.info("OfflineOCR 主循环已退出")

    def _ocr_tick(self) -> None:
        """执行单次截屏 → OCR → 更新 TimerEngine。"""
        self._total_attempts += 1
        try:
            img = self._capture.capture()
            if img is None:
                self._fail_count += 1
                return

            game_seconds = self._recognizer.get_game_seconds(img)

            if game_seconds is None:
                self._fail_count += 1
                if self._fail_count >= self._FAIL_WARN_THRESHOLD:
                    logger.warning(
                        "OCR 已连续 %d 次识别失败，请检查截图区域设置",
                        self._fail_count,
                    )
                return

            self._fail_count = 0
            self._total_success += 1
            logger.info(
                "OCR 识别成功: %d 秒 (%02d:%02d)",
                game_seconds, game_seconds // 60, game_seconds % 60,
            )
            # 直接上报给本地 TimerEngine，不走网络
            self._timer_engine.update_time(float(game_seconds))

        except Exception as exc:
            self._fail_count += 1
            logger.error("OCR tick 异常（静默跳过）: %s", exc, exc_info=True)


# ── 离线版设置窗口 ────────────────────────────────────────────────────────────


class OfflineSetupWindow(QMainWindow):
    """
    离线版精简设置窗口。

    去掉服务器、密码、昵称、阵营、角色、小队等联网字段，
    仅保留：职业选择、OCR屏幕选择、技能计时配置。
    用户点击"开始"后发出 start_requested 信号。
    """

    start_requested = pyqtSignal(dict)

    def __init__(self, config: AppConfig, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._config = config
        self._setup_window()
        self._build_ui()
        self._apply_config(config)

    # ── 窗口初始化 ─────────────────────────────────────────────────────────────

    def _setup_window(self) -> None:
        self.setWindowTitle(f"百业战助手（离线版）v{VERSION}")
        self.setFixedSize(460, 320)
        self.setStyleSheet(_DARK_STYLE)
        screen = QApplication.primaryScreen()
        if screen:
            geo = screen.availableGeometry()
            x = geo.center().x() - self.width() // 2
            y = geo.center().y() - self.height() // 2
            self.move(x, y)

    # ── 构建 UI ────────────────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)

        root = QVBoxLayout(central)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        # 标题
        root.addLayout(self._build_title())

        # OCR 屏幕选择
        root.addWidget(self._build_ocr_group())

        # 开始按钮
        root.addSpacing(6)
        root.addWidget(self._build_start_button())
        root.addStretch()

    def _build_title(self) -> QVBoxLayout:
        layout = QVBoxLayout()
        layout.setSpacing(2)

        title = QLabel("百业战助手（离线版）")
        title.setObjectName("title_label")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)

        subtitle = QLabel("燕云十六声 · 野怪计时 · 本地运行，无需服务器")
        subtitle.setObjectName("subtitle_label")
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)

        layout.addWidget(title)
        layout.addWidget(subtitle)
        return layout

    def _build_ocr_group(self) -> QGroupBox:
        group = QGroupBox("OCR 设置")
        v = QVBoxLayout(group)
        v.setSpacing(10)
        v.setContentsMargins(16, 20, 16, 14)

        # OCR 屏幕行
        monitor_row = QHBoxLayout()
        monitor_row.setSpacing(12)
        lbl_monitor = QLabel("游戏屏幕:")
        lbl_monitor.setMinimumWidth(70)
        lbl_monitor.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._monitor_combo = QComboBox()
        self._populate_monitors()
        monitor_row.addWidget(lbl_monitor)
        monitor_row.addWidget(self._monitor_combo)
        monitor_row.addStretch()

        # OCR 说明
        ocr_hint = QLabel("选择游戏所在的显示器，程序将自动识别顶部倒计时\n野怪/Boss刷新前30秒会弹出提醒")
        ocr_hint.setStyleSheet("color: #6C7086; font-size: 11px;")
        ocr_hint.setWordWrap(True)

        v.addLayout(monitor_row)
        v.addWidget(ocr_hint)
        return group

    def _populate_monitors(self) -> None:
        """扫描当前显示设备并填充下拉框。"""
        self._monitor_combo.clear()
        try:
            screens = QApplication.screens()
            for i, screen in enumerate(screens):
                geo = screen.geometry()
                name = screen.name() or f"显示器{i + 1}"
                self._monitor_combo.addItem(
                    f"{name} ({geo.width()}x{geo.height()})",
                    userData=i + 1,  # mss monitor index 从1开始
                )
        except Exception:
            self._monitor_combo.addItem("主显示器", userData=1)

    def _build_start_button(self) -> QPushButton:
        self._start_btn = QPushButton("开始")
        self._start_btn.setObjectName("start_btn")
        self._start_btn.setMinimumHeight(44)
        self._start_btn.clicked.connect(self._on_start_clicked)
        return self._start_btn

    # ── 配置回填 ────────────────────────────────────────────────────────────────

    def _apply_config(self, config: AppConfig) -> None:
        # OCR 显示器
        if hasattr(config, "ocr_monitor") and config.ocr_monitor > 0:
            for i in range(self._monitor_combo.count()):
                if self._monitor_combo.itemData(i) == config.ocr_monitor:
                    self._monitor_combo.setCurrentIndex(i)
                    break

    # ── 槽函数 ──────────────────────────────────────────────────────────────────

    def _on_start_clicked(self) -> None:
        ocr_monitor = self._monitor_combo.currentData() or 1

        config_dict: dict = {
            "ocr_monitor": ocr_monitor,
        }

        logger.info("离线版启动: ocr_monitor=%d", ocr_monitor)

        self._start_btn.setEnabled(False)
        self._start_btn.setText("启动中...")
        self.start_requested.emit(config_dict)

    # ── 公共接口 ────────────────────────────────────────────────────────────────

    def switch_to_running_view(self, config_dict: dict) -> None:
        """
        启动成功后将界面切换为离线运行状态面板。
        保留窗口，显示运行状态信息和退出按钮。
        """
        central = QWidget()
        self.setCentralWidget(central)
        self.setFixedSize(480, 420)

        screen = QApplication.primaryScreen()
        if screen:
            geo = screen.availableGeometry()
            x = geo.center().x() - self.width() // 2
            y = geo.center().y() - self.height() // 2
            self.move(x, y)

        layout = QVBoxLayout(central)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)

        # 标题
        title = QLabel("百业战助手（离线版）")
        title.setObjectName("title_label")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)

        # 状态信息
        info_group = QGroupBox("当前状态")
        info_layout = QFormLayout(info_group)
        info_layout.setSpacing(8)
        info_layout.setContentsMargins(20, 24, 20, 16)
        info_layout.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        info_layout.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)

        status_label = QLabel("● 离线模式运行中")
        status_label.setStyleSheet("color: #A6E3A1; font-weight: bold; font-size: 14px;")

        lbl_mode = QLabel("模式:")
        lbl_mode.setMinimumWidth(80)
        lbl_ocr = QLabel("OCR屏幕:")
        lbl_ocr.setMinimumWidth(80)

        info_layout.addRow(lbl_mode, status_label)
        info_layout.addRow(lbl_ocr, QLabel(f"显示器 {config_dict.get('ocr_monitor', 1)}"))

        layout.addWidget(info_group)

        # 快捷键提示
        hotkey_group = QGroupBox("快捷键")
        hotkey_layout = QVBoxLayout(hotkey_group)
        hotkey_layout.setContentsMargins(20, 24, 20, 16)
        hotkey_layout.setSpacing(8)

        hints = ["Ctrl+Shift+Q → 退出"]

        for hint in hints:
            lbl = QLabel(hint)
            lbl.setStyleSheet("color: #A6ADC8; font-size: 13px;")
            lbl.setWordWrap(True)
            lbl.setMinimumWidth(380)
            hotkey_layout.addWidget(lbl)

        layout.addWidget(hotkey_group)

        # 退出按钮
        layout.addStretch()
        quit_btn = QPushButton("退出")
        quit_btn.setStyleSheet(
            "QPushButton { background-color: #F38BA8; color: #1E1E2E; "
            "border: none; font-size: 15px; font-weight: bold; "
            "padding: 10px 0; border-radius: 6px; min-width: 200px; }"
            "QPushButton:hover { background-color: #EBA0AC; }"
        )
        quit_btn.setMinimumHeight(48)
        quit_btn.clicked.connect(QApplication.instance().quit)
        layout.addWidget(quit_btn)


# ── 离线版应用控制器 ──────────────────────────────────────────────────────────


class OfflineController:
    """
    离线版应用生命周期控制器。

    协调配置、本地计时、OCR、热键和覆盖层的初始化、运行和清理。
    不启动任何网络线程。
    """

    def __init__(self) -> None:
        self._config: AppConfig = AppConfig()
        self._signals: AppSignals = AppSignals()
        self._timer_engine: Optional[LocalTimerEngine] = None
        self._overlay: Optional["OverlayWindow"] = None
        self._hotkeys: Optional[OfflineHotkeyManager] = None
        self._ocr_driver: Optional[OfflineOCRDriver] = None
        self._team_monitor: Optional["TeamMonitor"] = None
        self._setup_win: Optional[OfflineSetupWindow] = None
        self._started: bool = False

    def start_setup(self) -> None:
        """加载配置并显示设置窗口。"""
        self._config.load()
        logger.info("离线版配置加载完成: player_class=%s", self._config.player_class)

        self._setup_win = OfflineSetupWindow(self._config)
        self._setup_win.start_requested.connect(self._on_start_requested)
        self._setup_win.show()
        logger.info("离线版设置窗口已显示")

    def _on_start_requested(self, config_dict: dict) -> None:
        """
        用户点击"开始"后在主线程中初始化所有本地组件。

        执行顺序：Overlay → TimerEngine → OCR → HotkeyManager。
        """
        if self._started:
            return
        self._started = True

        # 更新配置
        self._config.ocr_monitor = config_dict.get("ocr_monitor", self._config.ocr_monitor)

        logger.info("离线版启动，配置: %s", config_dict)

        # 1. 启动覆盖层
        if _OVERLAY_AVAILABLE:
            try:
                self._overlay = OverlayWindow(self._signals)
                # 离线版状态标签显示"离线模式"
                self._signals.status_changed.emit("connected")
                self._overlay.show()
                logger.info("覆盖层已启动")
            except Exception as exc:
                logger.error("覆盖层启动失败: %s", exc)
        else:
            logger.warning("OverlayWindow 不可用")

        # 2. 启动本地 TimerEngine（必须在主线程创建 QTimer）
        self._timer_engine = LocalTimerEngine(self._signals)
        self._timer_engine.start()

        # 3. 启动 OCR 驱动
        self._start_ocr(config_dict)

        # 4. 启动热键（仅退出快捷键）
        self._hotkeys = OfflineHotkeyManager(signals=self._signals)
        self._hotkeys.start()

        # 5. 启动队伍状态监测
        self._start_team_monitor(config_dict)

        # 6. 切换设置窗口为运行状态面板
        if self._setup_win is not None:
            self._setup_win.switch_to_running_view(config_dict)

        # 7. 保存配置
        try:
            self._config.save()
        except Exception as exc:
            logger.debug("配置保存时发生异常（可忽略）: %s", exc)

    def _start_ocr(self, config_dict: dict) -> None:
        """根据选择的显示器计算 OCR 区域并启动 OCR 驱动。"""
        if not _OCR_AVAILABLE:
            logger.warning("OCR 模块不可用，跳过 OCR 启动")
            return

        try:
            monitor_index = config_dict.get("ocr_monitor", 1)

            # 通过 Qt 获取对应显示器分辨率，计算默认 OCR 区域
            screens = QApplication.screens()
            # monitor_index 是 mss 的 1-based index，对应 Qt screens 的 0-based
            qt_index = min(monitor_index - 1, len(screens) - 1)
            screen = screens[qt_index]
            geo = screen.geometry()

            region = AppConfig.get_default_ocr_region(geo.width(), geo.height())
            # 加上显示器在桌面坐标系中的偏移（多显示器场景）
            region["left"] += geo.left()
            region["top"] += geo.top()

            capture = ScreenCapture(region)
            recognizer = TimeRecognizer(engine="paddleocr")

            self._ocr_driver = OfflineOCRDriver(
                capture=capture,
                recognizer=recognizer,
                timer_engine=self._timer_engine,
                interval=3.0,
            )
            self._ocr_driver.start()
            logger.info("OfflineOCRDriver 已启动，区域=%s monitor=%d", region, monitor_index)

        except Exception as exc:
            logger.error("OCR 启动失败: %s", exc)

    def _start_team_monitor(self, config_dict: dict) -> None:
        """启动队伍状态监测器，使用和 OCR 相同的显示器索引。"""
        if not _TEAM_MONITOR_AVAILABLE:
            logger.warning("TeamMonitor 模块不可用，跳过队伍监测启动")
            return
        try:
            monitor_index = config_dict.get("ocr_monitor", 1)
            self._team_monitor = TeamMonitor(
                signals=self._signals,
                monitor_index=monitor_index,
                interval=2.0,
            )
            self._team_monitor.start()
            logger.info("TeamMonitor 已启动，monitor=%d", monitor_index)
        except Exception as exc:
            logger.error("TeamMonitor 启动失败: %s", exc)

    def cleanup(self) -> None:
        """退出时清理所有组件（逆初始化顺序）。"""
        logger.info("离线版开始清理所有组件...")

        # 1. 停止 OCR
        if self._ocr_driver is not None:
            try:
                self._ocr_driver.stop()
                logger.info("OCR 已停止")
            except Exception as exc:
                logger.debug("OCR 停止时发生异常（可忽略）: %s", exc)
            self._ocr_driver = None

        # 2. 停止队伍状态监测
        if self._team_monitor is not None:
            try:
                self._team_monitor.stop()
                logger.info("TeamMonitor 已停止")
            except Exception as exc:
                logger.debug("TeamMonitor 停止时发生异常（可忽略）: %s", exc)
            self._team_monitor = None

        # 4. 停止热键监听
        if self._hotkeys is not None:
            try:
                self._hotkeys.stop()
                logger.info("热键监听已停止")
            except Exception as exc:
                logger.debug("热键停止时发生异常（可忽略）: %s", exc)
            self._hotkeys = None

        # 5. 停止 TimerEngine
        if self._timer_engine is not None:
            try:
                self._timer_engine.stop()
                logger.info("TimerEngine 已停止")
            except Exception as exc:
                logger.debug("TimerEngine 停止时发生异常（可忽略）: %s", exc)
            self._timer_engine = None

        # 6. 关闭覆盖层
        if self._overlay is not None:
            try:
                self._overlay.close()
                logger.info("覆盖层已关闭")
            except Exception as exc:
                logger.debug("覆盖层关闭时发生异常（可忽略）: %s", exc)
            self._overlay = None

        # 7. 保存配置
        try:
            self._config.save()
            logger.info("配置已保存")
        except Exception as exc:
            logger.debug("配置保存时发生异常（可忽略）: %s", exc)

        logger.info("离线版清理完成")


# ── 主函数 ────────────────────────────────────────────────────────────────────


def main() -> None:
    """离线版客户端程序入口。"""
    app = QApplication(sys.argv)
    app.setApplicationName("百业战助手（离线版）")
    app.setOrganizationName("YanyunTools")

    controller = OfflineController()

    # 连接退出快捷键信号（Ctrl+Shift+Q）
    controller._signals.quit_requested.connect(app.quit)

    # 注册退出清理（双重保险：Qt 信号 + atexit）
    app.aboutToQuit.connect(controller.cleanup)
    atexit.register(controller.cleanup)

    # 显示设置窗口
    controller.start_setup()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
