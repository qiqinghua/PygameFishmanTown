# `characters/model.py`：角色的数据结构

> 文件位置：`characters/model.py` · 137 行 · 难度：★★☆☆☆
>
> 前置阅读：[`02-settings.md`](02-settings.md)。这一篇开始进入"数据"，不再关心窗口和像素。
>
> 读完后你应该能回答：
> - 一个 `Character` 对象里到底装了哪些层数据？哪些是必填的？
> - 为什么写 `quirks: list[str] = []` 会出错，而 `field(default_factory=list)` 不会？
> - 为什么要把角色卡拆成"稳定前缀"和"动态状态"两段？
> - 改一个字段名，会同时坏掉哪些地方？

---

## 0. 一句话定位

**`characters/model.py` 定义"一个角色由哪些数据组成"：身份、性格、学历、关系、人生经历、当前状态，以及几个把角色变成文字的小工具。它不产生任何具体人物，也不画、不走、不说话。**

具体人物在 `data.py`，绘制在 `game/art.py`，走路在 `game/sprites.py`，说话在 `llm.py`。这个文件只负责**数据契约**：字段叫什么、是什么类型、默认值是多少。

它和 Web 版共用同一套字段约定。这意味着它不是"随便改的内部结构"，而是**跨端接口**。

---

## 1. 它在整个游戏里的位置

```
                 data.py
        （四位居民的具体内容）
                    │  构造 Character(...)
                    ▼
        characters/model.py
        ┌──────────────────────────────┐
        │ Identity / Personality       │
        │ Education / Relationship     │
        │ LifeEvent / CharacterState   │
        │            Character         │
        │ find_relationship()          │
        │ mutual_affinity()            │
        │ to_dict()                    │
        │ render_stable_card()         │
        │ render_dynamic_state()       │
        └───────┬──────────────┬───────┘
                │              │
                ▼              ▼
        game/world.py      llm.py
        id -> Character    system prompt 的两段文字
                │              │
                ▼              ▼
        game/sprites.py    DeepSeek / 离线模板
        （只读 identity.name）
```

注意两个"没有箭头"的地方：

- `dialogue_engine.py` 持有 `Character`，但**只把对话事件写进 JSONL，不序列化角色本身**；
- `game/tilemap.py` 和 `game/art.py` 不 import 这个文件，它们只通过**字符串 id** 和角色数据发生间接联系。

---

## 2. 读之前必须懂的 5 个概念

### 2.1 dataclass 自动生成了什么

`@dataclass` 会读取类里带类型注解的字段，自动生成：

- `__init__`：按字段顺序接收参数；
- `__repr__`：打印成 `Character(id='amu', identity=Identity(...), ...)`；
- `__eq__`：逐字段比较两个对象是否相等。

它**不会**自动生成 `to_json`、`validate`、`copy`。这个文件里的 `to_dict` 是手写的，`render_*` 也是手写的。

一个关键规则：**有默认值的字段必须排在没有默认值的字段后面。** 所以 `Character` 的 `id / identity / personality / education` 在前，`relationships / life_events / state` 在后（`model.py:88-94`）。

### 2.2 类型注解在运行时基本不检查

```python
c = Character(
    id=123,                 # 注解写的是 str，但运行不报错
    identity=Identity(...),
    ...
)
```

Python 不会因为 `id` 是整数就抛异常。类型注解的价值在于：

1. 编辑器和 mypy 能提前发现错误；
2. 读代码的人知道"这里应该放什么"；
3. 配合 `dataclass` 决定字段顺序和默认值。

真正的运行时保护来自构造函数缺参数时的 `TypeError`，以及 `data.py` 里"用关键字参数逐项写清楚"的写法。

### 2.3 `Literal` 只是给类型检查器看的

```python
length: Literal["terse", "normal", "verbose"] = "normal"
```

`Literal` 表示"只允许这几个字面量之一"。但运行时你写 `SpeechStyle(length="短")` 也不会报错。它和普通 `str` 的区别只在静态检查阶段。

本文件只对 `SpeechStyle` 的两个字段用了 `Literal`；`Relationship.type`、`LifeEvent.type` 仍然是普通 `str`（`model.py:68,75`）。这是一个有意的松绑：关系类型和事件类型未来可能扩展，不想让类型检查器频繁报错。

### 2.4 可变默认值陷阱

下面这种写法是错的：

```python
@dataclass
class Bad:
    items: list[str] = []
```

Python 3.11 会直接抛 `ValueError: mutable default <class 'list'> for field items is not allowed`。在老版本里它不报错，但**所有实例共享同一个列表**：

```python
a = Bad(); b = Bad()
a.items.append("x")
print(b.items)     # ['x'] —— b 被污染了
```

