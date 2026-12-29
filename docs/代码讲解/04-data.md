# `data.py`：四位居民的具体设定

> 文件位置：`data.py` · 429 行 · 难度：★☆☆☆☆
>
> 前置阅读：[`03-characters-model.md`](03-characters-model.md)——先知道 `Character` 有哪些字段。
>
> 读完后你应该能回答：
> - 陈海生的"话少、直"具体落在哪几个字段上？
> - 为什么 `load_characters()` 每次都要重新构造角色，而不是返回一个全局列表？
> - 为什么人物小传要写"雨天赊了一筐鲱鱼"，而不是"两人关系很好"？
> - 想加第五位居民，除了 `data.py` 还要动哪里？漏掉哪一步会静默失败？

---

## 0. 一句话定位

**`data.py` 是纯内容层：用 `characters.model` 的 dataclass，把四位居民的姓名、性格、说话方式、学历、关系、人生经历和当前状态写成具体数据。它不 import pygame，不画图，不走路，也不发网络请求。**

这个文件里没有算法。它的价值在于**内容的质量和一致性**：数值是否真的像那个人，事件是否具体到能让模型接得住，id 是否能和地图、美术对上。

删掉它，游戏会失去所有角色：`game/world.py:20` 的 import 直接失败。它不是"示例数据"，而是这个游戏的全部叙事素材。

---

## 1. 它在整个游戏里的位置

```
                     data.py
        ┌────────────────────────────────┐
        │ _chen_haisheng() -> Character  │
        │ _lin_xiaoman()   -> Character  │
        │ _amu()           -> Character  │
        │ _su_yao()        -> Character  │
        │ load_characters() -> list      │
        └───────────────┬────────────────┘
                        │ 每次调用都新建对象
                        ▼
                 game/world.py
        characters = {id: Character}
                        │
        ┌───────────────┼────────────────┐
        ▼               ▼                ▼
  tilemap.npc_tiles  art.NPC_LOOKS   dialogue_engine / llm
   （站位/建筑）      （配色，按 id）   （prompt / 离线台词）
        │               │                │
        ▼               ▼                ▼
     像素里的 NPC    屏幕上的样子      说出来的话
```

注意：`data.py` 和 `tilemap.py`、`art.py` **没有 import 关系**。它们靠字符串 id 在运行时对上。这种"弱耦合"很灵活，但错误也更隐蔽：id 写错时，一边是 `KeyError`，另一边可能只是"长得像玩家"。

---

## 2. 读之前必须懂的 5 个概念

### 2.1 内容层与代码层分离

这个项目把"人是谁"和"人怎么动"分开：

- `data.py` 只回答"陈海生 58 岁、话少、信潮汐"；
- `game/sprites.py` 只回答"角色怎么按 WASD 移动"；
- `llm.py` 只回答"怎么把设定变成一句台词"。

好处是：改人物不需要碰游戏逻辑，改移动不需要碰文案。坏处是：**字段和下游用法之间没有编译器保护**，只能靠约定和测试。

### 2.2 工厂函数与"每次都是新对象"

`_chen_haisheng()` 不是常量，而是一个**工厂函数**：每调用一次，就构造并返回一个新的 `Character`。

```python
def load_characters() -> list[Character]:
    return [
        _chen_haisheng(),
        _lin_xiaoman(),
        _amu(),
        _su_yao(),
    ]
```

Python 的模块只会执行一次，如果这里写的是模块级 `CHARACTERS = [...]`，那么整个进程里所有调用方共享同一批对象。工厂函数则保证每次拿到干净的副本。

### 2.3 Big Five 怎么读

五个 0~1 的浮点数不是"评分越高越好"，而是**性格倾向**：

- 外向性高 = 爱说话；低 = 安静。
- 宜人性高 = 好相处；低 = 尖锐、爱挑刺。
- 尽责性高 = 严谨、守承诺；低 = 随性。
- 开放性高 = 好奇、愿意尝试；低 = 保守、重经验。
- 稳定性高 = 沉着；低 = 情绪波动大。

读数值时要看**相对高低**，不要纠结 0.56 和 0.6 的差别。数据里真正有表达力的是"陈海生外向 0.32 / 苏遥开放 0.92"这种对比。

### 2.4 世界内时间 `Y0-M1`

`LifeEvent.time` 是字符串，格式 `Y<年>-M<月>`，例如 `"Y6-M3"`。它没有对应的 `datetime`，也没有被任何代码解析成数字。

这带来两个后果：

1. **列表顺序就是时间顺序**。`llm.py:487` 取 `life_events[-1]` 当"最近经历"，不会去比较 `time` 的大小。
2. **字符串排序不可靠**。`"Y10-M1" < "Y6-M1"` 为 `True`，因为逐字符比较时 `'1' < '6'`。所以千万不要用 `sorted(events, key=lambda e: e.time)`。

### 2.5 关系是双向存储、可以不对称

每个角色都有自己的 `relationships` 列表，只记录"我怎么看别人"。A→B 和 B→A 是两条独立记录，`affinity` 和 `trust` 可以不同。

这不是 bug，而是设计：老渔夫可能很信任鱼贩，鱼贩对他只是熟人。`mutual_affinity()` 会把两边平均，得到"整体温度"。

---

## 3. 代码地图

