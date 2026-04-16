# 协议常量定义
# 被服务端和客户端共同使用，修改此处会影响双端行为

SERVER_PORT = 9600
HEARTBEAT_INTERVAL = 5          # 心跳发送间隔，单位秒
HEARTBEAT_TIMEOUT = 15          # 超过此秒数无心跳回复视为断连
TIMER_WARN_ADVANCE = 30         # 野怪刷新前提前提醒秒数
OCR_REPORT_INTERVAL = 3         # 客户端OCR上报游戏时间的间隔，单位秒

# 野怪刷新时间表（游戏倒计时剩余秒数）
# 游戏从 30:00 (1800秒) 倒计到 00:00
# 开局前5分钟为准备/对线期，25:00 (1500秒) 开始刷首个Boss
SPAWN_SCHEDULE = [
    {"time": 1500, "boss": True,  "normal": True,  "label": "25分钟首Boss+野怪"},
    {"time": 1200, "boss": False, "normal": True,  "label": "20分钟野怪"},
    {"time": 900,  "boss": True,  "normal": True,  "label": "15分钟Boss+野怪"},
    {"time": 600,  "boss": False, "normal": True,  "label": "10分钟野怪"},
    {"time": 300,  "boss": False, "normal": True,  "label": "5分钟野怪"},
]

SQUAD_SIZE = 5              # 每小队人数
DEFAULT_ATTACK_SQUADS = 3   # 默认进攻小队数
DEFAULT_DEFENSE_SQUADS = 3  # 默认防守小队数

# 有效的队伍标识
TEAMS = ["attack", "defense"]

# 有效的角色标识
ROLES = ["commander", "member"]

# 职业列表
PLAYER_CLASSES = [
    "通用",
    "陌刀",       # 坦克/控场
    "奶伞",       # 治疗辅助
    "风墙",       # 双刀+绳镖 DPS
    "无名盾",     # 剑+枪 护盾
]

# 倒计时 OCR 区域的比例常量（相对于屏幕分辨率）
# 基于实际游戏截图分析得出，"30:00"倒计时位于屏幕顶部正中央
# 格式: (left_ratio, top_ratio, width_ratio, height_ratio)
DEFAULT_OCR_REGION_RATIO = (0.4608, 0.0194, 0.0783, 0.0434)