正确写法：

```python
items: list[str] = field(default_factory=list)
```

`default_factory=list` 表示"每次创建实例时调用一次 `list()`"，每个实例拿到新列表。

同样的问题也发生在嵌套 dataclass 上：

```python
speech_style: SpeechStyle = SpeechStyle()          # 所有实例共享一个对象
speech_style: SpeechStyle = field(default_factory=SpeechStyle)  # 每个实例一个
```

本文件在 `model.py:57`、`model.py:94` 都用了 `default_factory`，这是正确的。

### 2.5 prompt 前缀缓存

大模型服务通常可以缓存"完全相同的开头"。如果每次请求的 system prompt 前几百个 token 一字不差，服务端可以复用计算结果，降低延迟和费用。

反过来：**只要开头有一个字变了，后面的缓存就全部失效。** 所以 `render_stable_card` 把不常变的内容放前面，`render_dynamic_state` 把心情、位置、目标放后面。

具体缓存策略和计费以服务商文档为准，但"稳定内容在前、变化内容在后"这个工程习惯是通用的。

---

## 3. 代码地图

| 行号 | 内容 | 一句话 |
| --- | --- | --- |
| 1 | 模块 docstring | 组合式、可序列化、为人生模拟预留 |
| 2–4 | import | `dataclass / field / asdict`、`Literal` |
| 6–10 | `VALUE_TAGS` | 价值观词表，末尾有 `other` |
| 12–23 | `RELATION_TYPES` | 关系类型词表 |
| 25–28 | `LIFE_EVENT_TYPES` | 人生事件类型词表 |
| 33–39 | `Identity` | 姓名、年龄、性别、职业、故乡 |
| 41–46 | `SpeechStyle` | 话长、语气、口头习惯 |
| 48–57 | `Personality` | Big Five + 价值观 + 说话风格 |
| 59–63 | `Education` | 学历、学校、领域 |
| 65–70 | `LifeEvent` | 时间、类型、描述、参与者 |
| 72–78 | `Relationship` | 对象、类型、好感、信任、历史 |
| 80–84 | `CharacterState` | 位置、心情、当前目标 |
| 86–94 | `Character` | 把上面全部组合起来 |
| 97–99 | `find_relationship()` | 按 id 找一条关系 |
| 101–108 | `mutual_affinity()` | 双向好感取平均 |
| 110–112 | `to_dict()` | dataclass → 普通 dict |
| 114–130 | `render_stable_card()` | 稳定前缀，给 prompt 用 |
| 132–137 | `render_dynamic_state()` | 会变的状态，放在后面 |

---

## 4. 逐段讲解

### 4.1 第 1–4 行：这个文件想解决什么问题

```python
"""角色数据模型：组合式、可序列化、为未来人生模拟预留扩展点。"""
from __future__ import annotations
from dataclasses import dataclass, field, asdict
from typing import Literal
```

"组合式"是指：`Character` 不是一个大扁平类，而是由 `Identity`、`Personality`、`Education` 等小块拼起来。好处是每块可以单独复用、单独序列化，读的时候也不会面对几十个字段。

"可序列化"是指所有东西都能被 `asdict` 转成 dict。但要注意：**本文件只有"转出去"的 `to_dict`，没有"转回来"的 `from_dict`。** 从 JSON 恢复角色的逻辑目前在仓库里不存在。

`from __future__ import annotations` 让 `list[LifeEvent]`、`Relationship | None` 这类注解延迟求值，兼容较老的 Python，也避免模块导入时解析前向引用。

---

### 4.2 第 6–28 行：三张固定词表

```python
VALUE_TAGS = (
    "family", "faith", "survival", "freedom", "wealth",
    "honor", "curiosity", "community", "craft", "love", "other",
)
```

价值观词表末尾有 `"other"`，作用是**兜底**：当一个人物的价值观无法归入现有分类时，至少还能写 `other`，不用临时改代码。

`RELATION_TYPES`（家庭、社交、浪漫、冲突、权威）和 `LIFE_EVENT_TYPES`（出生、搬家、结婚、死亡……）没有 `other`。模块注释说"固定 + other 兜底"，但严格来说只有 `VALUE_TAGS` 真的留了 `other`。

更重要的是：**这三张表目前没有任何运行时校验。** `Relationship.type` 和 `LifeEvent.type` 的类型是 `str`，你写 `type="好朋友"` 也能构造成功。这三张表现在的实际作用是"文档"：告诉写 `data.py` 的人应该从哪些词里选。