| 行号 | 内容 | 一句话 |
| --- | --- | --- |
| 1–11 | 模块 docstring | 内容层说明 + 加第五位居民的三步 |
| 13–24 | import | 只 import `characters.model`，没有 pygame |
| 27–135 | `_chen_haisheng()` | 陈海生：老渔夫，58 岁 |
| 138–232 | `_lin_xiaoman()` | 林小满：鱼贩，29 岁 |
| 235–324 | `_amu()` | 阿木：修船匠，34 岁 |
| 327–418 | `_su_yao()` | 苏遥：外来画家，26 岁 |
| 421–429 | `load_characters()` | 返回四个全新对象 |

每个角色函数内部的结构都一样：

```
def _xxx() -> Character:
    return Character(
        id=...,
        identity=Identity(...),
        personality=Personality(...),
        education=Education(...),
        relationships=[Relationship(...), ...],
        life_events=[LifeEvent(...), ...],
        state=CharacterState(...),
    )
```

---

## 4. 逐段讲解

### 4.1 第 1–24 行：为什么这里不 import pygame

```python
"""渔夫小镇的四位居民。

这里是"内容层"：只负责把人物设定写出来，不关心怎么画、怎么走、怎么说话。
所有字段都用 `characters.model` 里的 dataclass 构造。字段类型是标注，
不会自动验证传入值；应结合静态类型检查或显式校验检查数据。

想加第五位居民？
1. 仿照下面的函数写一个 `_你的角色()`；
2. 在 `load_characters()` 的列表里加进去；
3. 到 `game/tilemap.py` 给他安排一个住处和出生点。
"""
from __future__ import annotations

from characters.model import (
    Character,
    CharacterState,
    Education,
    Identity,
    LifeEvent,
    Personality,
    Relationship,
    SpeechStyle,
)
```

注意 docstring 第 4–5 行特别强调：**类型只是标注，dataclass 不会自动验证传入值**（和 03 篇 2.2 节一致）。真正的保护来自静态类型检查和显式校验，而不是指望构造时自动报错。

只 import 数据模型，不 import pygame，意味着：

- 这个文件可以在没有显示器、没有 SDL 的环境里被测试；
- 它不会被窗口初始化顺序影响；
- 你可以单独把它导出给 Web 版或写作文本工具。

docstring 第 7–10 行已经把"加第五位居民"的三步写清楚了。**好的模块 docstring 会把最常做的扩展操作放在最前面**，这一篇的第 4.8 节会把那三步展开。

第 15–24 行逐个 import 具体类，而不是 `from characters import model` 再 `model.Character`。两种写法都可以，前者在构造时更短、更接近"声明式"。

---

### 4.2 第 27–135 行：陈海生——数值如何变成"老渔夫"

先看身份：

```python
id="chen_haisheng",
identity=Identity(
    name="陈海生",
    age=58,
    gender="男",
    occupation="老渔夫",
    hometown="渔夫镇",
),
```

再看性格（`data.py:40-52`）：

| 字段 | 值 | 读法 |
| --- | ---: | --- |
| `extraversion` | 0.32 | 明显偏低：不爱主动说话 |
| `agreeableness` | 0.56 | 中等：不刻薄，但也不热络 |
| `conscientiousness` | 0.82 | 高：守时、细致、对船负责 |
| `openness` | 0.38 | 偏低：信经验，不信新花样 |
| `stability` | 0.74 | 高：风暴里也能稳住 |

这五个数合起来，就是"话少、可靠、传统、沉得住气"的老渔夫。注意它们不是随便填的：如果 `extraversion=0.9`，后面 `speech_style.length="terse"` 就会显得自相矛盾——一个极外向的人不应该永远只说半句。

说话风格（`data.py:47-51`）：

```python
speech_style=SpeechStyle(
    length="terse",
    tone="blunt",
    quirks=["爱用潮汐和鱼汛打比方", "开口前习惯先哼一声"],
),
```

这三项都有下游用途：

- `length="terse"` 让离线模板和问候语选短句（`llm.py:662-668`、`llm.py:746-748`）；
- `tone="blunt"` 会写进在线角色卡（`characters/model.py` 的稳定卡），但离线模板已不再用固定语气开场白，所以它不改变离线台词；
- `quirks` 里的"潮汐/鱼汛"会被 `llm.py:567-573` 的正则命中，插入"潮水有涨有落，话也一样，急不得。"

注意 `_quirk_flavor` 是**按顺序找第一个命中就返回**（`llm.py:580-582`）。陈海生的两个 quirk 里，"潮汐/鱼汛"排在"哼"前面，所以实际只会用潮汐那句；"哼"那条正则要等到前面的都不命中才会轮到。这是内容顺序影响行为的一个小例子。

所以 quirk 不是文学装饰，而是**离线对话的检索键**。

价值观与学历：

```python
values=["survival", "craft", "family"],
education=Education(
    level="小学",
    institutions=[],
    fields=["近海捕捞", "看天识潮"],
),
```

`survival` 对应"靠海吃饭"，`craft` 对应"一辈子修船打鱼"，`family` 对应"父亲、妻子、女儿"这条线。学历只到小学，但 `fields` 里是真正的手艺——这比"学历低所以什么都不懂"更准确。

关系（`data.py:58-93`）：

