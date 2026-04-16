"""
队伍状态监测模块。

每2秒截取左下角队伍列表区域，通过颜色分析判断：
1. 每个队员的存活状态（存活/死亡）
2. 每个队员的职业类型（坦克/治疗/DPS）
3. 每个队员是否在附近（亮/暗）
4. 周围队友数量

触发提醒条件：
- 死亡人数 >= 5 → 提醒撤退
- 某小队的治疗死亡 → 提醒该小队注意

颜色阈值基于 test_output/team_fight_*.png 截图分析：
- 截图样本来自 563×619 局部截图，对应游戏屏幕左下角队伍列表区域
- 死亡格子：V < 45（亮度极低，如17m30s样本中 V=29/39/41）
- 暗淡格子（不在附近）：45 <= V < 65
- 正常存活：V >= 65
- 职业 H 值（OpenCV 0-180 范围）：
    坦克（黄/橙）: H = 5-35
    治疗（绿）:    H = 36-90
    DPS（蓝/青）:  H = 91-130
"""

import logging
import threading
import time
from typing import Optional
import mss
from PIL import Image
import numpy as np

logger = logging.getLogger(__name__)

# ── 队伍列表区域比例（相对于游戏全屏） ────────────────────────────────────────
# 基于 test_output/team_fight_*.png 样本分析：
# - 截图样本 563×619，推算来自约 2560×1440 游戏屏幕左下角
# - 格子区域占截图内：x=0%~78%, y=10%~90%
# - 加宽捕获范围确保完整覆盖，内部再裁剪标题行
TEAM_LIST_REGION_RATIO = {
    "left":   0.011,   # 贴近屏幕左边缘
    "top":    0.594,   # 精确到网格顶部
    "width":  0.184,   # 精确到网格宽度
    "height": 0.191,   # 精确到网格高度（5行）
}

# 不再需要跳过标题行，区域已精确裁剪到网格本身
GRID_TOP_SKIP_RATIO = 0.0
# 使用整个裁剪宽度
GRID_RIGHT_RATIO = 1.0

# ── 网格配置 ──────────────────────────────────────────────────────────────────
GRID_COLS = 3   # 3个小队（列）
GRID_ROWS = 5   # 每队5人（行）

# ── 颜色判定阈值（HSV，OpenCV V/S 范围 0-255，H 范围 0-180） ─────────────────

# 死亡检测：整格平均亮度 V 低于此值
# 样本数据：死亡格 V ≈ 29-41，存活暗格 V ≈ 50-80
# 实测数据（2560x1440录像多帧验证）：
#   死亡格: V ≈ 48-52（10min帧中 [0][1] V=49.6, [0][3] V=48.4）
#   暗淡格(不在附近): V ≈ 52-80（第一列暗格 V=64-78）
#   正常存活: V ≈ 85+（明亮格 V=90-135）
#   存活且在附近的格子 S 通常 > 80
DEATH_BRIGHTNESS_THRESHOLD = 52

DIM_BRIGHTNESS_THRESHOLD = 85

# 空格子：S和V都很低
EMPTY_SATURATION_THRESHOLD = 20
EMPTY_BRIGHTNESS_THRESHOLD = 35

# 职业颜色判定（H 通道，OpenCV 0-180）
# 实测数据（14min/17min/19min多帧验证）：
#   坦克(黄/橙): H ≈ 13-42, S > 100, V > 85
#   治疗(绿):    H ≈ 43-82, S > 80
#   DPS(蓝/青):  H ≈ 83-132, S > 60
ROLE_HUE_RANGES = {
    "tank":   (5,  42),
    "healer": (43, 82),
    "dps":    (83, 132),
}

ROLE_MIN_SATURATION = 40

# 内边距：分析格子颜色时跳过边缘像素（边框/文字区域）
CELL_PADDING_RATIO = 0.10   # 格子宽/高各留10%边距


class PlayerSlot:
    """单个队员格子的状态。"""

    def __init__(self) -> None:
        self.occupied: bool = False   # 该位置是否有人
        self.alive: bool = True       # 是否存活
        self.nearby: bool = True      # 是否在附近
        self.role: str = "dps"        # "tank" / "healer" / "dps"

    def __repr__(self) -> str:
        if not self.occupied:
            return "PlayerSlot(empty)"
        status = "alive" if self.alive else "dead"
        loc = "nearby" if self.nearby else "far"
        return f"PlayerSlot({status},{loc},{self.role})"


class TeamStatus:
    """整个队伍的状态快照（3队 × 5人）。"""

    def __init__(self) -> None:
        # slots[col][row]，col=小队(0-2)，row=位置(0-4)
        self.slots: list[list[PlayerSlot]] = [
            [PlayerSlot() for _ in range(GRID_ROWS)]
            for _ in range(GRID_COLS)
        ]

    @property
    def total_players(self) -> int:
        """有人的格子总数。"""
        return sum(1 for col in self.slots for s in col if s.occupied)

    @property
    def dead_count(self) -> int:
        """已死亡的人数。"""
        return sum(1 for col in self.slots for s in col if s.occupied and not s.alive)

    @property
    def nearby_count(self) -> int:
        """存活且在附近的人数。"""
        return sum(
            1 for col in self.slots for s in col
            if s.occupied and s.alive and s.nearby
        )

    def squad_healer_dead(self, squad_idx: int) -> bool:
        """检查指定小队（0-based）中是否有治疗已死亡。"""
        if squad_idx >= len(self.slots):
            return False
        return any(
            s.occupied and s.role == "healer" and not s.alive
            for s in self.slots[squad_idx]
        )