> **删掉它们会怎样？**
> 功能上几乎不会坏——当前仓库里没有别的地方 import 这三个名字。坏的是"约定"：后来的人不知道有哪些合法值，容易写出 `friend`、`Friend`、`好朋友` 三种写法，下游做统计或 prompt 时就会分裂。
>
> **想真正让它们生效怎么办？**
> 在 `data.py` 加载后加一个 `validate_character()`，检查每个 `type` 是否在词表里，不在就抛 `ValueError`。这会牺牲一点灵活性，换来"错误在启动时暴露"。

---

### 4.3 第 33–39 行：`Identity` 全是必填

```python
@dataclass
class Identity:
    name: str
    age: int
    gender: str
    occupation: str
    hometown: str
```

五个字段都没有默认值，所以构造时必须全给。这是合理的：一个没有名字或年龄的角色，在对话里没有意义。

`age` 是整数，不做范围校验；`gender` 是自由字符串（数据里用"男/女"），不是枚举。这样写的好处是简单，坏处是未来做"称呼代词"时只能像 `llm.py:744` 那样判断 `== "女"`，其他值一律当"他"。

> **加一个必填字段会怎样？**
> `data.py` 里四处 `Identity(...)` 全部要补参数，Web 端构造角色的地方也要补。**新增必填字段是破坏性变更。** 新增带默认值的字段则相对安全。

---

### 4.4 第 41–46 行：`SpeechStyle`

```python
@dataclass
class SpeechStyle:
    length: Literal["terse", "normal", "verbose"] = "normal"
    tone: Literal["warm", "neutral", "blunt", "sarcastic"] = "neutral"
    quirks: list[str] = field(default_factory=list)   # 如 ["爱用渔业比喻"]
```

三个字段分别控制"说多长、什么语气、有什么口头习惯"。

`quirks` 不是随便的装饰。`llm.py:576-583` 会把这些字符串拼起来做正则匹配，命中"潮汐/鱼汛""榫卯/木料""光影/颜色"时，离线模板会插入对应的风味句。**所以 quirk 的措辞是有下游依赖的，不只是给人看。**

`length` 会被 `offline_reply` 和 `greeting_line` 直接使用（`llm.py:662-683`、`llm.py:746-756`），决定短句/普通/长句三套模板；`tone` 目前只进入在线 prompt，离线模板不再有 `tone_open` 固定开场白，所以把 `tone` 写成 `"幽默"` 之类的值不会影响离线台词，也不会报错。`life_events[-1]` 则被离线模板用来补一句"最近总想起…"（`llm.py:622-626`）。

> **把 `quirks` 写成 `quirks: list[str] = []` 会怎样？**
> Python 3.11+ 直接 `ValueError`，模块导入失败。这就是为什么这里必须用 `field(default_factory=list)`。

---

### 4.5 第 48–57 行：Big Five 与价值观

```python
@dataclass
class Personality:
    # Big Five，0~1
    extraversion: float = 0.5
    agreeableness: float = 0.5
    conscientiousness: float = 0.5
    openness: float = 0.5
    stability: float = 0.5
    values: list[str] = field(default_factory=list)   # 取自 VALUE_TAGS
    speech_style: SpeechStyle = field(default_factory=SpeechStyle)
```

五个维度都是 0~1 的浮点数，0.5 是中性默认值：

| 字段 | 中文 | 低分表现 | 高分表现 |
| --- | --- | --- | --- |
| `extraversion` | 外向性 | 话少、被动 | 热络、主动搭话 |
| `agreeableness` | 宜人性 | 尖锐、爱挑刺 | 随和、愿意照应人 |
| `conscientiousness` | 尽责性 | 随性、丢三落四 | 严谨、守时 |
| `openness` | 开放性 | 保守、重经验 | 好奇、愿意尝试新事物 |
| `stability` | 情绪稳定性 | 容易焦虑、波动 | 沉着、抗压 |

**注意：代码不做 0~1 的钳制。** 写 `extraversion=1.7` 也能构造，`render_stable_card` 会老老实实输出"外向1.7"。模型看到这种数值可能给出奇怪的反应，但程序不会报错。如果你的数据来自用户输入或随机生成，应该自己 clamp。

`values` 是字符串列表，注释说取自 `VALUE_TAGS`，同样没有校验。`speech_style` 用 `default_factory`，避免所有人共享同一个 `SpeechStyle` 对象。

> **为什么 Big Five 不拆成五个独立 dataclass？**
> 因为它们总是一起出现、一起被读，拆开只会增加层级。组合的粒度应该跟"使用方式"一致，而不是跟"概念"一致。

---

### 4.6 第 59–63 行：`Education`

```python
@dataclass
class Education:
    level: str = ""                    # 如 "高中/大学/自学"
    institutions: list[str] = field(default_factory=list)
    fields: list[str] = field(default_factory=list)
```

