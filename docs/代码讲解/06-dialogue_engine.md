# `dialogue_engine.py`：成本闸门、冷却和一次对话的完整流程

> 文件位置：`dialogue_engine.py` · 366 行 · 难度：★★★☆☆
>
> 前置阅读：[`05-llm.md`](05-llm.md)（`build_messages` / `deepseek_chat` / `offline_reply` 的职责）、[`03-characters-model.md`](03-characters-model.md)（`character.id`、`identity.name`）。线程部分如果陌生，先看一眼 [`../学习笔记.md`](../学习笔记.md) 里"线程"那一节。
>
> 读完后你应该能回答：
> - 为什么 `say()` 必须在后台线程里调用，而它自己又加了一把锁？
> - 为什么"记录调用时间"要放在发请求**之前**？
> - 冷却默认是 0（不限制），什么情况下才会触发 `min-interval`？为什么设置了间隔后重启仍然生效？
> - 对话日志里多写一个字段，会在哪里出问题？

---

## 0. 一句话定位

**`dialogue_engine.py` 是"这次要不要花钱"的唯一裁判：它把玩家的一句话变成一轮完整对话——记玩家事件、过成本闸门、调 API 或本地模板、记 NPC 事件、追加日志，最后返回一个带审计信息的 `Reply`。**

删掉它，`game/world.py` 就得自己拼 prompt、自己判断冷却、自己写日志；成本规则会散落在 UI、线程、日志三处，迟早漏一个。

它和 `llm.py` 的分工可以用一句话概括：

> `llm.py` 负责"怎么把话说出来"，`dialogue_engine.py` 负责"这次该不该说、说完怎么记账"。

---

## 1. 它在整个游戏里的位置

```
主线程（pygame 60 FPS）
  │  玩家按 1/2/3
  ▼
world._start_reply()                      game/world.py:150
  │  dialogue_box.set_pending(...)
  │  threading.Thread(target=worker).start()
  ▼
┌──────────────────── 后台线程 ────────────────────┐
│ engine.say(character, player_text)               │
│   │                                              │
│   ├─ with self._lock          ← 同一时间只跑一轮 │
│   ├─ make_event("你") → _append_event → jsonl    │
│   ├─ _api_allowed                                │
│   │    ├─ False → offline_reply                  │
│   │    └─ True  → 记时间 + 存盘                  │
│   │               → build_messages               │
│   │               → chat_fn (HTTP, 阻塞)          │
│   │               → 失败则 offline_reply          │
│   ├─ make_event(NPC) → _append_event → jsonl     │
│   └─ return Reply(text, via_api, reason)         │
└───────────────────────┬──────────────────────────┘
                        │ queue.Queue.put(...)
                        ▼
主线程下一帧 world._drain_replies()      game/world.py:210
  │
  ▼
DialogueBox.set_reply(text, via_api, reason)
  │
  ▼
画面：台词 + "DeepSeek / 本地模板" 徽章 + 降级原因
```

两条边界要记牢：

- **向上**：`say()` 是同步阻塞的。主线程调用它，窗口就会停住，直到 HTTP 返回或 20 秒超时。
- **向下**：它只通过 `llm.py` 的公开函数说话，不直接碰 `urllib`。想换模型供应商，改 `llm.py` 即可。

---

## 2. 读之前必须懂的 6 个概念

### 2.1 阻塞 IO 与后台线程

`deepseek_chat()` 里的 `urlopen` 会等网络。等待期间，**当前线程什么都做不了**。

放到后台线程后：

- 主线程继续以 60 FPS 画"对方正在想…"；
- 后台线程慢慢等 HTTP；
- 结果通过 `queue.Queue` 交回主线程。

`game/world.py:175` 用的是 `threading.Thread(..., daemon=True)`。`daemon=True` 的意思是"关窗口时别拦着进程退出"，不是"这个线程更安全"。

### 2.2 `Lock` 保护的是"一段事务"

```python
with self._lock:
    ...
```

`with` 进入时加锁，退出时（包括抛异常）自动释放。它保证同一时刻只有一个线程在执行这段代码。

这里锁住的不是"一个变量"，而是**一整轮对话**：写玩家事件 → 判闸门 → 可能发 20 秒 HTTP → 写 NPC 事件。粒度很粗，但语义正确：同一轮对话不能被另一轮插进来。

### 2.3 `queue.Queue` 为什么比共享 list 好

后台线程不能直接改 pygame 的状态（UI 在主线程画）。它把 `(npc_id, reply, error)` 放进队列，主线程每帧 `get_nowait()` 取一次。队列内部自带锁，取不到就抛 `queue.Empty`，不会阻塞主线程。

### 2.4 `frozen dataclass` 作为返回值

```python
@dataclass(frozen=True)
class Reply:
    text: str
    via_api: bool
    reason: str
```

创建后不能改。它是一次对话的"回执"：说了什么、是否真花了 token、为什么。UI 只读它，不负责解释内部状态。

### 2.5 依赖注入：`clock`、`chat_fn`、路径

构造函数允许你换掉：

| 参数 | 生产值 | 测试值 | 作用 |
| --- | --- | --- | --- |
| `chat_fn` | `deepseek_chat` | 一个返回固定字符串的假函数 | 不联网也能测完整流程 |
| `clock` | `time.time` | `lambda: 1000.0` | 让冷却可预测 |
| `log_path` | `logs/dialogue.jsonl` | 临时目录 | 不污染真实存档 |
| `state_path` | `.cache/api_state.json` | 临时目录 | 不污染真实冷却 |

这就是为什么 `tests/test_dialogue.py` 能在一秒内跑完，且不花一分钱。

### 2.6 闸门（gate）与审计字段

"闸门"是一个返回 `(bool, str)` 的判断：允许吗？为什么？

```python
allowed, reason = self._api_allowed(character)
```

`reason` 不是给日志看的，是给**玩家**看的。UI 会把它翻译成"冷却中，本次用本地模板"这类人话。没有它，你只知道"这次没调 API"，不知道是没 key、被强制离线，还是冷却。

---

## 3. 代码地图