| 对象 | 类型 | affinity | trust | 说明 |
| --- | --- | ---: | ---: | --- |
| 林小满 | friend | 0.62 | 0.74 | 赊过一筐鲱鱼，信任较高 |
| 阿木 | neighbor | 0.38 | 0.62 | 请对方补过船板，关系一般但可靠 |
| 苏遥 | acquaintance | 0.08 | 0.35 | 只是认识，信任低 |

注意陈海生→林小满 `0.62`，而林小满→陈海生只有 `0.34`（`data.py:171`）。这不是抄错，是**不对称的关系**：老渔夫更看重这份交情。

人生经历（`data.py:94-129`）按时间排列：

| 时间 | 类型 | 事件 |
| --- | --- | --- |
| Y0-M1 | born | 出生在渔夫镇的老船屋 |
| Y2-M7 | job_change | 第一次独自出海，在大雾里摸回港口 |
| Y3-M5 | death | 父亲在风暴里失踪，只找回一只旧船桨 |
| Y3-M9 | married | 和林秀兰成家 |
| Y4-M2 | child_born | 女儿陈汐出生 |
| Y6-M4 | job_change | 修好父亲的旧船，取名"归潮" |

这些事件不是"背景设定"那么简单。`llm.py:487-490` 会把最后一条直接写进 prompt 的"[最近经历]"，离线模板也会把它嵌进台词（`llm.py:622-626`）。所以最后一条必须是"现在正在发生的事"，而不是随便一条。

当前状态（`data.py:130-134`）：

```python
state=CharacterState(
    location="旧码头",
    mood="沉静里带一点紧绷",
    current_goal="赶在涨潮前检查‘归潮’号的缆绳",
),
```

`location` 只是 prompt 里的文字，**不决定角色站在哪里**——真正的位置在 `tilemap.npc_tiles`。`mood` 和 `current_goal` 会进入动态卡和离线台词（`llm.py:621-628`），所以它们要写成"可以说出口的状态"，而不是抽象标签。

---

### 4.3 第 138–232 行：林小满——高外向的鱼贩

| 字段 | 值 | 读法 |
| --- | ---: | --- |
| `extraversion` | 0.86 | 很高：主动招呼、爱聊 |
| `agreeableness` | 0.64 | 偏高：愿意照应人，但会算账 |
| `conscientiousness` | 0.70 | 偏高：记账清楚 |
| `openness` | 0.46 | 中等偏低：务实 |
| `stability` | 0.58 | 中等：忙碌时情绪起伏 |

说话风格是 `normal / warm`，quirks 是"说话像吆喝，句尾常带‘哎——’""算账时喜欢掰手指"。这两条分别会被离线模板的"吆喝|掰手指"正则命中（`llm.py:569`），所以她的台词会带一点市井气。

价值观 `wealth / community / family`：先谋生，再照应街坊，最后是家。学历是高中，学校写了"青沙湾中学"，`fields` 是"集市买卖 / 记账"——**学历和谋生技能是两件事**，这个字段设计允许她"读过高中，但真正会的是做买卖"。

关系上，她对陈海生是 `friend / 0.34 / 0.58`，明显低于陈海生对她的 `0.62 / 0.74`。对阿木是 `colleague / 0.52 / 0.66`，因为阿木给她钉过招牌。对苏遥是 `neighbor / 0.24 / 0.42`，只是街坊。

她的人生经历只有四条，但最后两条都在 Y6：

- `Y6-M2` 盘下码头边的旧鱼摊；
- `Y6-M5` 和压价的鱼贩吵了一架。

最后一条是"fought"，正好能解释她当前 `mood="忙碌又兴奋"`、`current_goal="把今天最后一筐鲱鱼卖完，再给自己留一条"`。**事件、心情、目标三者要对得上**，否则模型会精神分裂。

---

### 4.4 第 235–324 行：阿木——尽责性最高的手艺人

| 字段 | 值 | 读法 |
| --- | ---: | --- |
| `extraversion` | 0.40 | 偏低：不主动闲聊 |
| `agreeableness` | 0.60 | 中等偏上：好说话 |
| `conscientiousness` | 0.88 | 最高：活细、守规矩 |
| `openness` | 0.44 | 中等偏低：信手艺，不追新 |
| `stability` | 0.78 | 高：沉得住 |

`length="normal" / tone="neutral"`，唯一的 quirk 是"三句话不离榫卯和木料"。离线模板会命中"榫卯|木料"，给出"话跟榫头一样，卡准了才牢。"（`llm.py:570`）。

价值观 `craft / honor / community`：手艺、信誉、街坊。学历写"自学"，`institutions=[]`，`fields=["木工", "船体修补"]`——这是四个人里唯一没有学校的，但没人会觉得他"没文化"，因为 `fields` 说明了他会什么。

关系上，他对陈海生 `neighbor / 0.56 / 0.70`，对林小满 `colleague / 0.48 / 0.60`，对苏遥 `friend / 0.30 / 0.48`。注意陈海生→阿木只有 `0.38`，阿木→陈海生是 `0.56`：**阿木更看重这段邻里关系**。

人生经历的最后一条是 `Y6-M3` "师父病重，把修船棚的钥匙交到他手里"。这条事件同时解释了他的职业、住所（修船棚）和当前目标（给"归潮"号换船板）。**好的背景故事会同时支撑多个字段**，而不是各写各的。

---

### 4.5 第 327–418 行：苏遥——开放性与不稳定性都拉满