`level` 是"学历层次"，`fields` 是"学过的领域/手艺"。阿木的数据是 `level="自学"`、`fields=["木工", "船体修补"]`（`data.py:259-263`），说明这个模型并不强制"学历 = 学校"。

三个字段都有默认值，所以 `Education()` 是合法的空学历。这带来一个渲染边界：`render_stable_card` 会输出"学历：，领域：无。"——中间是空的。当前四位居民都填了 `level`，所以看不到这个问题。

---

### 4.7 第 65–70 行：`LifeEvent`

```python
@dataclass
class LifeEvent:
    time: str                          # 世界内时间，如 "Y3-M5"
    type: str                          # 取自 LIFE_EVENT_TYPES
    description: str
    participants: list[str] = field(default_factory=list)  # 角色 id
```

`time` 是字符串，不是 `date`。格式约定是 `Y<年>-M<月>`，例如 `"Y3-M5"` 表示世界内第 3 年第 5 月。这样做的好处是简单、可读、跨语言；坏处是**不能直接比较大小**：

```python
"Y10-M1" < "Y6-M1"    # True，因为字符串先比 '1' 和 '6'
```

所以代码从不按 `time` 排序，而是**依赖列表本身的顺序**：

- `render_stable_card` 取 `c.life_events[-5:]`（`model.py:129`）；
- `llm.py:487` 取 `life_events[-1]` 当"最近经历"；
- `llm.py:623` 离线模板也取最后一条。

**列表顺序就是时间顺序**，这是一个没有写进类型系统的约定。`data.py` 目前严格按时间从早到晚排列，但没有任何检查。如果你 append 一条 `Y2-M1` 到末尾，"最近经历"就会变成一件更早的事。

`participants` 存的是角色 id，不是名字。同一条事件在不同角色的 `history` 里会各存一份，描述和参与者顺序可能不同（见 4.8）。

---

### 4.8 第 72–78 行：`Relationship` 是"单向视角"

```python
@dataclass
class Relationship:
    target_id: str
    type: str                          # 取自 RELATION_TYPES
    affinity: float = 0.0              # -1.0 ~ 1.0
    trust: float = 0.5                 # 0.0 ~ 1.0
    history: list[LifeEvent] = field(default_factory=list)  # 只追加
```

关键设计：**每个角色只存"我怎么看对方"，不存"对方怎么看我"。** 所以 A→B 和 B→A 是两条独立记录，数值可以不对称。

`data.py` 里就有真实的例子：

| 方向 | affinity | trust |
| --- | ---: | ---: |
| 陈海生 → 林小满（`data.py:62-63`） | 0.62 | 0.74 |
| 林小满 → 陈海生（`data.py:171-172`） | 0.34 | 0.58 |

老渔夫更信任鱼贩，鱼贩对他只是"熟人偏朋友"。这种不对称比"两人关系值"更真实，也让 `mutual_affinity` 有意义。

`affinity` 允许负数（讨厌），`trust` 只允许 0~1。同样没有运行时钳制。

`history` 注释写着"只追加"。这不是 dataclass 能强制的，只是使用约定。当前代码也没有任何"修改历史"的逻辑。

> **为什么不在 `Character` 上放一个全局的关系矩阵？**
> 因为关系是"角色自己的数据"，放在角色里，序列化、复制、删除角色都更简单。代价是双向一致性要自己维护——没有自动生成反向关系。

---

### 4.9 第 80–84 行：`CharacterState` 是"会变的部分"

```python
@dataclass
class CharacterState:
    location: str = ""
    mood: str = "neutral"
    current_goal: str = ""
```

三个字段都是自由文本，不是枚举。`mood="沉静里带一点紧绷"` 这种描述比 `mood="calm"` 更能被模型理解。

它被单独拆出来的原因不是"结构清晰"，而是**它是唯一预期会随时间变化的部分**。`render_stable_card` 刻意不包含它，`render_dynamic_state` 只渲染它。

当前游戏里没有任何代码修改 `state`（`dialogue_engine.py` 不会回写心情）。所以它现在是"静态的初始状态"，但数据结构已经为未来的模拟预留了位置。

> **如果把 `state` 塞进稳定卡会怎样？**
> 每次心情变化，system prompt 前缀就变了，服务端缓存全部失效；而且稳定卡里出现"当前目标"，模型可能把旧目标当成长期设定。这就是 4.12 要讲的拆分理由。

---

### 4.10 第 86–94 行：`Character` 把一切组合起来