| 行号 | 内容 | 一句话 |
| --- | --- | --- |
| 1–38 | 模块 docstring | 流程图、为什么单独一个引擎、线程模型 |
| 40–48 | 标准库 import | json / os / threading / time / dataclass / Path / typing |
| 50–62 | `llm` import | 引擎用到的 9 个名字 |
| 63–67 | `settings` import | 日志路径、状态路径、历史上限 |
| 69–70 | 常量 | 玩家显示名 `"你"`、内存上限 200 |
| 73–79 | `Reply` | 三个审计字段 |
| 82–83 | `_truthy()` | 环境变量布尔解析 |
| 86–142 | `DialogueEngine.__init__` | 依赖、路径、加载历史与冷却 |
| 148–151 | `api_enabled` | 有没有 key 且没被强制离线 |
| 153–159 | `status_text` | 给 HUD 的一行状态 |
| 161–163 | `recent()` | 返回事件副本 |
| 165–167 | `greeting()` | 委托给本地招呼 |
| 173–239 | `say()` | 一轮对话的完整事务 |
| 245–276 | `_api_allowed()` | 四种原因 |
| 278–289 | `cooldown_remaining()` | 给 UI 的剩余秒数 |
| 295–308 | `_append_event()` | 内存裁剪 + 追加 JSONL |
| 310–343 | `_load_events()` | 启动时读最近 60 行 |
| 345–357 | `_load_api_state()` | 重启后仍记得上次调用时间（间隔 > 0 时冷却生效） |
| 359–366 | `_save_api_state()` | 写回冷却时间 |

---

## 4. 逐段讲解

### 4.1 第 1–38 行：docstring 里的调用链、线程模型与"锁 ≠ 冷却"

开头先画了调用链（第 5–14 行），再解释"为什么要单独一个引擎"（第 16–19 行）：

```
- 游戏循环只关心"有没有结果"，不关心 HTTP 怎么发；
- 成本规则集中在一个地方，不会这里漏一个、那里漏一个；
- 日志格式统一，以后想接 Web 或做回放，直接读同一个 jsonl 即可。
```

然后是线程模型（第 21–26 行）：

```
`deepseek_chat` 是阻塞的，可能等十几秒。主循环绝对不能直接调用。
World 会开一个后台线程调用 `say()`，主循环继续画"对方正在想…"。
同一个引擎同一时间只处理一轮对话（`self._lock`），避免连点选项时
同时发两个请求、烧两份 token。
```

这段不是装饰。它提前回答了读者最容易犯的两个错：在主线程调用、以为连点会发两次请求。

docstring 末尾还补了一段"教学注解：锁 ≠ 冷却"（第 28–37 行），把两件容易混的事拆开：

- `self._lock` 只保证**串行**：两个线程同时调用 `say()` 时，后一个会等前一个释放锁，不会同时发两个 HTTP 请求；
- 后一个线程拿到锁后**要不要真的再发一次**，由 `_api_allowed()` 决定。默认 `min_interval_seconds = 0` 时它仍会真实调用；显式设成 600 才会命中 `min-interval` 走本地模板；
- UI 层的 `_pending` 是另一道防抖：正在等回复时直接忽略新的按键。

所以默认配置下的防连点主要靠 UI 的 `_pending`；想靠引擎省钱，必须显式设置冷却。

### 4.2 第 69–83 行：常量、`Reply` 和一个小工具

```python
PLAYER_SPEAKER = "你"
MAX_EVENTS_IN_MEMORY = 200
```

`PLAYER_SPEAKER` 是玩家在日志和 prompt 里的显示名。它必须和 `llm.offline_reply` 里"排除自己说的话"的逻辑对得上——那里比较的是 `event.get("speaker") != character.identity.name`，玩家名 `"你"` 天然不会和任何 NPC 重名。

`MAX_EVENTS_IN_MEMORY = 200` 是内存上限。日志文件可以无限长，但内存里的列表必须有上限，否则玩几小时后每次拼 prompt 都要遍历几千条。

**`Reply` 是一张回执。**

```python
@dataclass(frozen=True)
class Reply:
    text: str
    via_api: bool
    reason: str
```

三个字段各回答一个问题：

| 字段 | 回答 | 谁在用 |
| --- | --- | --- |
| `text` | 玩家该看到什么 | 对话框正文 |
| `via_api` | 这次真的花了 token 吗 | "DeepSeek / 本地模板"徽章 |
| `reason` | 为什么是现在这个结果 | 底部小字、HUD 的"最近" |

`frozen=True` 表示它不能被中途改写：这是"已经发生的事"的记录，不是可变状态。它会被放进 queue、跨线程传给主线程，不可变让这件事更安全。

```python
def _truthy(value: str | None) -> bool:
    return (value or "").strip().lower() in {"1", "true", "yes", "on"}
```

环境变量是字符串，`bool("0")` 是 `True`，所以不能直接转。这里只认四种写法，大小写和前后空格都容忍：

| 值 | 结果 |
| --- | --- |
| `"1"` / `"true"` / `"YES"` / `" on "` | `True` |
| `"0"` / `"false"` / `""` / `None` | `False` |
| `"off"` / `"no"` | 也是 `False`（不在集合里） |

### 4.3 第 89–142 行：构造函数，先校验再加载

签名里的 `*` 表示后面全是**仅关键字参数**。调用时写 `DialogueEngine(chars, log_path=...)`，不能按位置传，减少"参数顺序写错"的事故。

**第一件事：至少一个角色。**

```python
if not characters:
    raise ValueError("至少需要一个角色")
```

`characters` 标注是 `Sequence`，实际传进来的可能是 list，也可能是 `dict.values()`（`world.py:49` 传的就是 `self.characters.values()`）。空序列会让后面所有逻辑没有意义，所以在入口就拒绝。

```python
self.characters = {character.id: character for character in characters}
```

存成 id → 角色 的字典。**目前 `say()` 并不使用这张表**，它只是引擎"认识哪些角色"的登记表，顺便完成非空校验。真正按 id 找角色的是 `world.py`。这算一处可以清理的冗余，但留着也不影响正确性。

**配置与环境开关。**

```python
self.config = config or DeepSeekConfig.from_env()

if force_offline is None:
    self.force_offline = _truthy(os.getenv("FISHERMAN_OFFLINE")) or _truthy(
        os.getenv("DEEPSEEK_OFFLINE")
    )
else:
    self.force_offline = force_offline
```

`force_offline` 是三态：

| 值 | 行为 |
| --- | --- |
| `None`（默认） | 看环境变量 |
| `True` | 强制离线，无视环境 |
| `False` | 强制在线（只要有 key），无视 `FISHERMAN_OFFLINE=1` |

测试用 `force_offline=False` 来确保"即使开发机设了离线变量，这个测试也要走 API 分支"。

**路径与上限。**

```python
self.log_path = Path(log_path)
self.state_path = Path(state_path)
self.history_limit = max(1, int(history_limit))
self.min_interval_seconds = max(
    0,
    int(
        self.config.min_interval_seconds
        if min_interval_seconds is None
        else min_interval_seconds
    ),
)
```

