# 房间管理模块
# 维护攻防两队的连接状态、指挥信息和成员列表

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Optional

from shared.protocol import (
    TEAMS,
    MemberInfo,
    RoomStatePayload,
)

logger = logging.getLogger(__name__)


@dataclass
class Room:
    """单支队伍的房间数据"""

    team: str                                           # "attack" | "defense"
    commanders: dict = field(default_factory=dict)      # {ws: {"name": str, "class": str, "squad": int}}
    members: dict = field(default_factory=dict)         # {ws: {"name": str, "class": str, "squad": int}}
    game_time_seconds: Optional[float] = None           # 最近一次 OCR 上报的游戏倒计时秒数


class RoomManager:
    """攻防两队房间的统一管理器"""

    def __init__(self) -> None:
        # 初始化攻防两队的空房间
        self.rooms: dict[str, Room] = {
            team: Room(team=team) for team in TEAMS
        }
        # ws -> 所在队伍的反向索引，加速查找
        self._ws_to_team: dict[Any, str] = {}

    # ── 加入/离开 ──────────────────────────────────────────────────────────────

    def join(
        self,
        ws: Any,
        team: str,
        role: str,
        name: str,
        player_class: str,
        squad: int = 1,
    ) -> bool:
        """
        将连接加入指定队伍。

        Args:
            ws:           WebSocket 连接对象
            team:         目标队伍 "attack" | "defense"
            role:         角色 "commander" | "member"
            name:         玩家昵称
            player_class: 游戏职业
            squad:        小队编号，从1开始，默认1

        Returns:
            True 表示加入成功，False 表示队伍无效或已有指挥冲突
        """
        if team not in self.rooms:
            logger.warning("加入失败：无效队伍 '%s'", team)
            return False

        room = self.rooms[team]
        info = {"name": name, "class": player_class, "squad": squad}

        if role == "commander":
            # 检查该小队是否已有指挥
            for cmd_info in room.commanders.values():
                if cmd_info.get("squad") == squad:
                    logger.warning(
                        "加入失败：%s 队 %d小队 已有指挥 '%s'，拒绝 '%s' 的指挥申请",
                        team, squad,
                        cmd_info.get("name", "未知"),
                        name,
                    )
                    return False
            room.commanders[ws] = info
            logger.info("[%s队] 指挥 '%s'(%s) 小队%d 已加入", team, name, player_class, squad)
        else:
            room.members[ws] = info
            logger.info("[%s队] 成员 '%s'(%s) 小队%d 已加入", team, name, player_class, squad)

        self._ws_to_team[ws] = team
        return True

    def leave(self, ws: Any) -> None:
        """
        将连接从所在队伍移除。

        如果该连接不在任何队伍中，静默返回。
        """
        team = self._ws_to_team.pop(ws, None)
        if team is None:
            return

        room = self.rooms[team]
        if ws in room.commanders:
            info = room.commanders.pop(ws)
            logger.info("[%s队] 指挥 '%s' 已离开", team, info.get("name", "未知"))
        elif ws in room.members:
            info = room.members.pop(ws)
            logger.info("[%s队] 成员 '%s' 已离开", team, info.get("name", "未知"))
        else:
            logger.warning("[%s队] leave() 时未找到对应连接，忽略", team)

    # ── 查询 ──────────────────────────────────────────────────────────────────

    def get_room(self, ws: Any) -> Optional[Room]:
        """根据连接对象返回其所在的 Room，不在任何队伍时返回 None"""
        team = self._ws_to_team.get(ws)
        if team is None:
            return None
        return self.rooms.get(team)

    def get_team(self, ws: Any) -> Optional[str]:
        """返回连接所在队伍名，不在任何队伍时返回 None"""
        return self._ws_to_team.get(ws)

    def is_commander(self, ws: Any) -> bool:
        """判断连接是否是其所在队伍的指挥"""
        room = self.get_room(ws)
        if room is None:
            return False
        return ws in room.commanders

    def get_team_connections(self, team: str) -> list:
        """
        返回指定队伍的所有在线连接（含指挥）。

        Returns:
            连接对象列表，如果队伍不存在则返回空列表
        """
        room = self.rooms.get(team)
        if room is None:
            return []
        conns: list = list(room.members.keys())
        conns.extend(room.commanders.keys())
        return conns

    def get_all_connections(self) -> list:
        """返回全部两队所有在线连接"""
        conns: list = []
        for team in TEAMS:
            conns.extend(self.get_team_connections(team))
        return conns

    def get_online_list(self, team: str) -> dict:
        """
        构造用于 RoomStateMessage 的房间状态字典。

        Returns:
            包含 attack_count、defense_count、attack_commander、
            defense_commander、members 的字典
        """
        members: list[MemberInfo] = []

        for t in TEAMS:
            room = self.rooms[t]
            # 指挥信息（每小队可有一个指挥）
            for cmd_info in room.commanders.values():
                members.append(
                    MemberInfo(
                        name=cmd_info["name"],
                        team=t,
                        role="commander",
                        player_class=cmd_info["class"],
                        squad=cmd_info.get("squad", 1),
                    )
                )
            # 普通成员
            for info in room.members.values():
                members.append(
                    MemberInfo(
                        name=info["name"],
                        team=t,
                        role="member",
                        player_class=info["class"],
                        squad=info.get("squad", 1),
                    )
                )

        attack_room = self.rooms["attack"]
        defense_room = self.rooms["defense"]

        # 多指挥时用逗号连接名字
        atk_cmds = [info["name"] for info in attack_room.commanders.values()]
        def_cmds = [info["name"] for info in defense_room.commanders.values()]

        payload = RoomStatePayload(
            attack_count=len(self.get_team_connections("attack")),
            defense_count=len(self.get_team_connections("defense")),
            attack_commander=", ".join(atk_cmds) if atk_cmds else None,
            defense_commander=", ".join(def_cmds) if def_cmds else None,
            members=members,
        )
        return payload.model_dump()

    def get_squad_members(self, team: str, squad: int) -> list[dict]:
        """
        返回指定队伍、指定小队的成员信息列表。

        Args:
            team:  "attack" | "defense"
            squad: 小队编号（从1开始）

        Returns:
            成员信息 dict 列表，每个元素含 name、class、squad、role 字段
        """
        room = self.rooms.get(team)
        if room is None:
            return []

        result: list[dict] = []
        for cmd_info in room.commanders.values():
            if cmd_info.get("squad", 1) == squad:
                result.append({**cmd_info, "role": "commander"})
        for info in room.members.values():
            if info.get("squad", 1) == squad:
                result.append({**info, "role": "member"})
        return result
