"""
配置管理模块。

配置文件存储在 ~/.baiye-battle/config.yaml，
支持从文件加载和保存，文件不存在或损坏时自动使用默认值。
使用 pathlib 确保 Windows 路径兼容性。
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

import yaml

from shared.protocol.constants import DEFAULT_OCR_REGION_RATIO

logger = logging.getLogger(__name__)

# 配置文件路径
CONFIG_PATH = Path.home() / ".baiye-battle" / "config.yaml"

# 默认 OCR 区域（基于 1920x1080 分辨率）
DEFAULT_OCR_REGION_1080P: dict[str, int] = {
    "left": int(1920 * DEFAULT_OCR_REGION_RATIO[0]),   # 884
    "top": int(1080 * DEFAULT_OCR_REGION_RATIO[1]),     # 20
    "width": int(1920 * DEFAULT_OCR_REGION_RATIO[2]),   # 150
    "height": int(1080 * DEFAULT_OCR_REGION_RATIO[3]),  # 46
}

# 职业选项列表
PLAYER_CLASSES: list[str] = [
    "通用", "陌刀", "奶伞", "风墙", "无名盾",
]


class AppConfig:
    """
    应用配置管理器。

    配置文件存储在 ~/.baiye-battle/config.yaml。
    所有字段均有合理默认值，文件损坏时自动回退到默认值。
    """

    def __init__(self) -> None:
        # 服务器 WebSocket 地址
        self.server_url: str = "ws://86.145.221.237:9600"
        # 房间密码，空字符串表示不需要密码
        self.room_password: str = ""
        # 玩家昵称
        self.name: str = ""
        # 所属阵营："attack" | "defense"
        self.team: str = "attack"
        # 角色："commander" | "member"
        self.role: str = "member"
        # 游戏职业
        self.player_class: str = "通用"
        # 是否启用 OCR 自动识别计时
        self.ocr_enabled: bool = False
        # OCR 截取区域，格式 {"left": int, "top": int, "width": int, "height": int}
        self.ocr_region: Optional[dict] = None
        # 覆盖层字体大小（像素）
        self.overlay_font_size: int = 48
        # 覆盖层不透明度（0.0 ~ 1.0）
        self.overlay_opacity: float = 0.9
        # 技能计时按键，如 "z"，空字符串表示不启用
        self.skill_timer_key: str = ""
        # 技能显示名称，如 "真气护盾"
        self.skill_timer_name: str = "技能"
        # 技能持续时间秒数，0 表示不启用
        self.skill_timer_duration: int = 0
        # 小队编号，从1开始
        self.squad: int = 1
        # OCR 显示器索引（mss monitor index，从1开始，1=主显示器）
        self.ocr_monitor: int = 1

    # ── 加载 ───────────────────────────────────────────────────────────────────

    def load(self) -> None:
        """
        从 CONFIG_PATH 加载配置。

        文件不存在时静默使用默认值，
        文件存在但格式损坏时记录警告并使用默认值。
        仅更新文件中明确指定的字段，未指定字段保留默认值。
        """
        if not CONFIG_PATH.exists():
            logger.info("配置文件不存在，使用默认值: %s", CONFIG_PATH)
            return

        try:
            with CONFIG_PATH.open("r", encoding="utf-8") as f:
                data = yaml.safe_load(f)

            if not isinstance(data, dict):
                logger.warning("配置文件格式损坏（非字典），使用默认值")
                return

            self._apply(data)
            logger.info("配置加载成功: %s", CONFIG_PATH)

        except yaml.YAMLError as exc:
            logger.warning("配置文件解析失败，使用默认值: %s", exc)
        except OSError as exc:
            logger.warning("配置文件读取失败，使用默认值: %s", exc)

    def _apply(self, data: dict) -> None:
        """将字典数据应用到配置字段，类型不符时跳过该字段。"""
        str_fields = (
            "server_url", "room_password", "name", "team", "role", "player_class",
            "skill_timer_key", "skill_timer_name",
        )
        bool_fields = ("ocr_enabled",)
        int_fields = ("overlay_font_size", "skill_timer_duration", "squad", "ocr_monitor")
        float_fields = ("overlay_opacity",)

        for field in str_fields:
            if field in data and isinstance(data[field], str):
                setattr(self, field, data[field])

        for field in bool_fields:
            if field in data and isinstance(data[field], bool):
                setattr(self, field, data[field])

        for field in int_fields:
            if field in data and isinstance(data[field], int):
                setattr(self, field, data[field])

        for field in float_fields:
            if field in data and isinstance(data[field], (int, float)):
                setattr(self, field, float(data[field]))

        # OCR 区域单独处理：必须包含四个整数键
        if "ocr_region" in data:
            region = data["ocr_region"]
            if region is None:
                self.ocr_region = None
            elif (
                isinstance(region, dict)
                and all(k in region for k in ("left", "top", "width", "height"))
                and all(isinstance(region[k], int) for k in ("left", "top", "width", "height"))
            ):
                self.ocr_region = {
                    "left": region["left"],
                    "top": region["top"],
                    "width": region["width"],
                    "height": region["height"],
                }
            else:
                logger.warning("ocr_region 格式无效，保留默认值（None）")

    # ── 保存 ───────────────────────────────────────────────────────────────────

    def save(self) -> None:
        """
        将当前配置保存到 CONFIG_PATH。

        目录不存在时自动创建。
        保存失败时记录错误但不抛出异常。
        """
        try:
            CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)

            data: dict = {
                "server_url": self.server_url,
                "room_password": self.room_password,
                "name": self.name,
                "team": self.team,
                "role": self.role,
                "player_class": self.player_class,
                "squad": self.squad,
                "ocr_monitor": self.ocr_monitor,
                "ocr_enabled": self.ocr_enabled,
                "ocr_region": self.ocr_region,
                "overlay_font_size": self.overlay_font_size,
                "overlay_opacity": self.overlay_opacity,
                "skill_timer_key": self.skill_timer_key,
                "skill_timer_name": self.skill_timer_name,
                "skill_timer_duration": self.skill_timer_duration,
            }

            with CONFIG_PATH.open("w", encoding="utf-8") as f:
                yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False)

            logger.info("配置已保存: %s", CONFIG_PATH)

        except OSError as exc:
            logger.error("配置保存失败: %s", exc)

    # ── 默认 OCR 区域 ──────────────────────────────────────────────────────────

    @staticmethod
    def get_default_ocr_region(screen_width: int, screen_height: int) -> dict[str, int]:
        """
        根据屏幕分辨率自动计算默认的 OCR 截取区域。

        基于比例常量 DEFAULT_OCR_REGION_RATIO 进行缩放，
        该比例通过分析实际游戏截图中"30:00"倒计时文字的位置得出。
        倒计时位于屏幕最上方正中央，为白色大号文字。

        Args:
            screen_width: 屏幕宽度（像素）
            screen_height: 屏幕高度（像素）

        Returns:
            包含 left, top, width, height 四个整数键的字典
        """
        left_ratio, top_ratio, width_ratio, height_ratio = DEFAULT_OCR_REGION_RATIO
        return {
            "left": int(screen_width * left_ratio),
            "top": int(screen_height * top_ratio),
            "width": int(screen_width * width_ratio),
            "height": int(screen_height * height_ratio),
        }

    # ── 辅助 ───────────────────────────────────────────────────────────────────

    def to_dict(self) -> dict:
        """返回配置的字典副本，用于传递给网络层或设置界面。"""
        return {
            "server_url": self.server_url,
            "room_password": self.room_password,
            "name": self.name,
            "team": self.team,
            "role": self.role,
            "player_class": self.player_class,
            "squad": self.squad,
            "ocr_enabled": self.ocr_enabled,
            "ocr_region": self.ocr_region,
            "overlay_font_size": self.overlay_font_size,
            "overlay_opacity": self.overlay_opacity,
            "skill_timer_key": self.skill_timer_key,
            "skill_timer_name": self.skill_timer_name,
            "skill_timer_duration": self.skill_timer_duration,
        }

    def __repr__(self) -> str:
        return (
            f"AppConfig(server_url={self.server_url!r}, name={self.name!r}, "
            f"team={self.team!r}, role={self.role!r}, "
            f"player_class={self.player_class!r}, "
            f"room_password={'***' if self.room_password else ''})"
        )