- `Path(...)` 让字符串和 `Path` 都能传；
- `history_limit` 至少 1，防止 0 导致 prompt 里没有任何历史；
- 冷却的优先级：显式参数 > 配置（配置又来自环境变量 `DEEPSEEK_MIN_INTERVAL_SECONDS`）> `llm.DEFAULT_MIN_INTERVAL_SECONDS`（默认 0，即不限制）。

> **一个真实的不一致**：`settings.py:176` 定义了 `MIN_API_INTERVAL_SECONDS = 0`，但全项目没有任何地方 import 它。真正生效的是 `llm.py:77` 的 `DEFAULT_MIN_INTERVAL_SECONDS = 0` 和 `llm.py:114` 的 `min_interval_seconds: int = DEFAULT_MIN_INTERVAL_SECONDS`。两处默认值现在都是 0，所以看不出问题；哪天有人只改 `settings.py`，会发现"改了没用"。这是 4.15 节重构建议的第一条。

**加载历史与冷却。**

```python
self.events: list[Event] = self._load_events()
self._last_api_at: dict[str, float] = self._load_api_state()
self._lock = threading.Lock()
self.last_reason = "idle"

self.log_path.parent.mkdir(parents=True, exist_ok=True)
self.state_path.parent.mkdir(parents=True, exist_ok=True)
```

顺序值得注意：

1. 先 `_load_events()` / `_load_api_state()`，它们在文件不存在时返回空，不会崩；
2. 再建目录。因为加载只读，不需要目录先存在；
3. `_lock` 必须在任何线程启动前创建；
4. `last_reason = "idle"` 是 HUD 的初始文案，UI 会把它翻译成"还没有对话"。

### 4.4 第 148–167 行：给 UI 的只读接口

```python
@property
def api_enabled(self) -> bool:
    """配置了 key 且没有强制离线，才叫"在线"。"""
    return self.config.enabled and not self.force_offline
```

注意它**不考虑冷却**。所以右上角可能显示"DeepSeek 在线"，但这一轮仍然走本地模板——标题区的 `reason` 会说明"冷却中，本次用本地模板"（仅当显式设置了冷却间隔，例如 `DEEPSEEK_MIN_INTERVAL_SECONDS=600`）。两个信息层次不同：

- `status_text`：后端**能力**（有没有 key、是否被强制离线）；
- `Reply.reason`：这一轮**实际**发生了什么。

```python
@property
def status_text(self) -> str:
    if self.api_enabled:
        return f"DeepSeek 在线 · {self.config.model}"
    if self.force_offline:
        return "离线模板（已强制离线）"
    return "离线模板（没有 API Key）"
```

三种状态互斥，顺序不能反：先判"在线"，再判"强制离线"，最后只剩"没 key"。

```python
def recent(self, limit: int = 12) -> list[Event]:
    return [dict(event) for event in self.events[-limit:]]
```

返回的是**浅拷贝**。事件的值全是字符串，浅拷贝就够安全；UI 拿到后即使 `event["text"] = ...` 也改不到引擎内部。如果直接返回 `self.events[-limit:]`，那是一个新列表但元素是同一批字典，UI 一改就污染历史。

```python
def greeting(self, character: Character) -> str:
    return greeting_line(character)
```

纯委托。它**不写日志**，`tests/test_dialogue.py:194-200` 专门断言了这一点：打开对话框不应该产生对话记录，也不应该花 token。

### 4.5 第 173–239 行：`say()`，一轮对话的五步

先把整段压缩成伪代码：

```
1. 清洗玩家台词；空 → ValueError（锁外）
2. 加锁
3. 玩家事件入历史 + 写日志
4. 判闸门
   ├ 不允许 → 本地模板 → NPC 事件入历史 → 返回 Reply(False, reason)
   └ 允许   → 记时间 + 存盘
              → build_messages
              → try: chat_fn → clean → 非空
                except: 本地模板，reason=api-error:类型
              → NPC 事件入历史 → 返回 Reply(via_api, reason)
5. 释放锁
```

**第 1 步：先校验，再进锁。**

```python
text = clean_text(player_text)
if not text:
    raise ValueError("玩家台词不能为空")
```

放在锁外有两个好处：参数错误不占锁；也不会留下"玩家说了一句空话"的日志。游戏里玩家只能选固定的 1/2/3，所以正常不会触发。

**第 2–3 步：玩家的话先入历史。**

```python
with self._lock:
    player_event = make_event(PLAYER_SPEAKER, text, clock=self.clock)
    self._append_event(player_event)
```

为什么不是"等 NPC 回复成功了一起写"？

- 即使 API 失败，玩家也确实说过这句话，历史应该完整；
- `offline_reply` 需要看到"上一位说话人"和当前历史长度；
- 如果进程在 HTTP 中途被杀，至少玩家的输入还在日志里。

**第 4 步：闸门。**

```python
allowed, reason = self._api_allowed(character)
if not allowed:
    reply_text = offline_reply(character, self.events, player_text=text)
    reply_event = make_event(character.identity.name, reply_text, clock=self.clock)
    self._append_event(reply_event)
    self.last_reason = reason
    return Reply(reply_text, False, reason)
```

不允许时**不构造 messages，不发请求**，直接本地模板。注意传给 `offline_reply` 的 `self.events` 已经包含刚写入的玩家事件，所以模板能接住"你问……"这个话头。

**第 5 步：允许时，先记时间再发请求。**

```python
self._last_api_at[character.id] = self.clock()
self._save_api_state()

messages = build_messages(...)
try:
    reply_text = clean_text(self.chat_fn(messages, self.config))
    ...
```

这四行的顺序是全文最值得停下来想的地方：

```
记时间 → 落盘 → 拼 prompt → 发请求
```

而不是：

```
发请求 → 成功了才记时间
```

原因：**失败也要占用冷却。** 如果网络断了、额度用完了、服务端 500，你肯定不希望玩家连点三次选项就重试三次、烧三次钱（有些失败其实已经到了服务端）。先把时间记上，失败就老老实实走本地模板；在设置了冷却间隔（例如 600 秒）时，要等过了这段时间才会再次尝试真实调用。

注意默认 `min_interval_seconds = 0` 时，时间戳仍然会记录和落盘，但冷却判断永远不会拦截——这是为了不让玩家聊到第二句就突然退回模板。想做成本兜底时，显式设置 `DEEPSEEK_MIN_INTERVAL_SECONDS=600`，此时失败也会占用这 10 分钟的额度。代价是一次纯粹的网络抖动会浪费这个角色的真实调用额度，这是**用一点点可用性换成本确定性**。