| 字段 | 值 | 读法 |
| --- | ---: | --- |
| `extraversion` | 0.58 | 中等：看心情说话 |
| `agreeableness` | 0.42 | 最低：有点扎人 |
| `conscientiousness` | 0.52 | 中等：不算邋遢，也不严谨 |
| `openness` | 0.92 | 最高：好奇、愿意打破常规 |
| `stability` | 0.40 | 最低：情绪起伏大 |

`length="verbose" / tone="sarcastic"`，quirks 是"喜欢把人和光影、颜色作比较""说完正事会突然走神看海"。前者命中离线模板的"光影|颜色"（`llm.py:571`），后者不会被正则命中，但它会通过 `render_stable_card` 进入在线 prompt，让模型知道这个人的说话习惯。

价值观 `freedom / curiosity / love`：自由、好奇、爱。学历是四个人里最高的：大学，省城美术学院，油画/风景写生。

关系上，她对陈海生 `acquaintance / 0.18 / 0.38`（想画船被挡回来），对林小满 `friend / 0.50 / 0.58`（用速写换鱼），对阿木 `friend / 0.36 / 0.50`。而林小满→苏遥只有 `0.24 / 0.42`——又是一个不对称。

人生经历：

- `Y0-M11` 出生在省城；
- `Y6-M1` 和画廊解约后搬到渔夫镇；
- `Y6-M2` 把画室钥匙寄回城里，决定住满一个冬天。

最后一条 `separated` 和当前 `mood="好奇，也有点没着落"`、`current_goal="画下退潮后码头真正的颜色"` 是一致的：她刚切断退路，正在用画画给自己找落脚点。

---

### 4.6 为什么小传要写具体事件，而不是形容词

对比两种写法：

```
坏：陈海生和林小满关系很好。
好：雨天赊给林小满一筐鲱鱼，两人从此熟络。
```

第二种写法多了四个可被模型使用的信息：**天气（雨天）、动作（赊）、物品（一筐鲱鱼）、因果（从此熟络）**。当模型要生成一句台词时，它可以把"鲱鱼""雨天""赊账"这些具体名词自然地嵌进去，而不是只能说"我们关系不错"。

更实际的原因是：**这个项目没有长期记忆数据库。** 角色的"过去"就是这些字符串。`render_stable_card` 把最近 5 条经历原样拼进 prompt（`model.py:129`），离线模板则把最后一条嵌进句子（`llm.py:622-626`）。你写得越具体，模型和模板能复用的素材就越多。

具体写法有三个小技巧：

1. **带专有名词**：船名"归潮"、地名"青沙湾"、人名"林秀兰"。这些词会让世界显得连续。
2. **带因果**：不只写"父亲去世"，而写"父亲在风暴里失踪，只找回一只旧船桨"——后者能解释他为什么珍惜船。
3. **带未完成的事**：当前目标要和最近事件咬合。"修好船"之后自然接"检查缆绳"。

反过来，形容词不是不能写，而是**应该由事件推出来**。你写 `stability=0.74`，读者自然知道"沉得住"；不需要在描述里再写"他是一个非常沉着冷静的人"。

---

### 4.7 第 421–429 行：为什么每次都要重新构造

```python
def load_characters() -> list[Character]:
    """返回一组全新的预设角色，避免调用方之间共享可变状态。"""
    return [
        _chen_haisheng(),
        _lin_xiaoman(),
        _amu(),
        _su_yao(),
    ]
```

`Character` 里有多个可变容器：`relationships`、`life_events`、`state`（`CharacterState` 本身也是可变对象）。如果模块级只构造一次：

```python
# 反例，不要这样写
CHARACTERS = [_chen_haisheng(), ...]
```

那么：

- `tests/test_dialogue.py` 和 `game/world.py` 会共享同一批对象；
- 将来任何"对话后改变心情/追加事件"的逻辑，都会污染其他测试或下一次加载；
- 两个测试类的执行顺序会开始影响结果，出现"单独跑通过、一起跑失败"。

现在的写法每次只构造 4 个对象，成本可以忽略，却把"状态隔离"这件事做对了。**这是用一点点性能换可测试性，非常划算。**

> **一个容易误会的点：** 每次调用返回的是新对象，所以 `load_characters()[0] is load_characters()[0]` 为 `False`，但字段值相等。测试里不要用 `is` 比较角色。

---

### 4.8 加第五位居民的完整三步

模块 docstring 已经写了三步（第 7–10 行），这里展开成可执行的版本。

#### 第一步：在 `data.py` 写一个工厂函数

以"周屿，杂货铺老板"为例，放在 `_su_yao()` 后面、`load_characters()` 前面：