class TeamMonitor:
    """
    队伍状态监测器。

    在独立 daemon 线程中每隔 interval 秒截屏一次，分析左下角队伍列表的
    颜色信息，通过 AppSignals 回调通知状态变化。

    使用方式：
        monitor = TeamMonitor(signals, monitor_index=1)
        monitor.start()
        # ...
        monitor.stop()
    """

    def __init__(
        self,
        signals,               # AppSignals 实例
        monitor_index: int = 1,  # mss 显示器索引（1-based）
        interval: float = 2.0,
    ) -> None:
        self._signals = signals
        self._monitor_index = monitor_index
        self._interval = interval
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._last_status: Optional[TeamStatus] = None

        # 提醒冷却状态
        self._retreat_warned: bool = False        # 是否已发出撤退提醒
        self._healer_warned: set[int] = set()     # 已发出治疗死亡提醒的小队索引

    # ── 生命周期 ───────────────────────────────────────────────────────────────

    def start(self) -> None:
        """启动监测线程。"""
        if self._running:
            logger.warning("TeamMonitor 已在运行，忽略重复 start()")
            return
        self._running = True
        self._retreat_warned = False
        self._healer_warned.clear()
        self._thread = threading.Thread(
            target=self._run,
            daemon=True,
            name="team_monitor",
        )
        self._thread.start()
        logger.info(
            "TeamMonitor 已启动: monitor=%d, interval=%.1fs",
            self._monitor_index, self._interval,
        )

    def stop(self) -> None:
        """停止监测线程（设置标志，等待线程自然退出）。"""
        self._running = False
        logger.info("TeamMonitor 已停止")

    # ── 内部主循环 ─────────────────────────────────────────────────────────────

    def _run(self) -> None:
        while self._running:
            try:
                self._tick()
            except Exception as exc:
                logger.error("TeamMonitor tick 异常: %s", exc, exc_info=True)
            time.sleep(self._interval)

    def _tick(self) -> None:
        """单次检测：截屏 → 分析 → 发出提醒/更新显示。"""
        img = self._capture_team_area()
        if img is None:
            return

        status = self._analyze(img)
        self._last_status = status

        # 更新附近队友数量显示（通过 send_confirmed 显示在 Overlay）
        total = status.total_players
        if total > 0:
            nearby = status.nearby_count
            dead = status.dead_count
            self._signals.send_confirmed.emit(
                f"附近队友: {nearby}/{total}  死亡: {dead}"
            )

        # 检查提醒条件
        self._check_alerts(status)

    # ── 截屏 ───────────────────────────────────────────────────────────────────

    def _capture_team_area(self) -> Optional[Image.Image]:
        """截取游戏屏幕左下角队伍列表区域。"""
        try:
            with mss.mss() as sct:
                monitors = sct.monitors
                if self._monitor_index >= len(monitors):
                    logger.warning(
                        "TeamMonitor: monitor_index=%d 超出范围（共%d个显示器），使用主显示器",
                        self._monitor_index, len(monitors) - 1,
                    )
                    mon = monitors[1]
                else:
                    mon = monitors[self._monitor_index]

                sw = mon["width"]
                sh = mon["height"]
                region = {
                    "left":   mon["left"] + int(sw * TEAM_LIST_REGION_RATIO["left"]),
                    "top":    mon["top"]  + int(sh * TEAM_LIST_REGION_RATIO["top"]),
                    "width":  int(sw * TEAM_LIST_REGION_RATIO["width"]),
                    "height": int(sh * TEAM_LIST_REGION_RATIO["height"]),
                }
                shot = sct.grab(region)
                return Image.frombytes("RGB", (shot.width, shot.height), shot.rgb)
        except Exception as exc:
            logger.debug("TeamMonitor 截屏失败: %s", exc)
            return None

    # ── 图像分析 ───────────────────────────────────────────────────────────────

    def _analyze(self, img: Image.Image) -> TeamStatus:
        """
        分析队伍列表图像，返回完整状态快照。

        分析流程：
        1. 跳过顶部标题行（GRID_TOP_SKIP_RATIO）
        2. 只取左侧格子区域（GRID_RIGHT_RATIO）
        3. 将剩余区域均分为 GRID_COLS × GRID_ROWS 格
        4. 对每格分析亮度（死亡/暗淡/存活）和颜色（职业）
        """
        import cv2  # 延迟导入，避免模块不可用时启动失败

        arr = np.array(img)
        hsv = cv2.cvtColor(arr, cv2.COLOR_RGB2HSV)

        cap_h, cap_w = arr.shape[:2]

        # 跳过标题行，只分析格子区域
        grid_y_start = int(cap_h * GRID_TOP_SKIP_RATIO)
        grid_y_end = cap_h                          # 底部全取
        grid_x_start = 0
        grid_x_end = int(cap_w * GRID_RIGHT_RATIO)  # 右边去掉背景

        grid_w = grid_x_end - grid_x_start
        grid_h = grid_y_end - grid_y_start

        cell_w = grid_w // GRID_COLS
        cell_h = grid_h // GRID_ROWS

        # 内边距像素数
        pad_x = max(1, int(cell_w * CELL_PADDING_RATIO))
        pad_y = max(1, int(cell_h * CELL_PADDING_RATIO))

        status = TeamStatus()

        for col in range(GRID_COLS):
            for row in range(GRID_ROWS):
                x1 = grid_x_start + col * cell_w + pad_x
                y1 = grid_y_start + row * cell_h + pad_y
                x2 = grid_x_start + (col + 1) * cell_w - pad_x
                y2 = grid_y_start + (row + 1) * cell_h - pad_y

                # 防止越界
                x2 = min(x2, cap_w)
                y2 = min(y2, cap_h)

                if x2 <= x1 or y2 <= y1:
                    continue

                cell_hsv = hsv[y1:y2, x1:x2]
                self._analyze_cell(cell_hsv, status.slots[col][row])

        return status

    def _analyze_cell(self, cell_hsv: np.ndarray, slot: PlayerSlot) -> None:
        """
        分析单个格子的 HSV 数据，填写 PlayerSlot 状态。

        判断顺序：空格子 → 死亡 → 暗淡（不在附近） → 存活 → 职业颜色。
        """
        if cell_hsv.size == 0:
            slot.occupied = False
            return

        avg_h = float(np.mean(cell_hsv[:, :, 0]))
        avg_s = float(np.mean(cell_hsv[:, :, 1]))
        avg_v = float(np.mean(cell_hsv[:, :, 2]))

        # 空格子：饱和度极低 + 亮度极低
        if avg_s < EMPTY_SATURATION_THRESHOLD and avg_v < EMPTY_BRIGHTNESS_THRESHOLD:
            slot.occupied = False
            return

        slot.occupied = True

        # 死亡检测：亮度极低
        if avg_v < DEATH_BRIGHTNESS_THRESHOLD:
            slot.alive = False
            slot.nearby = False
            # 死亡时尝试用高饱和度像素判断职业（格子颜色仍可见但很暗）
            slot.role = self._detect_role(cell_hsv)
            return

        slot.alive = True

        # 暗淡检测（不在附近）
        slot.nearby = avg_v >= DIM_BRIGHTNESS_THRESHOLD

        # 职业判定
        slot.role = self._detect_role(cell_hsv)

    def _detect_role(self, cell_hsv: np.ndarray) -> str:
        """
        根据格子 HSV 数据判断职业。

        优先使用高饱和度像素的色调均值进行判断，
        以减少背景光照对颜色判定的干扰。

        返回 "tank" / "healer" / "dps"，默认返回 "dps"。
        """
        s_channel = cell_hsv[:, :, 1]
        h_channel = cell_hsv[:, :, 0]

        # 使用饱和度高于阈值的像素做色调统计
        high_sat_mask = s_channel > ROLE_MIN_SATURATION
        if high_sat_mask.sum() > 5:
            avg_h = float(np.mean(h_channel[high_sat_mask]))
        else:
            avg_h = float(np.mean(h_channel))

        for role_name, (h_min, h_max) in ROLE_HUE_RANGES.items():
            if h_min <= avg_h <= h_max:
                return role_name

        # H 值落在所有范围之外（可能是极亮或极暗状态），默认 DPS
        return "dps"

    # ── 提醒检测 ───────────────────────────────────────────────────────────────

    def _check_alerts(self, status: TeamStatus) -> None:
        """根据状态检查是否需要发出提醒，避免重复提醒。"""
        dead = status.dead_count

        # ── 撤退提醒：死亡 >= 5 人 ──
        if dead >= 5:
            if not self._retreat_warned:
                self._retreat_warned = True
                self._signals.command_received.emit(
                    "cmd_defend",
                    f"撤退！已死亡 {dead} 人",
                )
                logger.info("TeamMonitor 触发撤退提醒: 死亡 %d 人", dead)
        else:
            # 死亡人数回落到 2 以下时重置撤退提醒（允许下次再触发）
            if dead < 2:
                self._retreat_warned = False

        # ── 治疗死亡提醒：逐小队检查 ──
        for squad_idx in range(GRID_COLS):
            if status.squad_healer_dead(squad_idx):
                if squad_idx not in self._healer_warned:
                    self._healer_warned.add(squad_idx)
                    self._signals.command_received.emit(
                        "cmd_defend",
                        f"{squad_idx + 1}队治疗阵亡！注意",
                    )
                    logger.info("TeamMonitor 触发治疗死亡提醒: 第 %d 队", squad_idx + 1)
            else:
                # 治疗复活（或本队无治疗阵亡），重置提醒允许下次再触发
                self._healer_warned.discard(squad_idx)