`build_messages` 的调用仍在记录时间之后（`dialogue_engine.py:206-214`）；若哪天要重构，可以把纯本地的 prompt 拼装挪到记时间之前，避免拼装异常浪费冷却额度（见 4.15 节）。

**第 5.5 步：异常统一降级。**

```python
try:
    reply_text = clean_text(self.chat_fn(messages, self.config))
    if not reply_text:
        raise ValueError("空回复")
    via_api = True
    reason = "api"
except Exception as exc:  # 网络、额度、格式问题都降级，不中断游戏
    print(f"[warn] DeepSeek 失败，改用本地模板：{exc}")
    reply_text = offline_reply(character, self.events, player_text=text)
    via_api = False
    reason = f"api-error:{type(exc).__name__}"
```

几个细节：

- `clean_text` 再洗一次，是因为 `chat_fn` 是注入的——测试里的假函数可能返回带换行的字符串，不能假设它和 `deepseek_chat` 一样干净。
- 空回复主动抛 `ValueError`，走同一条降级路径。
- `except Exception` 不捕 `BaseException`，所以 `KeyboardInterrupt`、`SystemExit` 仍然能正常退出。
- `reason` 只放**异常类型名**（`api-error:DeepSeekError`、`api-error:TimeoutError`），不放整段消息。原因代码要短、稳定、能显示在 HUD 上；详细信息在 `print` 那一行。
- 失败时冷却**不会**回滚，这是上面说的刻意取舍。

**第 5.6 步：记 NPC 事件并返回。**

```python
reply_event = make_event(character.identity.name, reply_text, clock=self.clock)
self._append_event(reply_event)
self.last_reason = reason
return Reply(reply_text, via_api, reason)
```

无论走 API 还是模板，都会写这一条。于是"一轮对话 = 两条日志"成为稳定契约，测试可以直接断言行数。

**锁的范围。** 从玩家事件一直锁到返回，包含 20 秒的网络等待。这意味着同一个角色的第二个请求会在 `with self._lock` 那里**排队**，而不是被拒绝。等它拿到锁时：

- 玩家事件照样写入；
- 如果显式设置了冷却（`min_interval_seconds > 0`），闸门看到刚刚更新的时间戳，返回 `min-interval`，它得到一句本地回复，不会再花钱；
- 如果使用默认的 `0`，闸门会再次放行，第二个请求真的会再调用一次 API——锁只保证**串行**，不负责省钱。

所以默认配置下防连点主要靠 UI 的 `_pending`；若想多一道成本保险，就显式设置 `DEEPSEEK_MIN_INTERVAL_SECONDS=600`。不要把"锁"和"冷却"当成同一个东西。

### 4.6 第 245–289 行：四种 reason

```python
def _api_allowed(self, character: Character) -> tuple[bool, str]:
    if self.force_offline:
        return False, "offline-forced"
    if not self.config.api_key:
        return False, "no-api-key"

    last = self._last_api_at.get(character.id)
    now = self.clock()
    if last is not None and now - last < self.min_interval_seconds:
        return False, "min-interval"
    return True, "api"
```

| reason | 触发条件 | UI 文案（`game/ui.py:726`） |
| --- | --- | --- |
| `offline-forced` | `FISHERMAN_OFFLINE` / `DEEPSEEK_OFFLINE` / 显式参数 | 已强制离线，本次用本地模板 |
| `no-api-key` | 没有 key | 没有 API Key，本次用本地模板 |
| `min-interval` | `min_interval_seconds > 0` 且距上次真实调用不足该秒数 | 冷却中，本次用本地模板 |
| `api` | 允许，且请求成功 | 本次真实调用了 DeepSeek |

顺序有意义：强制离线优先级最高（用户明确要求），其次是没有凭据（根本没能力），最后才是冷却（有能力但先等等）。

`self._last_api_at.get(character.id)` 用 `.get` 而不是 `[]`：从没调用过的角色没有键，返回 `None`，直接允许。

```python
def cooldown_remaining(self, character_id: str) -> int:
    last = self._last_api_at.get(character_id)
    if last is None:
        return 0
    remaining = self.min_interval_seconds - (self.clock() - last)
    return max(0, int(remaining))
```

- 从没调用过 → 0；
- `min_interval_seconds == 0`（默认）→ 永远是 0；
- 已过冷却 → 0（`max` 防止负数）；
- 还在冷却 → 向下取整的秒数；599.9 秒会显示 599。
- 它**不检查** `force_offline` 或有没有 key。一个离线配置也可能算出"还有 300 秒"，因为时间戳是上次在线时留下的。UI 用之前要先看 `api_enabled`。

这个方法是给 UI 预留的，目前 `game/ui.py` 还没有调用它（HUD 只显示 `status_text` 和 `last_reason`）。如果你想做"冷却倒计时"，接口已经在了。

### 4.7 第 295–308 行：写事件，失败也不崩

```python
def _append_event(self, event: Event) -> None:
    self.events.append(event)
    if len(self.events) > MAX_EVENTS_IN_MEMORY:
        self.events = self.events[-MAX_EVENTS_IN_MEMORY:]

    try:
        with self.log_path.open("a", encoding="utf-8") as handle:
            handle.write(event_to_jsonl(event) + "\n")
    except OSError as exc:
        print(f"[warn] 无法写入对话日志：{exc}")
```

三个决定：

1. **先内存，后磁盘。** 即使磁盘写失败，这一轮对话在内存里仍然完整，玩家能继续玩。
2. **裁剪用重新赋值。** `self.events = self.events[-200:]` 会创建一个新列表；旧的引用（如果有人持有）不会突然变短。UI 通过 `recent()` 拿的是副本，所以不受影响。
3. **只捕 `OSError`。** 磁盘满、权限不足、路径被占用都会抛 `OSError`；日志写不进去不值得让游戏崩。但如果是代码 bug（比如事件里混进了不可序列化的对象，`json.dumps` 抛 `TypeError`），它会照常冒出来——这是对的，不该被吞。

`open("a")` 是追加模式：每次只写一行，不重写整个文件。断电最多丢最后一行，前面仍是合法 JSONL。

`self.log_path.parent.mkdir(...)` 已经在构造函数里做过，所以这里不用再建目录。

### 4.8 第 310–343 行：读日志，坏数据的第一道防线