```python
def _zhou_yu() -> Character:
    """周屿：杂货铺老板。记性好，爱打听，但不传闲话。"""
    return Character(
        id="zhou_yu",
        identity=Identity(
            name="周屿",
            age=41,
            gender="男",
            occupation="杂货铺老板",
            hometown="渔夫镇",
        ),
        personality=Personality(
            extraversion=0.66,
            agreeableness=0.72,
            conscientiousness=0.60,
            openness=0.50,
            stability=0.66,
            values=["community", "family", "wealth"],
            speech_style=SpeechStyle(
                length="normal",
                tone="warm",
                quirks=["记账时爱把数字念出声"],
            ),
        ),
        education=Education(
            level="高中",
            institutions=["渔夫镇中学"],
            fields=["杂货经营", "记账"],
        ),
        relationships=[
            Relationship(
                target_id="chen_haisheng",
                type="friend",
                affinity=0.44,
                trust=0.60,
                history=[
                    LifeEvent(
                        time="Y6-M2",
                        type="job_change",
                        description="赊给陈海生两捆麻绳，说好修完船再结账。",
                        participants=["zhou_yu", "chen_haisheng"],
                    )
                ],
            ),
            Relationship(
                target_id="lin_xiaoman",
                type="colleague",
                affinity=0.58,
                trust=0.68,
            ),
            Relationship(
                target_id="amu",
                type="friend",
                affinity=0.40,
                trust=0.55,
            ),
            Relationship(
                target_id="su_yao",
                type="acquaintance",
                affinity=0.20,
                trust=0.40,
            ),
        ],
        life_events=[
            LifeEvent(
                time="Y0-M6",
                type="born",
                description="出生在杂货铺楼上的小房间。",
            ),
            LifeEvent(
                time="Y4-M3",
                type="job_change",
                description="从父亲手里接过杂货铺，把赊账本换成了新的。",
                participants=["zhou_yu"],
            ),
        ],
        state=CharacterState(
            location="周屿杂货铺",
            mood="和气，但有点累",
            current_goal="盘点梅雨季受潮的盐和火柴",
        ),
    )
```

写的时候检查四件事：

1. 所有 `target_id` / `participants` 都指向真实存在的 id；
2. `life_events` 按时间从早到晚排；
3. `state.location` 和你准备在地图里建的地方同名；
4. `values` / `type` 尽量从 `model.py` 的词表里选。

#### 第二步：加进 `load_characters()`

```python
def load_characters() -> list[Character]:
    return [
        _chen_haisheng(),
        _lin_xiaoman(),
        _amu(),
        _su_yao(),
        _zhou_yu(),          # 新增
    ]
```

这一步只是"让数据存在"。此时运行游戏，**新角色不会出现在地图上**，因为场景是按 `tilemap.npc_tiles` 创建的（`game/world.py:61`）。

#### 第三步：到 `game/tilemap.py` 安排建筑和站位

在 `npc_tiles`（`tilemap.py:184-189`）里加一行：

```python
"zhou_yu": (40, 20),
```

再在 `_build_buildings()` 的 `definitions`（`tilemap.py:245-285`）里加一栋建筑：

```python
Building(
    name="周屿杂货铺",
    npc_id="zhou_yu",
    tile_x=39,
    tile_y=17,
    tile_w=3,
    tile_h=3,
    kind="house",
    roof_color=(120, 92, 64),
),
```

> 上面的坐标只是示例：东侧、主路南边、苏遥画室北边。**一定要跑 `python -m unittest tests.test_map` 验证。** 测试会检查：NPC 是否可达（`test_map.py:33-37`）、是否每人都有一栋建筑（`39-42`）、站位是否压到建筑/船（`44-49`）。如果不可达，换一格再试。

#### 可选但强烈建议：给 `game/art.py` 加配色

`game/art.py:63-108` 的 `NPC_LOOKS` 按 id 存调色板。不加不会崩，但 `art.py:298` 会退回 `PLAYER_LOOK`——**第五位居民会穿成玩家那件橙色雨衣**，站在人群里非常出戏。

```python
# game/art.py 的 NPC_LOOKS 里
"zhou_yu": {
    "skin": (228, 186, 148),
    "hair": (66, 52, 42),
    "shirt": (126, 104, 76),
    "shirt_dark": (94, 76, 54),
    "pants": (76, 70, 62),
    "shoes": (46, 38, 32),
    "accent": (196, 168, 96),
    "hat": (110, 88, 62),
    "accessory": "cap",
},
```

#### 别忘了“反向关系”

现有四位居民两两之间都有双向记录（4 人 × 3 条 = 完整的 12 条）。如果你只给周屿写 4 条，四位老居民的关系列表里没有他：

- 游戏不会崩，因为 `relationships` 目前没有下游消费者；
- 但 `mutual_affinity(zhou, chen)` 只会拿到周屿这一边，退化成"单向值"；
- 以后做"熟人打招呼"时，老居民会表现得像不认识他。

所以更完整的做法是：在陈海生、林小满、阿木、苏遥的 `relationships` 里各补一条指向 `zhou_yu` 的记录。**这条很容易漏，因为漏了不会有任何报错。**

---

### 4.9 读这份数据时值得停下来想的一处：时间线并不自洽

四位居民的出生事件都写在 `Y0`：

| 角色 | 出生时间 | 年龄 |
| --- | --- | ---: |
| 陈海生 | Y0-M1 | 58 |
| 林小满 | Y0-M3 | 29 |
| 阿木 | Y0-M8 | 34 |
| 苏遥 | Y0-M11 | 26 |

而他们的近期事件都在 `Y6`。如果 `Y` 是统一历法，那么"Y0 出生"的人现在只有 6 岁；如果 `Y` 是"人物自己的年龄"，那 `age` 字段又应该是 6 左右。两种解释都对不上。

这不是运行错误——代码从不解析 `time`，只按列表顺序取最后一条。但它意味着：

- 现在不能做"按年份排序所有事件"的功能；
- 不能显示"这件事发生在十年前"；
- 跨角色引用同一个 `Y6-M1` 时，实际上没有共同的日历含义。

