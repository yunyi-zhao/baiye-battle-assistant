# 百业战协同助手 (Baiye Battle Assistant)

## 项目概述

燕云十六声·百业战多人协同辅助工具。30v30战场，攻守双方各15人独立指挥。
核心功能：野怪计时提醒、指挥指令广播、开团预警通知。

## 架构
- **服务端**: 运行在有公网IPv4的Windows PC上，管理房间和消息路由
- **客户端**: PyInstaller打包为单exe，用户下载即用
- **通信**: WebSocket (ws://公网IP:9600)，JSON消息格式

---

## 游戏机制

### 战场设定
- 攻击队 15人（1指挥 + 14队员）
- 防守队 15人（1指挥 + 14队员）
- 游戏时长：30分钟倒计时（从 30:00 → 00:00）
- 开局前5分钟为准备/对线期，25:00开始刷Boss

### 野怪刷新规则
| 时间点 | 类型 | 优先级 |
|--------|------|--------|
| 25:00 | Boss + 普通野怪 | 🔴 关键（首个Boss） |
| 20:00 | 普通野怪 | 🟡 普通 |
| 15:00 | Boss + 普通野怪 | 🔴 关键（双刷） |
| 10:00 | 普通野怪 | 🟡 普通 |
| 05:00 | 普通野怪 | 🟡 普通 |

- Boss刷新时，普通野怪也需要清理
- 所有刷新需提前30秒提醒

### 时间获取
- 游戏UI最上方有倒计时显示
- 通过OCR截取该区域识别当前游戏时间

---

## 系统架构

### 网络拓扑
```
                    ┌──────────────────────┐
                    │   Server (你的PC)     │
                    │   公网IPv4:PORT       │
                    │                      │
                    │  ┌────────┐ ┌────────┐│
                    │  │攻击队房间│ │防守队房间││
                    │  └────────┘ └────────┘│
                    └──────────┬───────────┘
                               │ WebSocket
          ┌────────────────────┼────────────────────┐
          │                    │                    │
    ┌─────┴─────┐        ┌────┴────┐         ┌────┴────┐
    │ 攻击队指挥 │        │ 攻击队员 │  ...    │ 防守队员 │
    │ (发指令)   │        │ (看+执行)│         │ (看+执行)│
    └───────────┘        └─────────┘         └─────────┘
```

### 通信协议
- **传输层**: WebSocket (ws://公网IP:9600)
- **消息格式**: JSON
- **方向**: 指挥→服务端→本队全员广播（单向）
- **安全性**: 暂不实现（Phase 1）

### 客户端使用流程
1. 下载 exe，双击运行
2. 输入服务器地址（预填默认值）
3. 选择阵营（攻击/防守）+ 角色（指挥/队员）
4. 就绪，开始接收

---

## 开发规范

### 通用规则
- Python 3.11+
- 类型注解必须完整（使用 Pydantic 做数据校验）
- 异步优先（asyncio），UI线程与网络线程分离
- 日志使用 logging 模块，统一格式：`[时间] [级别] [模块] 消息`
- 中文注释，英文代码
- 每个模块有 `__init__.py` 导出公共接口

### 关键设计约束
1. 指令单向: 指挥 → 服务端 → 队员，队员无发送能力（除特定职业预警）
2. 两队隔离: 攻击队和防守队消息不互通
3. Overlay 不能拦截游戏输入: 鼠标穿透 + 不抢焦点
4. 网络断线自动重连: 指数退避，最大30秒
5. OCR 仅指挥端运行: 计时逻辑在服务端统一处理

### 错误处理
- 网络断开：自动重连，Overlay显示连接状态
- OCR识别失败：跳过本次，不影响后续
- 服务端崩溃：客户端自动重连，恢复后继续工作

### 依赖列表
```
# 服务端
websockets>=12.0
pydantic>=2.0

# 客户端
websockets>=12.0
pydantic>=2.0
PyQt6>=6.6
pynput>=1.7
mss>=9.0
paddleocr>=2.7   # 或 pytesseract
Pillow>=10.0
pyyaml>=6.0

# 打包
pyinstaller>=6.0
```

---

## 开发阶段

### Phase 1: MVP（核心链路）
Agent 1 (Protocol) → Agent 2 (Server) → Agent 3 (Client Network) → Agent 5 (Overlay + Hotkeys)

**验收标准**: 指挥按 Ctrl+1 → 所有同队队员屏幕显示"全员进攻"

### Phase 2: 计时系统
Agent 4 (OCR) + Server timer_engine 扩展

**验收标准**: OCR识别游戏时间 → Boss刷新前30秒全员收到提醒

### Phase 3: 打包发布
Agent 6 (App Shell) + PyInstaller打包

**验收标准**: 队员下载exe → 输入IP → 加入房间 → 正常工作

### Phase 4: 跨平台（未来）
- iPad/Android 客户端（Flutter 或 React Native）
- 移动端用触屏按钮替代快捷键
- Overlay 改为原生 UI 组件

---

## 项目目录结构

```
baiye-battle-assistant/
├── CLAUDE.md                # 本文件
├── requirements.txt
├── config.yaml
├── build.bat
│
├── shared/                  # Agent 1: 共享协议
│   └── protocol/
│       ├── __init__.py
│       ├── messages.py
│       ├── constants.py
│       └── serializer.py
│
├── server/                  # Agent 2: 服务端
│   ├── __init__.py
│   ├── main.py
│   ├── room.py
│   ├── router.py
│   ├── timer_engine.py
│   └── connection.py
│
├── client/                  # Agent 3-5
│   ├── network/             # Agent 3: 网络层
│   │   ├── __init__.py
│   │   ├── ws_client.py
│   │   ├── reconnect.py
│   │   └── thread.py
│   │
│   ├── ocr/                 # Agent 4: 屏幕识别
│   │   ├── __init__.py
│   │   ├── screen_capture.py
│   │   ├── time_recognizer.py
│   │   └── calibrator.py
│   │
│   └── ui/                  # Agent 5: 显示与交互
│       ├── __init__.py
│       ├── overlay.py
│       ├── alerts.py
│       ├── hotkeys.py
│       ├── signals.py
│       └── styles.py
│
└── app/                     # Agent 6: 主程序
    ├── client_main.py
    ├── server_main.py
    ├── setup_ui.py
    └── config.py
```

---
---

## Agent 1: Protocol（共享协议层）

### 角色
定义所有通信协议。代码被服务端和客户端共同依赖，是整个系统的"契约"。

### 核心原则
- 所有消息结构使用 Pydantic v2 BaseModel 定义，确保序列化/反序列化的类型安全
- 消息类型使用 str Enum，便于 JSON 序列化和调试时可读
- 每个消息必须包含 type, team, sender, timestamp 四个基础字段
- payload 字段根据消息类型携带不同数据，用 Union + discriminator 实现

### 产出文件

#### shared/protocol/constants.py
```python
SERVER_PORT = 9600
HEARTBEAT_INTERVAL = 5          # 秒
HEARTBEAT_TIMEOUT = 15          # 秒，超过视为断连
TIMER_WARN_ADVANCE = 30         # 提前30秒提醒
OCR_REPORT_INTERVAL = 3         # OCR上报间隔

# 野怪刷新时间表（游戏倒计时秒数）
# 游戏从 30:00 (1800秒) 倒计到 00:00
# 开局5分钟准备期，25:00开始刷Boss
SPAWN_SCHEDULE = [
    {"time": 1500, "boss": True,  "normal": True,  "label": "25分钟首Boss+野怪"},
    {"time": 1200, "boss": False, "normal": True,  "label": "20分钟野怪"},
    {"time": 900,  "boss": True,  "normal": True,  "label": "15分钟Boss+野怪"},
    {"time": 600,  "boss": False, "normal": True,  "label": "10分钟野怪"},
    {"time": 300,  "boss": False, "normal": True,  "label": "5分钟野怪"},
]

TEAMS = ["attack", "defense"]
ROLES = ["commander", "member"]
```

#### shared/protocol/messages.py

消息类型枚举：
```python
class MessageType(str, Enum):
    # 连接管理
    JOIN = "join"
    LEAVE = "leave"
    HEARTBEAT = "heartbeat"
    HEARTBEAT_ACK = "hb_ack"

    # 指挥指令（仅指挥端可发）
    CMD_CHARGE = "cmd_charge"
    CMD_RETREAT = "cmd_retreat"
    CMD_RALLY = "cmd_rally"
    CMD_HOLD = "cmd_hold"
    CMD_FOCUS = "cmd_focus"
    CMD_CUSTOM = "cmd_custom"

    # 预警（特定职业可发）
    ALERT_ENGAGE = "alert_engage"

    # 计时系统
    TIMER_SYNC = "timer_sync"
    TIMER_WARN = "timer_warn"

    # 房间状态
    ROOM_STATE = "room_state"
```

消息结构示例：
```json
{"type": "cmd_charge", "team": "attack", "sender": "指挥昵称", "timestamp": 1711234567.123, "payload": {}}
{"type": "timer_warn", "team": "all", "sender": "server", "timestamp": 1711234567.123, "payload": {"boss": true, "normal": true, "spawn_time": "15:00", "seconds_left": 30}}
{"type": "alert_engage", "team": "attack", "sender": "陌刀玩家", "timestamp": 1711234567.123, "payload": {"class": "陌刀", "countdown": 5}}
```

Pydantic 模型：BaseMessage（基础字段）、JoinMessage、LeaveMessage、HeartbeatMessage、CommandMessage（指挥指令，含 action 字段）、AlertMessage（职业预警，含 player_class 和 countdown）、TimerSyncMessage（OCR时间上报，含 game_seconds）、TimerWarnMessage（刷新提醒，含 boss/normal/spawn_time/seconds_left）、RoomStateMessage（在线列表）。

#### shared/protocol/serializer.py
- `serialize(msg: BaseMessage) -> str` — 转JSON字符串
- `deserialize(data: str) -> BaseMessage` — 从JSON字符串解析，自动识别类型
- 处理解析错误，返回 None 或抛出自定义异常

### 约束
- 不依赖任何非标准库（除 pydantic）
- 不涉及网络、UI、OCR 等其他模块的逻辑
- 所有字段名使用 snake_case
- timestamp 使用 float（time.time()）
- 消息体总大小不应超过 4KB

### 测试要点
- 每种消息类型的序列化/反序列化往返测试
- 非法 JSON 的错误处理
- 未知消息类型的容错（不崩溃，记日志）

---
---

## Agent 2: Server（服务端）

### 角色
服务端运行在一台有公网IPv4的Windows PC上，是整个系统的中枢——管理房间、路由消息、驱动计时。

### 依赖
- **必须**使用 `shared/protocol/` 中定义的消息类型和序列化工具，不要重复定义消息结构

### 核心职责

#### 1. WebSocket 服务 (`main.py`)
- 使用 `websockets` 库，监听 0.0.0.0:9600
- 每个连接在握手后必须发送 JoinMessage，否则 10 秒后断开
- 主循环：接收消息 → 反序列化 → 路由

#### 2. 房间管理 (`room.py`)
```python
class Room:
    team: str                          # "attack" | "defense"
    commander: WebSocket | None        # 指挥的连接
    commander_info: dict | None        # 指挥的名字、职业等
    members: dict[WebSocket, dict]     # {ws: {"name": str, "class": str}}
    game_time_seconds: float | None    # 最近一次OCR上报的游戏倒计时秒数

class RoomManager:
    rooms: dict[str, Room]             # {"attack": Room, "defense": Room}

    def join(self, ws, team, role, name, player_class) -> bool
    def leave(self, ws) -> None
    def get_room(self, ws) -> Room | None
    def get_team_connections(self, team) -> list[WebSocket]  # 包括指挥
    def get_all_connections(self) -> list[WebSocket]
    def get_online_list(self, team) -> dict  # 用于RoomStateMessage
```

#### 3. 消息路由 (`router.py`)
| 消息类型 | 发送者要求 | 转发目标 |
|---------|-----------|---------|
| CMD_* | 必须是 commander | 同队全员（含自己） |
| ALERT_* | 允许的职业 | 同队全员（含自己） |
| TIMER_SYNC | commander | 不转发，服务端处理 |
| TIMER_WARN | 服务端生成 | 全部两队所有人 |
| HEARTBEAT | 任何人 | 回复 HEARTBEAT_ACK 给发送者 |

权限校验：如果非 commander 发送 CMD_* 消息，忽略并记日志，不断开连接。

#### 4. 计时引擎 (`timer_engine.py`)
```python
class TimerEngine:
    """
    接收OCR上报的游戏时间，驱动野怪刷新提醒。

    设计要点：
    - 维护当前游戏倒计时秒数（由OCR上报更新）
    - 每秒 tick 一次，自行递减倒计时
    - OCR上报时校正本地时间（避免累计误差）
    - 检查 SPAWN_SCHEDULE，距刷新30秒时广播 TIMER_WARN
    - 已经发过提醒的刷新点不重复发送
    """

    async def update_time(self, team: str, game_seconds: float)
    async def tick(self)  # 每秒调用
    def reset(self)       # 新一局重置
```

容错：
- 如果长时间没收到OCR上报（>10秒），继续用本地倒计时
- 如果OCR上报的时间和本地偏差>3秒，直接用OCR时间校正
- 如果偏差<=3秒，平滑校正（渐进调整）

#### 5. 连接管理 (`connection.py`)
- 心跳检测：每 5 秒发 HEARTBEAT，15 秒无回复视为掉线
- 掉线处理：从房间移除，广播更新后的 ROOM_STATE
- 控制台输出当前状态（每 10 秒或有变更时）

### 启动方式
```python
async def main():
    room_manager = RoomManager()
    timer_engine = TimerEngine(broadcast_callback=broadcast_to_all)

    async with websockets.serve(handler, "0.0.0.0", SERVER_PORT):
        asyncio.create_task(timer_engine.run())
        await asyncio.Future()  # 永久运行
```

### 约束
- 纯 asyncio，不使用线程
- 不涉及任何 UI（服务端是纯命令行）
- 所有广播使用 `asyncio.gather(*[ws.send(...) for ws in targets])` 并发发送
- 单个连接 send 失败不应影响其他连接

### 测试要点
- 30个客户端同时连接的稳定性
- 指挥掉线重连后能否重新获取 commander 角色
- 计时引擎在无OCR上报时的自主运行能力
- 非法消息的容错（不崩溃）

---
---

## Agent 3: Client Network（客户端网络层）

### 角色
客户端的WebSocket通信模块。是客户端侧的"管道"——上层模块（Overlay、Hotkeys）通过它发送和接收消息。

### 依赖
- 使用 `shared/protocol/` 中的消息类型和序列化工具
- 消费者是 Agent 5 (Overlay/Hotkeys)，通过回调接收消息

### 核心接口

```python
class ClientNetwork:
    """
    WebSocket 客户端，提供连接管理和消息收发。
    运行在独立的 asyncio 事件循环中（与 PyQt6 UI 线程分离）。
    """

    def __init__(self):
        self._ws: WebSocket | None = None
        self._message_callbacks: list[Callable] = []
        self._status_callbacks: list[Callable] = []
        self._connected: bool = False

    async def connect(self, server_url: str, team: str, name: str,
                      role: str, player_class: str) -> bool:
        """连接服务端并发送 JoinMessage。成功返回 True。"""

    async def send(self, message: BaseMessage) -> bool:
        """发送消息。连接断开时返回 False，消息丢弃。"""

    def on_message(self, callback: Callable[[BaseMessage], None]):
        """注册消息回调。收到服务端消息时触发。"""

    def on_status_change(self, callback: Callable[[str], None]):
        """注册状态变更回调。状态: connected / reconnecting / disconnected"""

    async def disconnect(self):
        """主动断开连接"""

    @property
    def is_connected(self) -> bool:
        return self._connected
```

### 重连策略

```python
class ReconnectPolicy:
    """指数退避重连"""
    INITIAL_DELAY = 1.0     # 首次重连等待 1 秒
    MAX_DELAY = 30.0        # 最大等待 30 秒
    BACKOFF_FACTOR = 2.0    # 每次翻倍
    # 重连时自动重新发送 JoinMessage
    # 重连成功后重置退避计数器
```

### 线程模型

PyQt6 的事件循环和 asyncio 的事件循环需要共存：

```python
class NetworkThread(threading.Thread):
    """
    在独立线程中运行 asyncio 事件循环。
    与 PyQt6 主线程通过 Qt Signal 通信。
    """
    def __init__(self):
        super().__init__(daemon=True)
        self.loop: asyncio.AbstractEventLoop = None
        self.client: ClientNetwork = None

    def run(self):
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        self.client = ClientNetwork()
        self.loop.run_forever()

    def schedule(self, coro):
        """从 PyQt6 线程安全地调度协程"""
        asyncio.run_coroutine_threadsafe(coro, self.loop)
```

**关键约束**：
- 消息回调在 asyncio 线程中触发
- 如果回调需要更新 PyQt6 UI，必须通过 `QMetaObject.invokeMethod` 或 Qt Signal 切换到主线程
- 不要在 asyncio 回调中直接操作 Qt Widget

### 心跳
- 每 5 秒发送 HEARTBEAT
- 收到 HEARTBEAT_ACK 更新最后活跃时间
- 15 秒无 ACK 视为连接丢失，触发重连

### 约束
- 不涉及 UI 渲染、OCR、快捷键
- 只负责"管道"，不做消息内容的业务逻辑处理
- 所有网络异常必须 catch，不能让异常泄漏到上层

### 产出文件
- `client/network/__init__.py`
- `client/network/ws_client.py` — ClientNetwork 类
- `client/network/reconnect.py` — ReconnectPolicy
- `client/network/thread.py` — NetworkThread（asyncio-Qt桥接）

### 测试要点
- 服务端未启动时的连接失败处理
- 连接中服务端重启后的自动重连
- 高频消息发送（快速连续按快捷键）的稳定性
- 回调在正确线程中执行

---
---

## Agent 4: Client OCR（屏幕时间识别）

### 角色
从游戏画面中识别当前倒计时时间，并通过网络层上报给服务端。是计时系统的"眼睛"。

### 依赖
- `shared/protocol/` — TimerSyncMessage
- `client/network/` — 通过 ClientNetwork.send() 上报
- 第三方库：mss, Pillow, (PaddleOCR 或 pytesseract)

### 运行条件
- 只在指挥端运行（或指定的一个队员端）
- 游戏必须在前台且可见
- 时间显示区域必须已校准

### 核心模块

#### screen_capture.py
```python
class ScreenCapture:
    """截取屏幕指定区域。使用 mss 库。"""
    def __init__(self, region: dict):
        """region: {"left": int, "top": int, "width": int, "height": int}"""

    def capture(self) -> PIL.Image.Image:
        """截取指定区域，返回 PIL Image"""

    def capture_full_screen(self) -> PIL.Image.Image:
        """截取全屏，用于校准时展示"""
```

#### time_recognizer.py
```python
class TimeRecognizer:
    """从截图中识别时间文本 (MM:SS 格式)，解析为秒数。"""

    def __init__(self, engine: str = "paddleocr"):
        """engine: "paddleocr" | "tesseract" """

    def preprocess(self, image: PIL.Image.Image) -> PIL.Image.Image:
        """
        图像预处理：
        1. 放大 2-3 倍（小区域OCR需要放大）
        2. 转灰度
        3. 二值化（自适应阈值）
        4. 可选：反色（如果时间是白色文字黑色背景）
        """

    def recognize(self, image: PIL.Image.Image) -> str | None:
        """OCR 识别，返回时间文本如 "15:30"。识别失败返回 None。"""

    def parse_time(self, text: str) -> int | None:
        """
        解析时间文本为秒数。
        "30:00" → 1800
        "25:00" → 1500
        "15:30" → 930
        "05:00" → 300
        处理 OCR 可能的误识别（如 O→0, l→1）
        """

    def get_game_seconds(self, image: PIL.Image.Image) -> int | None:
        """完整流程：预处理 → OCR → 解析"""
```

#### calibrator.py
```python
class Calibrator:
    """
    让用户框选时间显示区域的校准工具。
    流程：
    1. 截取全屏，显示截图
    2. 用户鼠标拖拽选择矩形区域
    3. 对框选区域做 OCR 验证
    4. 确认后保存坐标到配置文件
    用 PyQt6 实现。
    """
    def start_calibration(self) -> dict | None:
        """返回 {"left", "top", "width", "height"} 或 None"""
```

#### OCR 引擎选择

**PaddleOCR (推荐)**：中文数字混合识别好，CPU 模式足够（截取区域很小），首次运行会下载模型文件约100MB。

**Tesseract (备选)**：需要额外安装 Tesseract-OCR 程序。

**极简方案 (可选优化)**：因为只识别 "MM:SS" 格式（数字+冒号），可以用模板匹配，不需要大型OCR引擎，打包体积小。

#### OCR 运行循环
```python
class OCRRunner:
    """定时截屏→识别→上报的运行循环。"""
    def __init__(self, capture, recognizer, network, interval=3.0): ...

    async def run(self):
        """
        每 interval 秒：截屏 → OCR → 成功则发 TimerSyncMessage
        连续 3 次失败记日志警告。
        """

    def start(self): ...
    def stop(self): ...
```

### 约束
- OCR 处理不能阻塞 UI 线程（在独立线程或 asyncio executor 中运行）
- 截屏间隔不低于 2 秒
- OCR 失败时静默跳过，不弹窗不中断
- 校准坐标持久化到 config.yaml

### 测试要点
- 不同分辨率（1080p, 1440p, 4K）下的截取准确性
- 时间格式识别准确率
- OCR 引擎初始化时间
- 连续运行的内存占用

---
---

## Agent 5: Client Overlay & Hotkeys（客户端显示与交互）

### 角色
用户直接看到和操作的部分：游戏画面上的覆盖层提醒 + 全局快捷键。是用户体验的核心。

### 依赖
- `shared/protocol/` — 消息类型判断
- `client/network/` — 通过回调接收消息，通过 send() 发送指令
- 第三方库：PyQt6, pynput

### Overlay 窗口 (`overlay.py`)

#### 窗口属性
```python
self.setWindowFlags(
    Qt.WindowType.FramelessWindowHint |      # 无边框
    Qt.WindowType.WindowStaysOnTopHint |     # 置顶
    Qt.WindowType.Tool |                      # 不在任务栏显示
    Qt.WindowType.WindowTransparentForInput   # 鼠标穿透
)
self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)  # 不抢焦点

# 覆盖全屏
screen = QApplication.primaryScreen().geometry()
self.setGeometry(screen)
```

#### 显示区域布局
```
┌─────────────────────────────────┐
│          [计时提醒区]            │  ← 屏幕上方 1/4 处
│       ███████████████████       │
│       █  指挥指令显示区  █       │  ← 屏幕正中央
│       ███████████████████       │
│         [开团预警区]             │  ← 屏幕中央偏下
│  [连接状态]          [队伍信息]  │  ← 底部两角
└─────────────────────────────────┘
```

### 提醒渲染 (`alerts.py`)

#### 提醒类型与样式

| 触发 | 颜色 | 位置 | 动画 | 持续 |
|------|------|------|------|------|
| Boss刷新提醒 | #FF3333 红色, 56px | 屏幕上方1/4 | 闪烁 | 到倒计时结束 |
| 普通野怪提醒 | #FFCC00 黄色, 40px | 屏幕上方1/4 | 无 | 到倒计时结束 |
| CMD_CHARGE 全员进攻 | #FF4444 红色 | 屏幕中央 | 闪烁 | 3秒 |
| CMD_RETREAT 撤退 | #4488FF 蓝色 | 屏幕中央 | 闪烁 | 3秒 |
| CMD_RALLY 集合 | #44FF44 绿色 | 屏幕中央 | 无 | 3秒 |
| CMD_HOLD 原地待命 | #FFFFFF 白色 | 屏幕中央 | 无 | 3秒 |
| CMD_FOCUS 集火目标 | #FF8800 橙色 | 屏幕中央 | 闪烁 | 3秒 |
| ALERT_ENGAGE 开团预警 | #FF8800 橙色, 48px | 屏幕中央偏下 | 闪烁 | 带倒计时 |

#### 动画实现
```python
class AlertWidget(QLabel):
    def show_alert(self, text: str, style: dict):
        """显示提醒：设置文本样式 → 定位 → 淡入 → 闪烁(可选) → 淡出"""

    def show_countdown(self, template: str, seconds: int, style: dict):
        """显示带倒计时的提醒，每秒更新 {seconds} 占位符"""
```

**文字可见性**：文字添加黑色描边（QGraphicsDropShadowEffect，offset=0, blur=4, color=black），或文字背景加半透明黑色底框。

### 快捷键 (`hotkeys.py`)

```python
class HotkeyManager:
    """
    全局快捷键监听。使用 pynput.keyboard.GlobalHotKeys。
    在游戏全屏时也能响应（Windows低级键盘钩子）。
    """

    def __init__(self, role: str, send_callback: Callable):
        """role: "commander" | "member" """

    def setup_commander_hotkeys(self):
        """
        Ctrl+1 → CMD_CHARGE  (全员进攻)
        Ctrl+2 → CMD_RETREAT (撤退)
        Ctrl+3 → CMD_RALLY   (集合)
        Ctrl+4 → CMD_HOLD    (原地待命)
        Ctrl+5 → CMD_FOCUS   (集火目标)
        """

    def setup_member_hotkeys(self):
        """
        Ctrl+Q → ALERT_ENGAGE (开团预警，仅陌刀等职业)
        普通队员：无快捷键
        """

    def start(self): ...
    def stop(self): ...
```

#### 快捷键反馈
按下快捷键后，本地也显示"已发送：全员进攻"（灰色小字，1秒消失），防止指挥不确定是否按到。

### 连接状态显示
屏幕左下角常驻：🟢 已连接 (攻击队/指挥) | 🟡 重连中... | 🔴 断开连接

### 样式配置 (`styles.py`)
```python
FONT_FAMILY = "Microsoft YaHei"  # 微软雅黑
SHADOW_COLOR = QColor(0, 0, 0, 200)
SHADOW_BLUR = 4

def center_top(screen_rect) -> QPoint:    # 屏幕上方 1/4 处居中
def center(screen_rect) -> QPoint:        # 屏幕正中央
def center_low(screen_rect) -> QPoint:    # 屏幕中央偏下 (65%)
```

### 信号定义 (`signals.py`)
Qt Signal 定义，用于网络线程→UI线程通信。收到网络消息后必须通过 Signal/Slot 切到主线程再更新 UI。

### 约束
- Overlay 窗口绝对不能接收鼠标/键盘事件（全部穿透给游戏）
- 所有 UI 更新必须在 Qt 主线程中执行
- 提醒之间不应互相遮挡（多个同时存在时垂直排列）
- 提醒消失后及时销毁 Widget，避免内存泄漏

### 产出文件
- `client/ui/__init__.py`
- `client/ui/overlay.py` — OverlayWindow 主窗口
- `client/ui/alerts.py` — AlertWidget, AlertManager
- `client/ui/hotkeys.py` — HotkeyManager
- `client/ui/styles.py` — 样式常量和位置计算
- `client/ui/signals.py` — Qt Signal 定义

### 测试要点
- Overlay 是否正确穿透鼠标点击
- 大字号文字在不同分辨率下的清晰度
- 快捷键在游戏全屏时是否能正常捕获
- 多个提醒同时显示时的排版
- 持续运行30分钟无内存泄漏

---
---

## Agent 6: App Shell（主程序集成与打包）

### 角色
将所有模块集成为可运行的应用程序，包括客户端和服务端入口、设置界面、配置管理、打包发布。

### 客户端启动流程
```
启动 → 设置界面（输入IP、选阵营、选角色）
     → 连接服务端
     → 启动Overlay
     → 如果是指挥：启动热键监听 + OCR
     → 如果是队员：仅Overlay接收模式
     → 工作中...
     → 退出
```

### 设置界面 (`setup_ui.py`)

```
┌──────────────────────────┐
│     百业战协同助手         │
│                          │
│  服务器: [____________]   │
│  昵称:   [____________]   │
│                          │
│  阵营:  (●)攻击队 (○)防守队│
│  角色:  (●)指挥   (○)队员  │
│  职业:  [陌刀 ▼]          │
│                          │
│  [OCR校准]  (仅指挥可见)   │
│                          │
│      [ 加入战场 ]         │
└──────────────────────────┘
```

窗口 400x500，居中显示，深色主题（与游戏氛围匹配）。

### 服务端入口 (`server_main.py`)

纯命令行，启动后打印状态：
```
====================================
  百业战协同助手 - 服务端 v0.1
====================================
  监听端口: 9600
  启动时间: 2025-03-19 20:00:00
====================================

[20:00:05] 攻击队指挥 "张三" 已连接
[20:00:08] 攻击队队员 "李四"(陌刀) 已连接

--- 当前状态 ---
攻击队: 2/15 (指挥: 张三)
防守队: 0/15 (指挥: 无)
计时引擎: 待OCR同步
```

### 配置管理 (`config.py`)

```python
CONFIG_PATH = Path.home() / ".baiye-battle" / "config.yaml"

class AppConfig:
    """配置文件存储在 ~/.baiye-battle/config.yaml，首次运行自动创建默认配置。"""
    server_url: str = "ws://127.0.0.1:9600"
    name: str = ""
    team: str = "attack"
    role: str = "member"
    player_class: str = "通用"
    ocr_enabled: bool = False
    ocr_region: dict | None = None
    overlay_font_size: int = 48
    overlay_opacity: float = 0.9

    def load(self): ...
    def save(self): ...
```

### 打包 (`build.bat`)
```batch
pyinstaller --onefile --windowed --name "百业战助手" --icon assets/icon.ico app/client_main.py
pyinstaller --onefile --console --name "百业战服务端" --icon assets/icon_server.ico app/server_main.py
```

注意：PaddleOCR 模型文件需要 `--add-data` 打包进去，PyQt6 插件目录需正确包含。

### 错误处理
| 场景 | 处理方式 |
|------|---------|
| 服务器连不上 | 弹窗提示 + 返回设置界面 |
| 游戏中途掉线 | Overlay 显示"重连中..."，自动重连 |
| OCR 无法识别 | 静默跳过，控制台日志警告 |
| 指挥已存在 | 弹窗"该队已有指挥，是否以队员身份加入？" |
| 端口被占用 | 服务端启动失败提示换端口 |

### 退出清理
```python
# 客户端退出时必须：
# 1. 发送 LeaveMessage
# 2. 关闭 WebSocket 连接
# 3. 停止热键监听
# 4. 停止 OCR
# 5. 关闭 Overlay 窗口
# 6. 保存配置
# 用 atexit 或 QApplication.aboutToQuit 信号确保清理
```

### 约束
- 设置界面足够简单，用户不需要看说明就能用
- 默认值合理（预填服务器地址、默认选"队员"角色）
- 配置文件损坏时回退到默认值
- Windows 路径兼容（使用 pathlib）

### 产出文件
- `app/__init__.py`
- `app/client_main.py` — 客户端入口
- `app/server_main.py` — 服务端入口
- `app/setup_ui.py` — 设置界面
- `app/config.py` — 配置管理
- `build.bat` — 打包脚本
- `requirements.txt` — 完整依赖列表

### 测试要点
- 全新安装（无配置文件）的首次启动
- 配置文件损坏/格式错误时的容错
- PyInstaller 打包后的 exe 能正常运行
- 中文路径、中文用户名环境下正常工作