```python
@dataclass
class Character:
    id: str
    identity: Identity
    personality: Personality
    education: Education
    relationships: list[Relationship] = field(default_factory=list)
    life_events: list[LifeEvent] = field(default_factory=list)  # 只追加
    state: CharacterState = field(default_factory=CharacterState)
```

`id` 是整个项目的**连接键**：

| 使用方 | 用法 |
| --- | --- |
| `game/world.py:48` | `{character.id: character for character in load_characters()}` |
| `game/world.py:61-62` | 遍历 `tilemap.npc_tiles`，用 id 取角色；取不到就 `KeyError` |
| `game/art.py:292,298` | 用 id 查 `NPC_LOOKS`；查不到退回玩家配色 |
| `data.py` 的 `target_id` / `participants` | 用 id 互相引用 |
| `llm.py` | 用 `character.id` 参与离线台词的"变化因子"（`llm.py:652`） |

所以 **id 不是给人看的标签，而是外键**。改 id 等于改数据库主键：地图站位、美术配色、关系引用会同时失配。

三个必填嵌套对象（identity / personality / education）必须放在默认字段之前，这是 dataclass 的语法要求，不是风格选择。

---

### 4.11 第 97–112 行：三个小工具

```python
def find_relationship(character: Character, target_id: str) -> Relationship | None:
    return next((r for r in character.relationships if r.target_id == target_id), None)

def mutual_affinity(a: Character, b: Character) -> float:
    """双向平均好感，用于判断两人整体关系温度。"""
    ab = find_relationship(a, b.id)
    ba = find_relationship(b, a.id)
    vals = [r.affinity for r in (ab, ba) if r is not None]
    return sum(vals) / len(vals) if vals else 0.0

def to_dict(character: Character) -> dict:
    return asdict(character)
```

`find_relationship` 是线性扫描。四个角色、每人三条关系，性能完全不是问题；等角色上百个再考虑建索引。

`mutual_affinity` 的细节在下一节拆。这里只说设计意图：给"两人整体关系温度"一个单一数字，方便未来做 NPC 互相打招呼、站得更近、语气更熟等逻辑。

`to_dict` 是 `asdict` 的薄封装。它在当前仓库里**没有调用方**，是给 Web 版/导出脚本预留的接口。多这一层封装的意义是：以后想改成"只导出部分字段"或"加版本号"，只需要改这个函数，不用改所有调用点。

---

### 4.12 第 114–137 行：为什么要拆成两张卡

```python
def render_stable_card(c: Character) -> str:
    """稳定前缀：用于 prompt 最前面，命中缓存。不含随时间变化的 state。"""
    ...
def render_dynamic_state(c: Character) -> str:
    """变化部分：放在稳定前缀之后，不破坏缓存。"""
```

稳定卡包含：

- 姓名、年龄、性别、职业、故乡；
- Big Five 数值、价值观；
- 说话风格（长度/语气/口头习惯）；
- 学历、领域；
- 最近 5 条人生经历。

动态卡只包含：

- 位置、心情、当前目标。

`llm.py:456` 和 `llm.py:527-530` 把它们放进两条 system 消息：

```python
stable_card = render_stable_card(character)
...
messages = [
    {"role": "system", "content": stable_card},
    {"role": "system", "content": "\n".join(dynamic_lines)},
]
```

这样同一角色在"心情没变"的多次请求里，第一条消息逐字相同，服务端可以复用前缀缓存。

但这里有一个**值得警惕的矛盾**：稳定卡里的"最近 5 条人生经历"并不是真正稳定的。只要 `life_events` 追加一条，`[-5:]` 的窗口就变了，稳定前缀立刻失效。当前 `data.py` 是静态内容，所以没问题；一旦你实现"人生模拟"并动态追加事件，缓存就会频繁 miss。

> **更稳的做法（重构思路）：**
> 把 `life_events` 从稳定卡移到动态卡，稳定卡只保留"出生地、性格、学历"这类真正不变的内容；或者稳定卡只放**第一条**（出生）事件。代价是模型每次都要在动态部分读经历，但这本来也是"最近经历"，放在后面更符合语义。
>
> 另一个观察：**关系数据完全没有进入 prompt。** `relationships` 和 `mutual_affinity` 目前没有任何调用方。NPC 不知道"你是熟人还是陌生人"，语气不会因为好感变化。想让关系生效，需要在动态卡里加一行"你对玩家的看法"，而不是塞进稳定卡。

还有两个格式化细节：

- Big Five 用 `:.1f` 输出一位小数。改成两位小数会让所有角色的稳定卡都变，第一次请求必然 miss。
- 空值兜底：`values` 为空输出"无"，`quirks` 为空输出"无特殊习惯"，`life_events` 为空输出"无"。但 `location` / `mood` 为空时，动态卡会出现"位置：；心情：；"，没有兜底。