```python
lines = self.log_path.read_text(encoding="utf-8").splitlines()
...
for line in lines[-60:]:
    line = line.strip()
    if not line:
        continue
    try:
        event = json.loads(line)
    except json.JSONDecodeError:
        continue
    if not all(isinstance(event.get(key), str) for key in ("speaker", "text", "time")):
        continue
    events.append({
        "speaker": event["speaker"],
        "text": event["text"],
        "time": event["time"],
    })
return events[-MAX_EVENTS_IN_MEMORY:]
```

逐条解释：

**为什么只读最后 60 行？**

prompt 最多只需要最近 20 条（`history_limit`），留 60 行是给"UI 历史记录"和"手工排查"一点余量。**注意实现细节：它先用 `read_text()` 把整个文件读进内存，再切片 `[-60:]`。** 所以"只读 60 行"是逻辑上的，不是 IO 上的；日志长到几十 MB 时，启动仍然会慢一下。真要省，可以倒着读文件尾部，但那是另一个复杂度。

**为什么逐行 `json.loads` 并跳过坏行？**

手工编辑、磁盘写一半、旧版本格式，都可能留下坏行。一行坏了不应该让整个历史消失，所以 `except json.JSONDecodeError: continue`。

**为什么严格校验三个字段都是 `str`？**

这是契约的落地：

- 缺字段 → `.get()` 返回 `None`，不是 `str`，跳过；
- 数字/对象类型的 `text` → 跳过；
- 多出来的字段 → 校验通过，但下面的 `append` **只挑三个键**，多余字段被丢掉。

最后一条很重要：**日志是坏数据的第一道防线，但也是最容易悄悄丢信息的地方。** 如果你在 `make_event` 里加了 `mood` 字段，却忘了改这里，重启后 `mood` 就消失了，而且不会有任何报错。

**它是完美的防线吗？不是。**

如果某一行是合法 JSON 但不是对象，比如：

```
[1, 2, 3]
```

`json.loads` 成功返回 `list`，下一行 `event.get(...)` 会抛 `AttributeError`——这个异常不在 `except` 里，会一路冒到 `DialogueEngine.__init__`，游戏启动失败。也就是说，它防住了"坏 JSON"和"字段类型不对"，但没防住"JSON 根不是对象"。

同样的洞在 `_load_api_state` 里也有（见 4.9）。修法很简单，但当前代码没有做——这是读源码时应该看见的东西，不是背下来的结论。

还有一个入口问题：`read_text(encoding="utf-8")` 如果遇到非 UTF-8 字节，会抛 `UnicodeDecodeError`（`ValueError` 的子类），而这里只捕了 `OSError`，所以二进制垃圾同样会让启动失败。

### 4.9 第 345–366 行：把冷却写进磁盘

```python
def _load_api_state(self) -> dict[str, float]:
    if not self.state_path.exists():
        return {}
    try:
        raw = json.loads(self.state_path.read_text(encoding="utf-8"))
        return {
            str(key): float(value)
            for key, value in raw.items()
            if isinstance(value, (int, float))
        }
    except (OSError, ValueError, TypeError):
        return {}
```

存的是"角色 id → 上次真实调用的 Unix 时间戳"：

```json
{
  "chen_haisheng": 1765339200.123,
  "lin_xiaoman": 1765335600.456
}
```

- 重启后 `_last_api_at` 被恢复，`_api_allowed` 仍然能算出剩余冷却。**冷却不是内存里的临时状态，而是持久化的账本。**
- `isinstance(value, (int, float))` 过滤掉字符串、`None`、对象；坏值不会让 `float()` 抛错。
- `bool` 是 `int` 的子类，所以 `true` 会被转成 `1.0`。这是类型过滤的小漏洞，但真实文件里不会出现。
- `except (OSError, ValueError, TypeError)`：文件读不了、不是 JSON、根不是字典（`.items()` 抛 `AttributeError`——注意这个**不在**捕获列表里）分别对应不同异常。和 `_load_events` 一样，"根不是对象"会漏出去。

```python
def _save_api_state(self) -> None:
    try:
        self.state_path.write_text(
            json.dumps(self._last_api_at, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except OSError:
        pass
```

- 每次真实调用前写一次，不频繁，够用。
- 写失败**完全静默**（`pass`），连 warn 都没有。内存里的时间戳仍然生效，所以本次进程不会重复花钱；但重启后账本丢失，冷却会归零。
- `write_text` 不是原子写：它先截断再写。如果正好在截断后崩溃，文件会变成空文件或半截 JSON，下次启动 `_load_api_state` 返回 `{}`，冷却同样丢失。

这就是"重启后又花钱"最隐蔽的一条路径：不是逻辑错了，而是持久化没有原子性。

### 4.10 一轮对话的时间线

把一次在线调用画成时间轴（假设 `min_interval_seconds=600`）：

```
t=0      玩家选"今天鱼多吗？"
t=0.00   append 玩家事件（内存 + 日志）
t=0.00   _api_allowed → (True, "api")
t=0.00   _last_api_at[id] = t；写 api_state.json
t=0.00   build_messages
t=0.01   POST /chat/completions
t=1.80   返回 JSON → clean_text
t=1.80   append NPC 事件（内存 + 日志）
t=1.80   Reply(via_api=True, reason="api")
...
t=5.00   玩家又选一句
         _api_allowed → (False, "min-interval")
         本地模板，0 token
```

如果 t=1.80 失败：

```
t=1.80   except Exception
         print [warn]
         offline_reply
         append NPC 事件
         Reply(via_api=False, reason="api-error:DeepSeekError")
t=5.00   仍然 min-interval（因为 t=0 已经记账）
```

失败也写 NPC 事件，所以玩家总能看到一句回复；区别只在 `via_api` 和 `reason`。

### 4.11 四个常见坑

**坑 1：在主线程直接 `engine.say()`。**

```python
# 不要这样
reply = self.engine.say(character, "你好")
```

窗口会卡住，最长 `timeout_seconds`（默认 20 秒）。Windows 可能把窗口标成"未响应"，玩家以为游戏死了。正确做法是 `world.py:166-175` 的 worker 线程 + queue。

判断方法：如果每次按选项后画面完全静止、连"思考中…"的三个点都不动，八成是主线程被阻塞了。

**坑 2：把冷却只放在内存里。**

如果 `_last_api_at` 只是一个普通字典、不写文件，那么玩家关掉游戏再打开，冷却立刻归零，可以无限刷 API。这个项目用 `.cache/api_state.json` 解决了，但要注意两条边：

- `_save_api_state` 写失败是静默的；
- `write_text` 不是原子写，崩溃可能留下坏文件。

