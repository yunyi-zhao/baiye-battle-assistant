"""
设置界面模块。

提供游戏前的配置界面，让用户填写昵称、服务器地址、阵营、角色和职业。
指挥角色可额外进行 OCR 校准。
用户点击"加入战场"后发出 join_requested 信号，携带完整配置信息。
"""

from __future__ import annotations

import logging
from typing import Optional

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QFont, QPalette, QColor
from PyQt6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .config import AppConfig, PLAYER_CLASSES
from .version import VERSION

logger = logging.getLogger(__name__)

# 深色主题样式表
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
QRadioButton {
    spacing: 8px;
    color: #CDD6F4;
    min-width: 60px;
    padding: 2px 4px;
}
QRadioButton::indicator {
    width: 14px;
    height: 14px;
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
QPushButton#join_btn {
    background-color: #89B4FA;
    color: #1E1E2E;
    border: none;
    font-size: 15px;
    font-weight: bold;
    padding: 10px 0;
    border-radius: 6px;
}
QPushButton#join_btn:hover {
    background-color: #B4BEFE;
}
QPushButton#join_btn:pressed {
    background-color: #74C7EC;
}
QPushButton#ocr_btn {
    background-color: #A6E3A1;
    color: #1E1E2E;
    border: none;
    border-radius: 4px;
    padding: 6px 12px;
}
QPushButton#ocr_btn:hover {
    background-color: #94E2D5;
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
QScrollArea {
    border: none;
    background-color: #1E1E2E;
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


class SetupWindow(QMainWindow):
    """
    游戏前配置窗口。

    显示服务器地址、昵称、阵营、角色、职业等设置项。
    用户点击"加入战场"后发出 join_requested 信号。
    """

    # 信号：用户点击"加入战场"，携带完整配置 dict
    # 字段：server_url, name, team, role, player_class, ocr_enabled, ocr_region
    join_requested = pyqtSignal(dict)

    # 信号：用户请求 OCR 校准
    ocr_calibrate_requested = pyqtSignal()

    def __init__(self, config: AppConfig, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._config = config
        self._setup_window()
        self._build_ui()
        self._apply_config(config)
        self._connect_signals()

    # ── 窗口初始化 ─────────────────────────────────────────────────────────────

    def _setup_window(self) -> None:
        """设置窗口属性：标题、大小、居中、深色主题。"""
        self.setWindowTitle(f"百业战协同助手 v{VERSION}")
        self.setFixedSize(480, 850)
        self.setStyleSheet(_DARK_STYLE)

        # 居中显示
        screen = QApplication.primaryScreen()
        if screen:
            geo = screen.availableGeometry()
            x = geo.center().x() - self.width() // 2
            y = geo.center().y() - self.height() // 2
            self.move(x, y)

    # ── 构建 UI ────────────────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        """构建完整的界面布局。"""
        central = QWidget()
        self.setCentralWidget(central)

        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(24, 20, 24, 20)
        root_layout.setSpacing(14)

        # 标题区域
        root_layout.addLayout(self._build_title())

        # 连接信息
        root_layout.addWidget(self._build_connection_group())

        # 阵营 & 角色
        root_layout.addWidget(self._build_team_role_group())

        # 职业 & OCR
        root_layout.addWidget(self._build_class_ocr_group())

        # 技能计时（可选）
        root_layout.addWidget(self._build_skill_timer_group())

        # 加入按钮
        root_layout.addSpacing(6)
        root_layout.addWidget(self._build_join_button())
        root_layout.addStretch()

    def _build_title(self) -> QVBoxLayout:
        """标题和副标题布局。"""
        layout = QVBoxLayout()
        layout.setSpacing(2)

        title = QLabel("百业战协同助手")
        title.setObjectName("title_label")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)

        subtitle = QLabel("燕云十六声 · 百业战实时协同")
        subtitle.setObjectName("subtitle_label")
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)

        layout.addWidget(title)
        layout.addWidget(subtitle)
        return layout

    def _build_connection_group(self) -> QGroupBox:
        """服务器地址和昵称输入组。"""
        group = QGroupBox("连接设置")
        form = QFormLayout(group)
        form.setSpacing(10)
        form.setContentsMargins(16, 20, 16, 14)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        # 标签列固定宽度，确保"房间密码:"等字不被截断
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)

        self._server_input = QLineEdit()
        self._server_input.setPlaceholderText("ws://127.0.0.1:9600")

        self._password_input = QLineEdit()
        self._password_input.setPlaceholderText("无密码请留空")
        self._password_input.setEchoMode(QLineEdit.EchoMode.Password)

        self._name_input = QLineEdit()
        self._name_input.setPlaceholderText("请输入昵称（最多8字）")
        self._name_input.setMaxLength(8)

        # 用带固定宽度标签的方式，确保标签不被截断
        lbl_server = QLabel("服务器:")
        lbl_server.setMinimumWidth(70)
        lbl_password = QLabel("房间密码:")
        lbl_password.setMinimumWidth(70)
        lbl_name = QLabel("昵称:")
        lbl_name.setMinimumWidth(70)

        form.addRow(lbl_server, self._server_input)
        form.addRow(lbl_password, self._password_input)
        form.addRow(lbl_name, self._name_input)
        return group

    def _build_team_role_group(self) -> QGroupBox:
        """阵营、角色和小队选择组。"""
        group = QGroupBox("队伍设置")
        v_layout = QVBoxLayout(group)
        v_layout.setSpacing(10)
        v_layout.setContentsMargins(16, 20, 16, 14)

        # 阵营行（用 QButtonGroup 隔离，避免和角色互斥冲突）
        team_row = QHBoxLayout()
        team_row.setSpacing(12)
        team_label = QLabel("阵营:")
        team_label.setMinimumWidth(50)
        team_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._team_attack = QRadioButton("攻击队")
        self._team_defense = QRadioButton("防守队")
        self._team_group = QButtonGroup(group)
        self._team_group.addButton(self._team_attack)
        self._team_group.addButton(self._team_defense)
        self._team_attack.setChecked(True)
        team_row.addWidget(team_label)
        team_row.addWidget(self._team_attack)
        team_row.addWidget(self._team_defense)
        team_row.addStretch()

        # 角色行（独立 QButtonGroup）
        role_row = QHBoxLayout()
        role_row.setSpacing(12)
        role_label = QLabel("角色:")
        role_label.setMinimumWidth(50)
        role_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._role_commander = QRadioButton("指挥")
        self._role_member = QRadioButton("队员")
        self._role_group = QButtonGroup(group)
        self._role_group.addButton(self._role_commander)
        self._role_group.addButton(self._role_member)
        self._role_member.setChecked(True)
        role_row.addWidget(role_label)
        role_row.addWidget(self._role_commander)
        role_row.addWidget(self._role_member)
        role_row.addStretch()

        # 小队行（下拉框，选项随阵营动态变化）
        squad_row = QHBoxLayout()
        squad_row.setSpacing(12)
        squad_label = QLabel("小队:")
        squad_label.setMinimumWidth(50)
        squad_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._squad_combo = QComboBox()
        self._squad_combo.setMinimumWidth(120)
        self._squad_combo.setMaximumWidth(150)
        # 初始填充攻击队小队选项
        self._populate_squad_options("attack")
        squad_row.addWidget(squad_label)
        squad_row.addWidget(self._squad_combo)
        squad_row.addStretch()

        v_layout.addLayout(team_row)
        v_layout.addLayout(role_row)
        v_layout.addLayout(squad_row)
        return group

    def _populate_squad_options(self, team: str) -> None:
        """根据阵营填充小队下拉框选项，保留当前选中编号（如可能）。"""
        current_squad = self._squad_combo.currentIndex() + 1 if self._squad_combo.count() > 0 else 1
        self._squad_combo.clear()
        if team == "attack":
            prefix = "进攻"
            count = 3
        else:
            prefix = "防守"
            count = 3
        for i in range(1, count + 1):
            self._squad_combo.addItem(f"{prefix}{i}队")
        # 恢复之前选中的编号（若超出范围则选第1队）
        idx = (current_squad - 1) if 0 < current_squad <= count else 0
        self._squad_combo.setCurrentIndex(idx)

    def _build_class_ocr_group(self) -> QGroupBox:
        """职业选择和 OCR 校准组。"""
        group = QGroupBox("职业设置")
        v_layout = QVBoxLayout(group)
        v_layout.setSpacing(10)
        v_layout.setContentsMargins(16, 20, 16, 14)

        # 职业下拉行
        class_row = QHBoxLayout()
        class_row.setSpacing(12)
        class_label = QLabel("职业:")
        class_label.setMinimumWidth(50)
        class_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._class_combo = QComboBox()
        self._class_combo.addItems(PLAYER_CLASSES)
        class_row.addWidget(class_label)
        class_row.addWidget(self._class_combo)
        class_row.addStretch()

        # OCR 显示器选择（仅指挥可见）
        monitor_row = QHBoxLayout()
        monitor_row.setSpacing(12)
        monitor_label = QLabel("OCR屏幕:")
        monitor_label.setMinimumWidth(50)
        monitor_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._monitor_combo = QComboBox()
        self._populate_monitors()
        self._monitor_combo.setVisible(False)
        monitor_label_ref = monitor_label  # 保存引用用于显示/隐藏
        self._monitor_label = monitor_label_ref
        self._monitor_label.setVisible(False)
        monitor_row.addWidget(monitor_label)
        monitor_row.addWidget(self._monitor_combo)
        monitor_row.addStretch()

        # OCR 校准按钮（仅指挥可见）
        ocr_row = QHBoxLayout()
        ocr_row.setSpacing(12)
        ocr_row.addSpacing(62)  # 与标签宽度对齐
        self._ocr_btn = QPushButton("OCR 区域校准")
        self._ocr_btn.setObjectName("ocr_btn")
        self._ocr_btn.setToolTip("点击后框选游戏内计时区域，用于自动识别剩余时间")
        self._ocr_btn.setVisible(False)  # 默认隐藏，选指挥后显示
        ocr_row.addWidget(self._ocr_btn)
        ocr_row.addStretch()

        v_layout.addLayout(class_row)
        v_layout.addLayout(monitor_row)
        v_layout.addLayout(ocr_row)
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
                    userData=i + 1,  # mss 的 monitor index 从1开始
                )
        except Exception:
            self._monitor_combo.addItem("主显示器", userData=1)

    def _build_skill_timer_group(self) -> QGroupBox:
        """技能计时配置组（可选）。"""
        group = QGroupBox("技能计时（可选）")
        form = QFormLayout(group)
        form.setSpacing(10)
        form.setContentsMargins(16, 20, 16, 14)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)

        self._skill_key_input = QLineEdit()
        self._skill_key_input.setPlaceholderText("如 z 或 <ctrl>+q")
        self._skill_key_input.setMaxLength(16)

        self._skill_name_input = QLineEdit()
        self._skill_name_input.setPlaceholderText("如 真气护盾")
        self._skill_name_input.setMaxLength(16)

        duration_row = QHBoxLayout()
        duration_row.setSpacing(8)
        self._skill_duration_input = QLineEdit()
        self._skill_duration_input.setPlaceholderText("如 9")
        self._skill_duration_input.setMaxLength(4)
        self._skill_duration_input.setMaximumWidth(120)
        self._skill_duration_input.setMinimumWidth(120)
        duration_suffix = QLabel("秒")
        duration_suffix.setMinimumWidth(20)
        duration_row.addWidget(self._skill_duration_input)
        duration_row.addWidget(duration_suffix)
        duration_row.addStretch()

        lbl_key = QLabel("按键:")
        lbl_key.setMinimumWidth(70)
        lbl_name = QLabel("技能名称:")
        lbl_name.setMinimumWidth(70)
        lbl_dur = QLabel("持续时间:")
        lbl_dur.setMinimumWidth(70)

        form.addRow(lbl_key, self._skill_key_input)
        form.addRow(lbl_name, self._skill_name_input)
        form.addRow(lbl_dur, duration_row)
        return group

    def _build_join_button(self) -> QPushButton:
        """加入战场按钮。"""
        self._join_btn = QPushButton("加入战场")
        self._join_btn.setObjectName("join_btn")
        self._join_btn.setMinimumHeight(44)
        return self._join_btn

    # ── 配置回填 ────────────────────────────────────────────────────────────────

    def _apply_config(self, config: AppConfig) -> None:
        """将 AppConfig 的值回填到界面控件。"""
        self._server_input.setText(config.server_url)
        self._password_input.setText(config.room_password)
        self._name_input.setText(config.name)

        # 阵营
        if config.team == "defense":
            self._team_defense.setChecked(True)
        else:
            self._team_attack.setChecked(True)

        # 角色
        if config.role == "commander":
            self._role_commander.setChecked(True)
            self._ocr_btn.setVisible(True)
        else:
            self._role_member.setChecked(True)
            self._ocr_btn.setVisible(False)
            self._monitor_combo.setVisible(False)
            self._monitor_label.setVisible(False)

        # OCR 显示器（回填）
        if hasattr(config, 'ocr_monitor') and config.ocr_monitor > 0:
            for i in range(self._monitor_combo.count()):
                if self._monitor_combo.itemData(i) == config.ocr_monitor:
                    self._monitor_combo.setCurrentIndex(i)
                    break

        # 职业
        idx = self._class_combo.findText(config.player_class)
        if idx >= 0:
            self._class_combo.setCurrentIndex(idx)

        # 小队（先刷新选项再设置编号）
        self._populate_squad_options(config.team)
        squad_idx = max(0, config.squad - 1)
        if squad_idx < self._squad_combo.count():
            self._squad_combo.setCurrentIndex(squad_idx)

        # 技能计时
        self._skill_key_input.setText(config.skill_timer_key)
        self._skill_name_input.setText(config.skill_timer_name if config.skill_timer_name != "技能" else "")
        duration_val = config.skill_timer_duration
        self._skill_duration_input.setText(str(duration_val) if duration_val > 0 else "")

    # ── 信号连接 ────────────────────────────────────────────────────────────────

    def _connect_signals(self) -> None:
        """连接内部控件的信号到槽函数。"""
        self._role_commander.toggled.connect(self._on_role_changed)
        self._team_attack.toggled.connect(self._on_team_changed)
        self._join_btn.clicked.connect(self._on_join_clicked)
        self._ocr_btn.clicked.connect(self.ocr_calibrate_requested.emit)

    # ── 槽函数 ──────────────────────────────────────────────────────────────────

    def _on_role_changed(self, is_commander: bool) -> None:
        """角色切换时显示/隐藏 OCR 相关控件。"""
        self._ocr_btn.setVisible(is_commander)
        self._monitor_combo.setVisible(is_commander)
        self._monitor_label.setVisible(is_commander)

    def _on_team_changed(self, is_attack: bool) -> None:
        """阵营切换时更新小队选项。"""
        team = "attack" if is_attack else "defense"
        self._populate_squad_options(team)

    def _on_join_clicked(self) -> None:
        """用户点击"加入战场"：校验输入，发出 join_requested 信号。"""
        server_url = self._server_input.text().strip()
        room_password = self._password_input.text()  # 密码不做 strip，保留用户原始输入
        name = self._name_input.text().strip()

        # 输入校验
        if not server_url:
            self._show_error("请填写服务器地址")
            self._server_input.setFocus()
            return

        if not server_url.startswith(("ws://", "wss://")):
            self._show_error("服务器地址应以 ws:// 或 wss:// 开头")
            self._server_input.setFocus()
            return

        if not name:
            self._show_error("请填写昵称")
            self._name_input.setFocus()
            return

        team = "attack" if self._team_attack.isChecked() else "defense"
        role = "commander" if self._role_commander.isChecked() else "member"
        player_class = self._class_combo.currentText()
        squad = self._squad_combo.currentIndex() + 1  # 1-based

        # 技能计时参数（可选）
        skill_timer_key = self._skill_key_input.text().strip()
        skill_timer_name = self._skill_name_input.text().strip() or "技能"
        skill_timer_duration_text = self._skill_duration_input.text().strip()
        try:
            skill_timer_duration = int(skill_timer_duration_text) if skill_timer_duration_text else 0
        except ValueError:
            skill_timer_duration = 0

        # OCR 显示器索引（mss monitor index，从1开始）
        ocr_monitor = self._monitor_combo.currentData() or 1

        config_dict: dict = {
            "server_url": server_url,
            "room_password": room_password,
            "name": name,
            "team": team,
            "role": role,
            "player_class": player_class,
            "squad": squad,
            "ocr_monitor": ocr_monitor,
            "skill_timer_key": skill_timer_key,
            "skill_timer_name": skill_timer_name,
            "skill_timer_duration": skill_timer_duration,
        }

        logger.info(
            "用户点击加入: server=%s name=%s team=%s role=%s class=%s skill_key=%s",
            server_url, name, team, role, player_class, skill_timer_key,
        )

        # 禁用按钮防止重复点击，连接失败后由外部恢复
        self._join_btn.setEnabled(False)
        self._join_btn.setText("连接中...")
        self.join_requested.emit(config_dict)

    def _show_error(self, message: str) -> None:
        """显示错误对话框。"""
        QMessageBox.warning(self, "输入错误", message)

    # ── 公共接口 ────────────────────────────────────────────────────────────────

    def restore_join_button(self) -> None:
        """连接失败后恢复加入按钮状态，允许用户重试。"""
        self._join_btn.setEnabled(True)
        self._join_btn.setText("加入战场")

    def switch_to_connected_view(self, config_dict: dict) -> None:
        """
        连接成功后，将界面切换为状态面板。
        保留窗口（可通过右上角X关闭），显示当前连接信息和退出按钮。
        """
        # 清空当前界面
        central = QWidget()
        self.setCentralWidget(central)
        self.setFixedSize(480, 520)

        # 居中更新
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
        title = QLabel("百业战协同助手")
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

        status_label = QLabel("● 已连接")
        status_label.setStyleSheet("color: #00CC44; font-weight: bold; font-size: 14px;")

        lbl_conn = QLabel("连接:")
        lbl_conn.setMinimumWidth(80)
        lbl_team = QLabel("阵营:")
        lbl_team.setMinimumWidth(80)
        lbl_squad = QLabel("小队:")
        lbl_squad.setMinimumWidth(80)
        lbl_role = QLabel("角色:")
        lbl_role.setMinimumWidth(80)
        lbl_nick = QLabel("昵称:")
        lbl_nick.setMinimumWidth(80)
        lbl_cls = QLabel("职业:")
        lbl_cls.setMinimumWidth(80)
        lbl_srv = QLabel("服务器:")
        lbl_srv.setMinimumWidth(80)

        team_val = config_dict.get("team", "attack")
        team_text = "攻击队" if team_val == "attack" else "防守队"
        squad_num = config_dict.get("squad", 1)
        squad_prefix = "进攻" if team_val == "attack" else "防守"
        squad_text = f"{squad_prefix}{squad_num}队"
        role_text = "指挥" if config_dict.get("role") == "commander" else "队员"

        srv_lbl = QLabel(config_dict.get("server_url", ""))
        srv_lbl.setWordWrap(True)

        info_layout.addRow(lbl_conn, status_label)
        info_layout.addRow(lbl_team, QLabel(team_text))
        info_layout.addRow(lbl_squad, QLabel(squad_text))
        info_layout.addRow(lbl_role, QLabel(role_text))
        info_layout.addRow(lbl_nick, QLabel(config_dict.get("name", "")))
        info_layout.addRow(lbl_cls, QLabel(config_dict.get("player_class", "")))
        info_layout.addRow(lbl_srv, srv_lbl)

        layout.addWidget(info_group)

        # 快捷键提示
        hotkey_group = QGroupBox("快捷键")
        hotkey_layout = QVBoxLayout(hotkey_group)
        hotkey_layout.setContentsMargins(20, 24, 20, 16)
        hotkey_layout.setSpacing(8)

        hints = []
        if config_dict.get("role") == "commander":
            hints.append("Ctrl+1 进攻  |  Ctrl+2 防守  |  Ctrl+3 集合")

        skill_key = config_dict.get("skill_timer_key", "")
        skill_name = config_dict.get("skill_timer_name", "")
        if skill_key and skill_name:
            hints.append(f"{skill_key.upper()} → {skill_name} 计时广播")

        hints.append("Ctrl+Shift+Q → 退出")

        for hint in hints:
            lbl = QLabel(hint)
            lbl.setStyleSheet("color: #A6ADC8; font-size: 13px;")
            lbl.setWordWrap(True)
            lbl.setMinimumWidth(380)
            hotkey_layout.addWidget(lbl)

        layout.addWidget(hotkey_group)

        # 退出按钮
        layout.addStretch()
        quit_btn = QPushButton("退出战场")
        quit_btn.setObjectName("join_btn")
        quit_btn.setStyleSheet(
            "QPushButton { background-color: #F38BA8; color: #1E1E2E; "
            "border: none; font-size: 15px; font-weight: bold; "
            "padding: 10px 0; border-radius: 6px; min-width: 200px; }"
            "QPushButton:hover { background-color: #EBA0AC; }"
        )
        quit_btn.setMinimumHeight(48)
        quit_btn.clicked.connect(QApplication.instance().quit)
        layout.addWidget(quit_btn)

    def get_current_values(self) -> dict:
        """获取当前界面上所有控件的值（不触发信号）。"""
        skill_timer_duration_text = self._skill_duration_input.text().strip()
        try:
            skill_timer_duration = int(skill_timer_duration_text) if skill_timer_duration_text else 0
        except ValueError:
            skill_timer_duration = 0
        return {
            "server_url": self._server_input.text().strip(),
            "room_password": self._password_input.text(),
            "name": self._name_input.text().strip(),
            "team": "attack" if self._team_attack.isChecked() else "defense",
            "role": "commander" if self._role_commander.isChecked() else "member",
            "player_class": self._class_combo.currentText(),
            "squad": self._squad_combo.currentIndex() + 1,
            "skill_timer_key": self._skill_key_input.text().strip(),
            "skill_timer_name": self._skill_name_input.text().strip() or "技能",
            "skill_timer_duration": skill_timer_duration,
        }