---

## 5. 关键函数逐个拆

### `find_relationship(character: Character, target_id: str) -> Relationship | None`

| 项目 | 说明 |
| --- | --- |
| **参数** | 一个角色；要查找的目标 id |
| **返回** | 第一条 `target_id` 匹配的 `Relationship`，没有则 `None` |
| **复杂度** | O(n)，n 是关系条数 |
| **副作用** | 无 |
| **边界** | 如果同一目标有重复条目，只返回第一条；不会合并，也不会报错 |
| **边界** | 不会检查 `target_id` 是否真实存在，只做字符串比较 |

### `mutual_affinity(a: Character, b: Character) -> float`

| 项目 | 说明 |
| --- | --- |
| **参数** | 两个角色对象 |
| **返回** | 双向好感的算术平均 |
| **副作用** | 无 |
| **边界 1** | 两边都有记录 → 两个值的平均 |
| **边界 2** | 只有一边有记录 → 直接返回那一个值（不是除以 2） |
| **边界 3** | 两边都没有 → `0.0` |

边界 2 和 3 值得多想一步：`0.0` 既可能表示"中立"，也可能表示"没有任何关系数据"，调用方无法区分。如果未来用这个值决定 NPC 态度，可能需要返回 `None` 或额外返回"样本数"。

用数据算一个具体例子：陈海生→林小满 `0.62`，林小满→陈海生 `0.34`，`mutual_affinity` 返回 `0.48`。

### `to_dict(character: Character) -> dict`

| 项目 | 说明 |
| --- | --- |
| **参数** | 一个 `Character` |
| **返回** | 嵌套的普通 `dict` / `list` / 基本类型 |
| **副作用** | 无；`asdict` 会递归复制，返回的是新结构，改它不会影响原对象 |
| **边界** | 日期、枚举、自定义类不会自动变成字符串；本模型全是基本类型和 dataclass，所以安全 |
| **边界** | 没有对应的 `from_dict`；`to_dict` 是单向的 |

`asdict` 的递归特性意味着 `relationships[].history[]` 也会被展开成 dict。导出体积会随历史增长，如果以后要存数据库，可能想只导出摘要。

### `render_stable_card(c: Character) -> str`

| 项目 | 说明 |
| --- | --- |
| **参数** | 一个角色 |
| **返回** | 多行字符串，5 行左右，无末尾换行 |
| **读取字段** | `identity.*`、`personality.*`、`speech_style.*`、`education.*`、`life_events[-5:]` |
| **副作用** | 无 |
| **边界** | `values` 为空 → "无"；`quirks` 为空 → "无特殊习惯"；`life_events` 为空 → "无" |
| **边界** | `life_events` 不足 5 条时，`[-5:]` 返回全部，不会报错 |
| **边界** | 不包含 `state`、`relationships`、`id` |

注意"不包含 id"：模型看到的是"陈海生"，不是 `chen_haisheng`。这通常是对的——id 是程序用的，名字是给对话用的。

### `render_dynamic_state(c: Character) -> str`

| 项目 | 说明 |
| --- | --- |
| **参数** | 一个角色 |
| **返回** | 一行字符串，形如 `[当前状态] 位置：…；心情：…；当前目标：…。` |
| **读取字段** | `state.location / mood / current_goal` |
| **副作用** | 无 |
| **边界** | `current_goal` 为空 → "无"；`location` / `mood` 为空 → 输出空白，不报错 |
| **边界** | 无末尾换行；调用方 `llm.py:491` 会把它放进列表再用 `"\n".join` 拼接 |

---

## 6. 和其他文件怎么配合

| 方向 | 文件 | 约定 |
| --- | --- | --- |
| 我被构造 | `data.py:15-24` | 四位居民用关键字参数逐字段构造 |
| 我被使用 | `game/world.py:48,61` | `id -> Character` 字典；id 必须与 `tilemap.npc_tiles` 一致 |
| 我被使用 | `llm.py:58-59,456,493,527-530` | 稳定卡 + 动态卡拼 prompt |
| 我被读取 | `llm.py:487,622-626` | `life_events[-1]` 当作"最近经历" |
| 我被读取 | `llm.py:577,620-629` | 离线模板读取 quirks / speech_style / mood / goal |
| 我被使用 | `tests/test_dialogue.py:26,36-38` | `load_characters()[0]` 当作陈海生 |
| 我不被使用 | `dialogue_engine.py` | 只保存对话事件，不序列化角色 |
| 我不被使用 | `game/art.py` / `tilemap.py` | 只用字符串 id，不 import 本模块 |

接口约定可以总结成三句话：