更稳的做法是"写临时文件 + `os.replace` 原子替换"，并且失败时至少 `print` 一行。

**坑 3：给日志加字段，以为下游会自动兼容。**

日志的契约是三个字符串字段。你加了 `"mood": "平静"`：

- `_append_event` 会原样写进 JSONL（因为 `event_to_jsonl` 不挑字段）；
- 下次启动 `_load_events` 会把它丢掉（只挑三个键）；
- prompt 里看不到，UI 也看不到，但你会以为它"应该在那儿"。

要么严格保持三字段，要么同时改 `make_event`、`_load_events`、prompt 和测试。**格式变更从来不是改一个地方。**

**坑 4：以为锁会让请求并行。**

`say()` 里的锁覆盖整个 HTTP 请求。两个线程同时调用，第二个会**等**第一个完成，然后再次判断闸门：如果显式设置了冷却（`min_interval_seconds > 0`），第二个会因为 `min-interval` 走本地模板；默认 `0` 时第二个会真的再发一次请求。锁保证的是**串行**，不是省钱——成本兜底要靠显式冷却或 UI 的 `_pending`。

### 4.12 如果你来重构，我会先动这三处

1. **让冷却默认值只有一个来源。** 现在 `settings.MIN_API_INTERVAL_SECONDS` 是死常量，真正生效的是 `llm.DEFAULT_MIN_INTERVAL_SECONDS` / `DeepSeekConfig` 的默认值（都是 0）。可以把"默认值"抽到一个不依赖 pygame 的小模块，`settings.py` 和 `llm.py` 都从那里取；`DialogueEngine` 也不再需要"参数 > config > 硬编码"三层回退。
2. **把 `build_messages` 挪进 `try`，或者挪到记时间之前。** 现在第 209–214 行在 `try` 外面：如果角色数据异常导致拼 prompt 抛错，时间戳已经记了、玩家事件已经写了，但 NPC 回复事件没写，异常还会直接冒到 `World`。`build_messages` 是纯本地计算，不花钱，应该先拼好再记时间；这样"拼装失败"不会浪费冷却额度（显式设置冷却时）。
3. **给持久化加一层校验和原子写。** `_load_events` 和 `_load_api_state` 都假设 JSON 根是对象；一行 `[1,2,3]` 就能让游戏启动失败。可以在 `json.loads` 后加 `if not isinstance(event, dict): continue`，状态文件加 `if not isinstance(raw, dict): return {}`；保存时用临时文件 + `os.replace`。再进一步，可以给文件加 `version` 字段，未来改格式时能识别旧数据。

---

## 5. 关键函数逐个拆

### `DialogueEngine.__init__(characters, *, config=None, force_offline=None, log_path=DIALOGUE_LOG, state_path=API_STATE_FILE, history_limit=HISTORY_LIMIT, min_interval_seconds=None, chat_fn=deepseek_chat, clock=time.time)`

- **输入**：非空角色序列；其余全是仅关键字
- **返回**：无（构造对象）
- **副作用**：创建 `logs/`、`.cache/` 目录；读取日志和冷却文件
- **异常**：`characters` 为空 → `ValueError`；`history_limit` 不是整数 → `ValueError`/`TypeError`（没有兜底）
- **边界**：`force_offline=False` 会覆盖环境变量；`min_interval_seconds` 显式值优先于 config

### `say(character, player_text) -> Reply`

- **输入**：角色对象、玩家台词
- **返回**：`Reply(text, via_api, reason)`
- **副作用**：写内存历史、追加两行 JSONL、可能发 HTTP、可能写状态文件、可能 `print` 警告
- **异常**：玩家台词清洗后为空 → `ValueError`（锁外抛出）；API 异常不会抛，统一降级
- **边界**：**同步阻塞**，必须在后台线程调用；同一引擎的调用被 `_lock` 串行化
- **保证**：正常路径下一轮对话恰好写两条事件（玩家 + NPC）

### `_api_allowed(character) -> tuple[bool, str]`

- **输入**：角色
- **返回**：`(True, "api")` 或 `(False, 原因)`
- **副作用**：无（只读 `force_offline`、`config.api_key`、`_last_api_at`、`clock`）
- **边界**：从没调用过的角色直接允许；`min_interval_seconds=0` 时永远允许

### `cooldown_remaining(character_id) -> int`

- **输入**：角色 id
- **返回**：剩余秒数，已过冷却或从未调用返回 0
- **副作用**：无
- **边界**：不判断是否离线/有没有 key；结果向下取整

### `_append_event(event) -> None`

- **输入**：三字段事件
- **返回**：无
- **副作用**：追加内存列表（超过 200 条裁剪）、追加写日志文件
- **异常**：日志写入失败只 `print` 警告；序列化失败（`TypeError`）会抛出
- **边界**：调用方负责事件格式；这里不校验

### `_load_events() -> list[Event]`

- **输入**：无（读 `self.log_path`）
- **返回**：最多 200 条合法事件；文件不存在/读不了返回 `[]`
- **副作用**：读磁盘
- **异常**：合法 JSON 但根不是对象 → `AttributeError`；非 UTF-8 字节 → `UnicodeDecodeError`（两者都未捕获）
- **边界**：先读整个文件再取最后 60 行；坏行跳过；多余字段丢弃

### `_load_api_state() -> dict[str, float]`

- **输入**：无（读 `self.state_path`）
- **返回**：角色 id → 时间戳；任何异常返回 `{}`
- **副作用**：读磁盘
- **异常**：根不是对象 → `AttributeError`（未捕获）；其余读/解析错误被吞
- **边界**：只接受 int/float 值（bool 会被当成 int）；键统一转 `str`

### `_save_api_state() -> None`

- **输入**：无（写 `self._last_api_at`）
- **返回**：无
- **副作用**：覆盖写状态文件；失败静默
- **异常**：不抛
- **边界**：非原子写，崩溃可能留下空文件/半截 JSON

---

## 6. 和其他文件的配合

| 方向 | 文件 | 约定 |
| --- | --- | --- |
| 我 import | `llm.py` | `ChatFn` / `DeepSeekConfig` / `Event` / `build_messages` / `clean_text` / `deepseek_chat` / `event_to_jsonl` / `greeting_line` / `make_event` / `offline_reply` |
| 我 import | `settings.py` | 只取 `API_STATE_FILE` / `DIALOGUE_LOG` / `HISTORY_LIMIT` |
| 我 import | `characters/model.py` | 只用类型 `Character` |
| 创建我 | `game/world.py:49` | `DialogueEngine(self.characters.values())`，全默认 |
| 调用我 | `game/world.py:168` | 在 `worker()` 后台线程里 `say()` |
| 读我的结果 | `game/world.py:210-237` | 从 queue 取 `Reply`，转给对话框 |
| 读我的状态 | `game/ui.py:868-880` | `api_enabled` / `status_text` / `last_reason` |
| 读我的历史 | `game/world.py:293` | `engine.recent(40)` 给历史记录层 |
| 读我的原因 | `game/ui.py:1015-1025` | 把 reason 翻译成中文 |
| 测试我 | `tests/test_dialogue.py` | 临时路径 + 假 chat_fn + 固定 clock |