如果以后要做人生时间线，第一步不是写 UI，而是先定义一套统一历法（比如 `Y-52` 表示当前年前 52 年），再批量改数据。**这是内容层最值得优先重构的地方之一。**

还有一个更小的矛盾：陈海生 `Y6-M4` 才"把船修好，取名‘归潮’"，但阿木在 `Y6-M3` 就"检查‘归潮’号的龙骨"（`data.py:274`），苏遥在 `Y6-M1` 就想画"归潮"（`data.py:369`）。船名出现得比命名事件更早。改法很简单：把陈海生的命名事件提前，或者把描述改成"把父亲留下的旧船修好"。

---

## 5. 关键函数逐个拆

### `_chen_haisheng() -> Character`

| 项目 | 说明 |
| --- | --- |
| **参数** | 无 |
| **返回** | 一个全新的陈海生 `Character` |
| **副作用** | 无（只构造对象） |
| **边界** | 没有输入，所以没有参数校验；数据写错只能在构造时报 `TypeError`，或在下游报 `KeyError` |
| **内容要点** | 低外向、高尽责、高稳定；terse/blunt；survival/craft/family；小学学历但有两门手艺；对林小满明显更亲近 |

### `_lin_xiaoman() -> Character`

| 项目 | 说明 |
| --- | --- |
| **参数 / 返回 / 副作用** | 同上 |
| **内容要点** | 高外向、偏 warm；wealth/community/family；高中学历 + 集市买卖；对陈海生的好感低于对方对自己的；最近事件是"和压价鱼贩吵架" |
| **边界** | `relationships` 里对陈海生的 `affinity` 故意低于陈海生对她的值，不要"修正"成对称 |

### `_amu() -> Character`

| 项目 | 说明 |
| --- | --- |
| **参数 / 返回 / 副作用** | 同上 |
| **内容要点** | 尽责性 0.88 最高；neutral；craft/honor/community；自学 + 木工/船体修补；师父交钥匙的事件同时解释职业与住所 |
| **边界** | `education.institutions=[]` 是合法的空列表，不要为了"好看"硬填学校 |

### `_su_yao() -> Character`

| 项目 | 说明 |
| --- | --- |
| **参数 / 返回 / 副作用** | 同上 |
| **内容要点** | 开放性 0.92 最高、稳定性 0.40 最低；verbose/sarcastic；freedom/curiosity/love；大学美术；刚搬来、刚解约，状态"没着落" |
| **边界** | 她的 quirk "走神看海"不会被离线正则命中，但在线 prompt 会读到；不要以为所有 quirk 都必须有离线效果 |

### `load_characters() -> list[Character]`

| 项目 | 说明 |
| --- | --- |
| **参数** | 无 |
| **返回** | 长度为 4 的列表，顺序固定：陈、林、阿木、苏 |
| **副作用** | 无；每次调用都新建所有对象 |
| **边界** | 返回的是普通 list，调用方可以随意排序/修改，不会影响下一次调用 |
| **调用方** | `game/world.py:48`、`tests/test_dialogue.py:36` |
| **顺序约定** | `tests/test_dialogue.py:38` 用 `characters[0]` 当陈海生；调整顺序时要注意这个隐含假设 |

---

## 6. 和其他文件怎么配合

### 6.1 与 `game/world.py`

```python
self.characters = {character.id: character for character in load_characters()}
...
for character_id, (col, row) in self.town_map.npc_tiles.items():
    character = self.characters[character_id]
    ...
    npc = NPC(
        character_id,
        character.identity.name,
        ...
    )
```

（`world.py:48,60-70`）

两个方向的不对称：

- **`npc_tiles` 里有、`data` 里没有** → `world.py:62` 直接 `KeyError`，游戏起不来。
- **`data` 里有、`npc_tiles` 里没有** → 角色被静默忽略，游戏正常，只是地图上永远见不到这个人。

第二种更危险，因为没有报错。`tests/test_map.py` 只遍历 `npc_tiles`（`test_map.py:34`），不会发现"多出来的角色没有站位"。你只能靠自己比对 id 集合。

### 6.2 与 `game/tilemap.py`

| 约定 | 位置 |
| --- | --- |
| 每个要出现的角色都要有 `npc_tiles[id]` | `tilemap.py:184-189` |
| 每个要出现的角色都要有一栋 `Building(npc_id=id)` | `tilemap.py:245-285` |
| 站位不能压建筑/船/水，且必须可达 | `tests/test_map.py:33-49` |
| `state.location` 只是文字，不影响站位 | 站位完全由 `npc_tiles` 决定 |

最后一条很容易误会：你把 `state.location` 改成"灯塔"，NPC 不会自动跑去灯塔。像素位置和 prompt 文字是两套东西，要分别改。

### 6.3 与 `game/art.py`

`NPC_LOOKS` 用 id 当键（`art.py:63-108`）。查不到时：

```python
palette = NPC_LOOKS.get(look_name, PLAYER_LOOK)
```

（`art.py:298`）

不会崩，但会穿玩家的橙色雨衣。**这是"静默降级"的典型例子：功能还在，表达没了。**

### 6.4 与 `llm.py` / `dialogue_engine.py`