1. **字段名是公开 API。** `identity.name`、`personality.speech_style.quirks`、`state.mood`、`life_events[-1].description` 都被 `llm.py` 直接点号访问；改名会立刻 `AttributeError`。
2. **id 是外键。** 它要和 `game/tilemap.py:184-189` 的 `npc_tiles`、`game/art.py:63-108` 的 `NPC_LOOKS`、`data.py` 里的 `target_id` / `participants` 全部对齐。
3. **新增带默认值的字段是兼容的；新增必填字段、删除字段、改字段名是破坏性的。** Web 版和旧导出脚本按字段名读 JSON，改名字它们不会自动跟着变。

> 一个容易说错的点：本仓库的 `logs/dialogue.jsonl` 存的是**对话事件**（speaker/text/time），不是 `Character` 的 JSON。所以改字段名不会让旧日志读不出来；会坏的是 `to_dict` 的消费者（Web/导出），以及 `llm.py` 的字段访问。

---

## 7. 怎么调试这个文件

| 想看什么 | 怎么做 |
| --- | --- |
| 一个角色的完整数据 | `python -c "from data import load_characters; from characters.model import to_dict; from pprint import pprint; pprint(to_dict(load_characters()[0]))"` |
| 稳定卡长什么样 | `python -c "from data import load_characters; from characters.model import render_stable_card; print(render_stable_card(load_characters()[0]))"` |
| 动态卡长什么样 | 同理换成 `render_dynamic_state` |
| 两次加载是否互相独立 | `a=load_characters(); b=load_characters(); print(a[0].relationships[0] is b[0].relationships[0])`，应为 `False` |
| 词表有没有被违反 | 自己写一段脚本，遍历 `values` / `type` / `participants` 做集合检查 |
| prompt 实际长什么样 | `python -c "from data import load_characters; from llm import build_messages; print(build_messages(load_characters()[0], []))"` |
| 数据缺字段 | 构造时会直接 `TypeError: __init__() missing ...`，看报错里的字段名 |

小技巧：`dataclass` 自动生成的 `__repr__` 在交互式环境里很好用。直接 `print(load_characters()[0])` 就能看到嵌套结构，比手写打印每个字段快。

---

## 8. 动手改一改

### 练习 1（简单）：给 `SpeechStyle` 加一个"口头禅"字段

在 `model.py:46` 后面加：

```python
    catchphrase: str = ""             # 如 "潮水不等人"
```

因为给了默认值，`data.py` 现有四处构造不用改，程序仍能启动。但你会发现：**角色卡里看不到它，离线台词也不会用它。** 这正是本节要你体会的"数据 ≠ 行为"。

想让它真正生效，至少要改两处：

```python
# characters/model.py 的 render_stable_card 里补一句
f"口头禅：{p.speech_style.catchphrase or '无'}。\n"

# llm.py 的 offline_reply 里按需读取
catchphrase = character.personality.speech_style.catchphrase
```

思考：这句加进稳定卡后，所有角色的缓存前缀都会变一次。这是可接受的（一次性），但如果口头禅会随剧情变化，就应该放进动态卡。

### 练习 2（中等）：让三张词表真正生效

新增一个校验函数，放在 `model.py` 末尾：

```python
def validate_character(c: Character) -> None:
    """在数据进入游戏前，把明显的拼写错误挡下来。"""
    for value in c.personality.values:
        if value not in VALUE_TAGS:
            raise ValueError(f"{c.id}: 未知价值观 {value!r}")
    for rel in c.relationships:
        if rel.type not in RELATION_TYPES:
            raise ValueError(f"{c.id}: 未知关系类型 {rel.type!r}")
    for event in c.life_events:
        if event.type not in LIFE_EVENT_TYPES:
            raise ValueError(f"{c.id}: 未知事件类型 {event.type!r}")
```

然后在 `data.load_characters()` 返回前逐个调用，或者在 `world.py` 构造角色后调用。运行现有数据，应该全部通过。

接着故意把一个 `type="friend"` 改成 `"好朋友"`，确认启动时立刻报错，而不是等 UI 显示时才觉得奇怪。

### 练习 3（进阶）：让稳定卡真正"稳定"

当前 `render_stable_card` 包含 `life_events[-5:]`，事件一追加，前缀就变。试着把它移到动态卡：

```python
def render_stable_card(c: Character) -> str:
    ...
    # 删掉这一行
    # f"重要经历：" + ("；".join(e.description for e in c.life_events[-5:]) or "无")

def render_dynamic_state(c: Character) -> str:
    recent = "；".join(e.description for e in c.life_events[-5:]) or "无"
    return (
        f"[当前状态] 位置：{c.state.location}；心情：{c.state.mood}；"
        f"当前目标：{c.state.current_goal or '无'}。\n"
        f"[最近经历] {recent}"
    )
```