**接口契约（改之前先看这张表）：**

| 契约 | 内容 | 破坏后果 |
| --- | --- | --- |
| 事件三字段 | `speaker` / `text` / `time` 全是 `str` | 重启后事件被静默丢弃，或启动崩溃 |
| `Reply` 三字段 | `text` / `via_api` / `reason` | UI 无法显示来源徽章 |
| reason 词表 | `api` / `min-interval` / `no-api-key` / `offline-forced` / `api-error:*` | UI 落到"API 请求失败"的兜底文案 |
| 路径 | `logs/dialogue.jsonl`、`.cache/api_state.json` | 历史/冷却丢失 |
| 线程 | `say()` 只在后台线程调用 | 窗口卡死 |

`main.py:110` 还会在启动时打印 `world.engine.status_text`，所以控制台第一行就能确认当前后端。

---

## 7. 怎么调试

### 看"这一轮到底走没走 API"

三个地方，从近到远：

1. **对话框底部小字**（`game/ui.py:725-742`）：`api` / `min-interval` / `no-api-key` / `offline-forced` / 失败兜底。
2. **右上角 HUD**（`game/ui.py:861-880`）：`status_text` + `最近：...`。
3. **控制台**：启动时打印后端；API 失败时打印 `[warn] DeepSeek 失败，改用本地模板：...`。

### 看日志尾部

```powershell
Get-Content .\logs\dialogue.jsonl -Tail 5
```

正常应该是每轮两行，字段正好三个。如果看到一行跨了多行显示，说明某处绕过了 `clean_text`。

### 看冷却账本

```powershell
Get-Content .\.cache\api_state.json
```

里面是角色 id → Unix 时间戳。想验证"重启仍遵守冷却"：调一次 API，关游戏，再开，看对话框是否显示 `min-interval`。

### 强制离线复现

```powershell
.\.venv\Scripts\python main.py --offline
```

`main.py` 会把 `FISHERMAN_OFFLINE=1` 写进环境，引擎构造时读到。也可以在当前 PowerShell 里临时设：

```powershell
$env:FISHERMAN_OFFLINE = "1"
```

验证完记得 `Remove-Item Env:FISHERMAN_OFFLINE`，否则同一个终端里后面所有运行都是离线。

### 用假后端跑完整流程（不花钱、不联网）

把下面整段粘进 PowerShell。注意 `force_offline=False`，否则你的终端里如果设了离线变量，会看不到 API 分支；路径指向临时目录，不碰真实日志：

```powershell
@'
from pathlib import Path
from data import load_characters
from dialogue_engine import DialogueEngine
from llm import DeepSeekConfig

tmp = Path("C:/Users/qqh/AppData/Local/Temp/opencode/dlg-demo")
tmp.mkdir(parents=True, exist_ok=True)
chars = load_characters()
engine = DialogueEngine(
    chars,
    config=DeepSeekConfig(api_key="test-key", model="test-model"),
    force_offline=False,
    log_path=tmp / "dialogue.jsonl",
    state_path=tmp / "api_state.json",
    chat_fn=lambda messages, config: "海风不错，今天鱼也多。",
    clock=lambda: 1000.0,
    min_interval_seconds=600,
)
print("第一次:", engine.say(chars[0], "今天鱼多吗？"))
print("第二次:", engine.say(chars[0], "再聊聊？"))
print("冷却:", engine.cooldown_remaining(chars[0].id))
'@ | .\.venv\Scripts\python -
```

预期：

```
第一次: Reply(text='海风不错，今天鱼也多。', via_api=True, reason='api')
第二次: Reply(text='...', via_api=False, reason='min-interval')
冷却: 600
```

第二次的台词来自本地模板，所以文字会和第一次不同。把 `chat_fn` 换成一个会抛 `RuntimeError("模拟断网")` 的函数，再跑一次，应该看到 `api-error:RuntimeError`。

### 看锁有没有生效

把两个 `say()` 放进两个线程同时启动，观察第二个的 `reason` 是否一定是 `min-interval`。这比读代码更能确认"锁 + 冷却"的双保险。

---

## 8. 动手改一改

### 练习 1（简单）：把冷却改成 30 秒

不用改代码，用环境变量：

```powershell
$env:DEEPSEEK_MIN_INTERVAL_SECONDS = "30"
.\.venv\Scripts\python main.py
```

调一次 API，等 30 秒再说话，底部应该从"冷却中"变回"本次真实调用了 DeepSeek"。

思考：

- 这个变量是在什么时候读的？运行中改环境变量有用吗？
- 为什么 `settings.py` 里的 `MIN_API_INTERVAL_SECONDS` 改了没用？

### 练习 2（中等）：让 HUD 显示"全员冷却"

目标：在线但没有角色可调用时，`status_text` 显示还要等多久。

骨架（只改 `dialogue_engine.py`）：

```python
@property
def status_text(self) -> str:
    if not self.api_enabled:
        if self.force_offline:
            return "离线模板（已强制离线）"
        return "离线模板（没有 API Key）"

    remainings = [self.cooldown_remaining(cid) for cid in self.characters]
    if not remainings or min(remainings) == 0:
        return f"DeepSeek 在线 · {self.config.model}"
    minutes = (min(remainings) + 59) // 60
    return f"DeepSeek 在线 · 全员冷却 {minutes} 分"
```

验收：

- 刚启动时四个角色都没调用过，应显示"在线 · 模型名"；
- 四个角色都调过一遍后，应显示"全员冷却 N 分"；
- `main.py --offline` 时仍然显示"已强制离线"。

注意 `cooldown_remaining` 对"从没调用过"返回 0，所以 `min(remainings)` 只有在**所有**角色都调用过之后才会大于 0。这正是"全员冷却"的语义。

### 练习 3（进阶）：给每个角色加"每天最多 N 次"

目标：在可选冷却（`min_interval_seconds > 0` 时生效）之外，再加一道日上限闸门，并持久化。

先想清楚三件事：