| 字段 | 下游用法 |
| --- | --- |
| `identity.name` | prompt 角色卡（`model.py:122`）、离线台词（`llm.py:641`） |
| `personality.*` | 稳定卡里的 Big Five 文字（`model.py:117-124`） |
| `speech_style.length` | 在线 prompt（稳定卡）+ 离线模板/问候语的句长（`llm.py:662-683`、`llm.py:746-756`）；`tone` 只在稳定卡里，离线模板不再使用 |
| `speech_style.quirks` | 离线风味正则（`llm.py:576-583`） |
| `life_events[-1]` | prompt 的"[最近经历]"（`llm.py:486-490`）、离线台词（`llm.py:622-626`） |
| `state.mood/current_goal/location` | 动态卡（`llm.py:493`）与离线台词（`llm.py:621-628`） |
| `relationships` | **当前没有下游消费者** |

最后一行值得强调：关系数据写得很细，但 prompt 和离线模板都没用它。想让"好感"影响说话，需要自己扩展 `render_dynamic_state` 或 `llm.build_messages`。

`DialogueEngine` 只保存对话事件（`speaker/text/time`），不序列化角色。所以改 `data.py` 的字段不会破坏旧日志，但会影响每一次新生成的台词。

### 6.5 与测试

- `tests/test_dialogue.py:26,36-38` 直接 `load_characters()`，离线模式跑通即说明数据字段没缺；
- `tests/test_map.py` 验证 `npc_tiles` 的可达性和建筑；
- 没有任何测试验证"data 的 id 集合 == tilemap 的 id 集合"或"life_events 有序"。这正是第 8 节练习 3 要补的。

---

## 7. 怎么调试这个文件

| 想看什么 | 怎么做 |
| --- | --- |
| 四位居民的 id 和名字 | `python -c "from data import load_characters; print([(c.id, c.identity.name) for c in load_characters()])"` |
| 某人的完整数据 | `python -c "from data import load_characters; print(load_characters()[0])"` |
| 角色卡长什么样 | `python -c "from data import load_characters; from characters.model import render_stable_card; print(render_stable_card(load_characters()[0]))"` |
| 离线台词长什么样 | `python -c "from data import load_characters; from llm import offline_reply; print(offline_reply(load_characters()[0], []))"` |
| 在线 prompt 长什么样 | `python -c "from data import load_characters; from llm import build_messages; print(build_messages(load_characters()[0], []))"` |
| id 是否对齐 | 用下面的脚本 |
| 地图测试 | `python -m unittest tests.test_map` |
| 对话测试 | `python -m unittest tests.test_dialogue` |

id 对齐检查脚本（从项目根目录运行）：

```python
import os
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame
pygame.init()
pygame.display.set_mode((64, 64))

from data import load_characters
from game.art import NPC_LOOKS
from game.tilemap import TownMap

chars = {c.id for c in load_characters()}
town = TownMap()
tiles = set(town.npc_tiles)
looks = set(NPC_LOOKS)

print("data 有、地图没有:", chars - tiles)
print("地图有、data 没有:", tiles - chars)
print("data 有、配色没有:", chars - looks)
```

三行都应该是空集合。第二行非空会在启动时 `KeyError`；第一行非空说明有人物但不会出现；第三行非空说明会出现但穿玩家衣服。

再检查时间顺序：

```python
from data import load_characters

def key(t: str) -> tuple[int, int]:
    year, month = t.lstrip("Y").split("-M")
    return int(year), int(month)

for c in load_characters():
    events = c.life_events
    times = [e.time for e in events]
    if times != sorted(times, key=key):
        print("时间乱序:", c.id, times)
```

注意这里必须用 `key=int` 解析。直接 `sorted(times)` 在 `Y10` 出现后会给出错误结果。

---

## 8. 动手改一改

### 练习 1（简单）：改苏遥的心情和目标

把 `data.py:413-417` 改成：

```python
state=CharacterState(
    location="防波堤",
    mood="被海风吹得清醒",
    current_goal="赶在日落前铺完最后一层颜色",
),
```

然后分别运行：

```powershell
python -c "from data import load_characters; from llm import offline_reply; print(offline_reply(load_characters()[3], []))"
```

观察离线台词是否跟着变（`mood` 和 `goal` 会被直接嵌进句子）。再打开在线 prompt 看动态卡。你会体会到：**改内容不需要改代码，但必须知道哪个字段被谁读。**

### 练习 2（中等）：按 4.8 节加第五位居民

完整做一遍三步：

1. 在 `data.py` 写 `_zhou_yu()` 并加进 `load_characters()`；
2. 在 `game/tilemap.py` 的 `npc_tiles` 和 `_build_buildings()` 里安排站位与建筑；
3. 运行 `python -m unittest tests.test_map`，再启动游戏走过去按 E。

然后故意做两个破坏实验：

- 把 `npc_tiles` 的键改成 `"zhou"`，观察启动时 `world.py:62` 的 `KeyError`；
- 把 `data.py` 里周屿的 id 改成 `"zhou"` 但地图不改，观察"多出来的角色静默消失"。

这两个实验分别对应"报错"和"不报错但坏掉"，后者更值得记住。

### 练习 3（进阶）：给内容层加一个一致性测试

新建 `tests/test_content.py`（只是练习，不要改别人已有的测试）：