然后用 `build_messages` 生成两次 prompt，手动追加一条 `life_events`，观察第一条 system 消息是否保持不变。

思考：`llm.py:494` 已经把"最近一条经历"放进动态部分了，这和稳定卡里的"最近五条"有重复。重构时应该决定"经历到底归哪边"，而不是两边都放。

---

## 9. 自测题

**Q1.** 为什么 `quirks: list[str] = []` 不行，而 `field(default_factory=list)` 可以？

<details>
<summary>答案</summary>

`[]` 在类定义时只求值一次，会被所有实例共享；Python 3.11+ 直接禁止 dataclass 使用可变默认值并抛 `ValueError`。`default_factory=list` 会在每次创建实例时调用 `list()`，每个实例得到独立列表。

</details>

**Q2.** `mutual_affinity(a, b)` 在只有 A→B 一条关系时返回什么？这个结果有什么歧义？

<details>
<summary>答案</summary>

返回 A→B 的 `affinity` 本身，因为代码只对"存在的记录"求平均，不会把缺失的一边当 0 再除以 2。歧义在于：如果两边都没有记录，也返回 `0.0`，调用方无法区分"中立"和"没有数据"。

</details>

**Q3.** 为什么 `render_stable_card` 不包含 `state`，却包含了 `life_events[-5:]`？后者真的稳定吗？

<details>
<summary>答案</summary>

不包含 `state` 是因为位置/心情/目标预期会频繁变化，放进前缀会破坏服务端缓存。`life_events[-5:]` 在静态数据下是稳定的，但一旦运行时追加事件，窗口内容就变，前缀缓存失效——所以它并不是真正稳定的字段，这是一个可重构点。

</details>

**Q4.** 把 `Character.id` 从 `"chen_haisheng"` 改成 `"chen"`，会坏掉哪些地方？

<details>
<summary>答案</summary>

`game/tilemap.py:184-189` 的 `npc_tiles` 仍然用旧 id，`game/world.py:62` 取角色时 `KeyError`，游戏启动失败；`game/art.py:63-108` 的 `NPC_LOOKS` 查不到，角色会退回玩家配色；`data.py` 里所有 `target_id` / `participants` 引用失配，关系和事件指向不存在的角色。旧导出 JSON 里的 id 也对不上。

</details>

**Q5.** 如果只想让 NPC 的台词受"和玩家的好感"影响，应该改稳定卡还是动态卡？为什么？

<details>
<summary>答案</summary>

动态卡。好感会随对话变化，放进稳定卡会让前缀频繁失效；而且"当前对玩家的态度"本来就是会变的状态。稳定卡应只放性格、价值观、学历这类长期不变的内容。还需要注意：当前 `relationships` 完全没有进入 prompt，得先决定"玩家"在关系数据里怎么表示。

</details>

---

## 10. 一页速查

```text
model.py = 数据契约，不产生具体人物

结构：
  Character
    ├─ id: str                     ← 外键：tilemap / art / 关系 / 日志
    ├─ identity: Identity          必填
    ├─ personality: Personality    必填
    │    ├─ Big Five 0~1（默认 0.5，不钳制）
    │    ├─ values: list[str]      取自 VALUE_TAGS（含 other）
    │    └─ speech_style: SpeechStyle
    ├─ education: Education        必填（字段都有默认值）
    ├─ relationships: list[Relationship]  单向视角，可不对称
    ├─ life_events: list[LifeEvent]       顺序即时间，只追加
    └─ state: CharacterState       会变，放动态卡

范围：
  affinity -1~1，trust 0~1，Big Five 0~1
  都不做运行时校验

坑：
  list 默认值必须用 field(default_factory=list)
  嵌套 dataclass 默认值也必须用 default_factory
  三张词表目前只是文档，不校验
  life_events[-5:] 会随追加而变，不算真正稳定
  id 改名 = 地图/美术/关系一起坏

函数：
  find_relationship(c, target_id) -> Relationship | None
  mutual_affinity(a, b) -> 双向平均；缺一边就取那一边；都没有 = 0.0
  to_dict(c) -> asdict 深拷贝；本仓库暂无调用方
  render_stable_card(c) -> 身份/性格/风格/学历/最近5条经历
  render_dynamic_state(c) -> 位置/心情/目标

prompt 约定：
  稳定内容在前（缓存），变化内容在后
  改格式化（如 .1f -> .2f）会让缓存失效一次
```

下一篇：[`data.py`](04-data.md)——把四位居民真正写出来，看看性格数值如何变成具体的人。