1. 计数存哪？**不要**直接往 `api_state.json` 里塞一个 `{"counts": {...}}`——`_load_api_state` 只保留 float 值，会把字典过滤掉。要么单独一个文件，要么给格式加版本号。
2. 什么时候加一？和冷却一样，**发请求前**加，失败也算一次。
3. 新 reason 叫什么？`daily-limit`。UI 的 `reason_map` 不认识它，会落到"API 请求失败"的兜底文案，所以要同步加一条映射。

骨架：

```python
DAILY_LIMIT = 6
DAY_SECONDS = 86400

# __init__ 里
self._recent_calls: dict[str, list[float]] = self._load_call_log()

# _api_allowed 里，放在冷却判断之前或之后都行，但要写清顺序
now = self.clock()
calls = [t for t in self._recent_calls.get(character.id, []) if now - t < DAY_SECONDS]
if len(calls) >= DAILY_LIMIT:
    return False, "daily-limit"

# 记时间的地方
self._recent_calls.setdefault(character.id, []).append(now)
self._save_call_log()   # 单独文件，别混进 api_state.json
```

验收：

- 连续调用同一角色 6 次（把冷却设成 0 方便测），第 7 次返回 `daily-limit`；
- 重启后计数还在；
- 第 7 次的台词仍然是本地模板，游戏不崩。

思考：时间窗口用"最近 86400 秒"还是"自然日"？前者实现简单，后者符合玩家直觉，但需要处理时区。

---

## 9. 自测题

**Q1.** `say()` 自己已经加了锁，为什么 `world.py` 还要用 `_pending` 挡住连点？

<details>
<summary>答案</summary>

两者目的不同。`_pending` 是 UI 层的防抖：请求还没回来时，再按选项直接忽略，连"排队"都不发生。`_lock` 是引擎层的正确性保证：即使有别的调用方（另一个线程、未来的命令行工具）同时进来，也不会真的并发发两个请求。不过默认 `min_interval_seconds = 0` 时，第二个调用拿到锁后会再次通过闸门、真的再调用一次 API——所以默认配置下防连点主要靠 `_pending`；只有显式设了冷却，第二道防线才会在锁释放后返回 `min-interval`。

</details>

**Q2.** 为什么 `_last_api_at` 要在发请求**之前**更新并落盘？

<details>
<summary>答案</summary>

为了让"失败"也占用冷却。否则网络断开或服务端 500 时，玩家每点一次就会重试一次，可能反复烧钱（有些失败其实已经在服务端计费）。默认 `min_interval_seconds = 0` 时这条时间戳不会拦截任何请求（下一句仍会真实调用，因为不想让玩家聊到第二句就突然退回模板）；只有显式设置 `DEEPSEEK_MIN_INTERVAL_SECONDS=600` 这类间隔时，失败才会占用该角色的冷却额度，这是用可用性换成本确定性。更新后还要 `_save_api_state()`，否则重启会忘记这次尝试。

</details>

**Q3.** 关掉游戏再打开，设置了冷却间隔时冷却为什么还在？默认 0 时呢？依赖哪两个文件/方法？

<details>
<summary>答案</summary>

冷却时间戳写在 `.cache/api_state.json` 里。启动时 `_load_api_state()` 把它读回 `self._last_api_at`，之后 `_api_allowed()` 用 `now - last < min_interval_seconds` 判断：显式设了 600 时会拦截，默认 0 时 `now - last < 0` 恒为假，等于不冷却（但时间戳仍会照常记录）。日志文件 `logs/dialogue.jsonl` 则是另一件事：它恢复的是对话历史，不是冷却。两个文件各管各的，不要混。

</details>

**Q4.** 日志里一行是合法 JSON 但不是对象（比如 `[1,2,3]`），会发生什么？

<details>
<summary>答案</summary>

`json.loads` 成功返回 list，接着 `event.get("speaker")` 抛 `AttributeError`。`_load_events` 只捕获了 `JSONDecodeError`，所以这个异常会冒到 `DialogueEngine.__init__`，导致游戏启动失败。也就是说，这道防线防住了"坏 JSON"和"字段类型不对"，但没防住"JSON 根不是对象"。修法是在 `json.loads` 后加 `if not isinstance(event, dict): continue`；`_load_api_state` 同理。

</details>

**Q5.** 如果一轮 API 调用失败，日志里会有几条事件？`Reply` 的 `via_api` 和 `reason` 分别是什么？

<details>
<summary>答案</summary>

两条：玩家事件在请求前就写了，NPC 的降级台词在 `except` 之后也会写。`via_api=False`，`reason` 形如 `api-error:DeepSeekError`（只取异常类名，不取消息）。冷却时间戳不会回滚：默认 `min_interval_seconds = 0` 时下一次仍会尝试真实调用；显式设了 600 秒时，接下来 10 分钟内这个角色都会走本地模板。

</details>

---

## 10. 一页速查

```text
dialogue_engine.py = 该不该花钱 + 怎么记账

一次 say()：
  1 清洗台词，空 → ValueError（锁外）
  2 with self._lock
  3 写玩家事件（内存 + jsonl）
  4 _api_allowed
      不允许 → offline_reply → 写 NPC 事件 → Reply(False, reason)
      允许   → 记时间 + 存盘 → build_messages → chat_fn
               ├ 成功 → clean_text → 非空 → via_api=True, reason="api"
               └ 失败 → offline_reply → via_api=False, reason="api-error:类型"
             → 写 NPC 事件 → Reply
  5 释放锁

四种 reason：
  offline-forced   强制离线
  no-api-key       没 key
  min-interval     冷却中（< min_interval_seconds）
  api              真调用了

持久化：
  logs/dialogue.jsonl     每轮 2 行，严格 {speaker,text,time}
  .cache/api_state.json   角色 id → 上次调用时间戳
  重启后两者都恢复：历史 + 冷却

线程：
  say() 阻塞，只能在后台线程
  锁保证串行；第二个人会排队，然后吃 min-interval
  结果走 queue 回主线程

四个坑：
  主线程 say() → 卡窗口
  冷却只放内存 → 重启后重复花钱
  日志多一个字段 → 重启时被静默丢掉
  以为锁会让请求并行 → 第二个其实吃 min-interval

重构优先级：
  600 单一来源 / build_messages 先拼再记时间 / 持久化加校验与原子写
```

---

上一篇：[`05-llm.md`](05-llm.md)——怎么把角色设定变成一句台词。 · 下一篇：[`07-game-art.md`](07-game-art.md)——所有像素图都是怎么用代码画出来的。