```python
from __future__ import annotations

import unittest

from data import load_characters


def event_key(t: str) -> tuple[int, int]:
    year, month = t.lstrip("Y").split("-M")
    return int(year), int(month)


class ContentTests(unittest.TestCase):
    def setUp(self) -> None:
        self.characters = load_characters()
        self.by_id = {c.id: c for c in self.characters}

    def test_ids_are_unique(self) -> None:
        self.assertEqual(len(self.by_id), len(self.characters))

    def test_relationship_targets_exist(self) -> None:
        for c in self.characters:
            for rel in c.relationships:
                self.assertIn(rel.target_id, self.by_id)

    def test_life_events_are_chronological(self) -> None:
        for c in self.characters:
            times = [e.time for e in c.life_events]
            self.assertEqual(times, sorted(times, key=event_key), c.id)

    def test_relationship_is_reciprocal(self) -> None:
        for c in self.characters:
            for rel in c.relationships:
                other = self.by_id[rel.target_id]
                back = [r for r in other.relationships if r.target_id == c.id]
                self.assertTrue(back, f"{c.id} -> {rel.target_id} 缺少反向关系")


if __name__ == "__main__":
    unittest.main()
```

运行它，你应该发现现有数据能通过前三个测试，但第四个会失败吗？先自己想：现有 12 条关系是否两两齐全？然后再跑。

进一步思考：`test_relationship_is_reciprocal` 要求"有来有往"，但 `affinity` 不要求相等。这两件事要分开断言，不要把"对称"误解成"数值相同"。

---

## 9. 自测题

**Q1.** 为什么 `load_characters()` 每次都要重新构造角色，而不是在模块顶层建一个列表？

<details>
<summary>答案</summary>

因为 `Character` 内部有可变的列表和状态对象。模块级列表会让所有调用方共享同一批对象，将来任何"对话后改心情/追加事件"的逻辑都会污染测试和其他调用方，导致测试顺序相关。每次构造 4 个对象的成本很低，换来状态隔离和可测试性。

</details>

**Q2.** 陈海生→林小满的 affinity 是 0.62，林小满→陈海生是 0.34。这是数据错误吗？

<details>
<summary>答案</summary>

不是。关系按"每个角色的单向视角"存储，允许不对称：老渔夫更看重这份交情。`mutual_affinity` 会取两者平均（0.48）。如果强行改成对称，反而丢失了人物差异。

</details>

**Q3.** 如果只在 `data.py` 加了第五位居民，却忘了改 `tilemap.py`，会发生什么？如果反过来只改 `tilemap.py` 呢？

<details>
<summary>答案</summary>

只加 data：游戏正常运行，但地图上没有这个 NPC，因为场景是按 `npc_tiles` 创建的，属于静默失败。
只加 tilemap：`world.py:62` 用 id 取角色时 `KeyError`，游戏启动失败。`tests/test_map.py` 还会因为找不到建筑或不可达而失败。

</details>

**Q4.** 为什么人物小传要写"雨天赊给林小满一筐鲱鱼"，而不是"两人关系很好"？

<details>
<summary>答案</summary>

因为项目没有长期记忆库，角色的过去就是这些字符串。具体事件提供天气、动作、物品、因果等可复用素材，在线 prompt 和离线模板都能直接使用；形容词则无法被模型转化成具体台词。

</details>

**Q5.** 想加第五位居民，最少要改哪些地方？哪些是可选的？

<details>
<summary>答案</summary>

必需三处：`data.py` 写工厂函数、加进 `load_characters()`、`game/tilemap.py` 加 `npc_tiles` 和 `Building`。
可选但建议：`game/art.py` 的 `NPC_LOOKS` 加配色（否则穿玩家雨衣）；给现有四位补反向关系；更新文档/测试。
如果漏掉 tilemap 的站位，不会报错但角色不出现；如果 tilemap 有 id 而 data 没有，启动直接 `KeyError`。

</details>

---

## 10. 一页速查

```text
data.py = 纯内容层，不 import pygame

四个工厂：
  _chen_haisheng()  58 岁 老渔夫   E.32 C.82 O.38 S.74  terse/blunt
  _lin_xiaoman()    29 岁 鱼贩     E.86 C.70 S.58       normal/warm
  _amu()            34 岁 修船匠   C.88 S.78            normal/neutral
  _su_yao()         26 岁 画家     O.92 A.42 S.40       verbose/sarcastic

load_characters()：
  每次新建 4 个对象，避免共享可变状态

字段去向：
  identity.name        -> prompt / 离线台词 / 地图上的名字
  Big Five + values    -> 稳定卡
  speech_style         -> 稳定卡（length/tone/quirks）+ 离线模板（length/quirks）
  life_events[-1]      -> “最近经历”
  state.*              -> 动态卡 + 离线模板
  relationships        -> 目前没有下游消费者

关系：
  单向存储，affinity/trust 可不对称
  现有四人两两双向齐全
  加新人记得补反向关系

时间：
  Y0-M1 只是字符串，代码不解析
  列表顺序 = 时间顺序
  不能按字符串排序（Y10 < Y6）
  现有数据的 Y0 出生 + 不同年龄并不自洽

加第五位居民：
  1. data.py 写 _xxx() 并加进 load
  2. tilemap.py 加 npc_tiles + Building
  3. （建议）art.py 加 NPC_LOOKS 配色
  漏 tilemap = 静默不出现；漏 data = 启动 KeyError
```

下一篇：[`05-llm.md`](05-llm.md)——这些字段最终怎么变成发往 DeepSeek 的 prompt，以及没有网络时怎么用本地模板兜底。
