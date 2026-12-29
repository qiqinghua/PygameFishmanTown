# `tests/test_dialogue.py`：给对话引擎装一根"不花冤枉钱"的保险丝

> 文件位置：`tests/test_dialogue.py` · 204 行 · 难度：★★☆☆☆
>
> 前置阅读：[`05-llm.md`](05-llm.md)（`build_messages`、`DeepSeekConfig`、`offline_reply`）和 [`06-dialogue_engine.md`](06-dialogue_engine.md)（`say`、成本闸门、日志）。至少要知道 `Reply` 有 `text / via_api / reason` 三个字段。
>
> 读完后你应该能回答：
> - 这些测试如何做到"不联网、不花钱、不污染真实日志"？
> - 为什么 `DialogueEngine` 允许传入 `chat_fn` 和 `clock`？这不是给生产代码开后门吗？
> - 默认冷却为什么是 0？显式传 `min_interval_seconds=600` 时"第二次对话不再发请求"在防什么业务风险？
> - 为什么 `build_messages` 要删掉历史末尾那条当前玩家发言，又为什么要明确允许聊现实世界？
> - 日志字段为什么必须严格等于三个键？

---

## 0. 一句话定位

**这 8 个测试锁住对话引擎与 `llm.py` 的几条契约：离线时不花钱、默认冷却为 0 但显式冷却期内不重复花钱、prompt 前缀稳定且不重复/不把角色演成模板、离线台词短且不播报心情、日志和异常降级的行为可预测。**

删掉它会怎样？游戏照样能对话。但你改动 `dialogue_engine.py` 或 `llm.py` 后，可能一不小心让"每次点话题都真调 API"，而你要等到月底看账单才发现。测试就是那个在你提交前就喊"这次没省钱"的东西。

---

## 1. 它在整个游戏里的位置

```
tests/test_dialogue.py
  │
  ├─ setUp()
  │    ├─ load_characters() ─────────────► data.py，返回 4 位全新角色
  │    ├─ self.chen = characters[0]       陈海生
  │    └─ TemporaryDirectory() ──────────► 临时目录，测试结束自动删
  │
  ├─ _engine(**kwargs)
  │    └─ DialogueEngine(
  │         characters,
  │         log_path=tmp/dialogue.jsonl,
  │         state_path=tmp/api_state.json,
  │         **kwargs)                     force_offline / config / chat_fn / clock ...
  │
  └─ test_*
       ├─ say(角色, 台词)
       │    ├─ _api_allowed() ──► force_offline? key? cooldown?
       │    ├─ offline_reply()  或  fake_chat()
       │    ├─ make_event() × 2
       │    └─ 追加写 tmp/dialogue.jsonl
       ├─ greeting(角色) ──────► greeting_line()，纯本地，不写日志
       ├─ build_messages() ────► messages[0] 稳定前缀；末尾玩家发言只出现一次；提示允许现实常识
       ├─ DeepSeekConfig.from_env() ─► 不设环境变量时 min_interval_seconds == 0
       └─ greeting_line() / offline_reply() ─► 不出现"情绪是"/"我现在的感觉就是"，且 ≤ 100 字
```

真实运行时，日志写到 `settings.DIALOGUE_LOG`（`logs/dialogue.jsonl`），冷却状态写到 `settings.API_STATE_FILE`（`.cache/api_state.json`）。测试把这两个路径都换成临时目录，所以**跑测试不会碰你的真实存档**。

---

## 2. 读之前必须懂的 6 个概念

### 2.1 测试替身（fake）与依赖注入

`DialogueEngine.say()` 内部会调用 `self.chat_fn(messages, self.config)`。生产环境里 `chat_fn` 默认是 `deepseek_chat`，会真的发 HTTP 请求。

测试里传一个假的：

```python
def fake_chat(messages, config):
    calls.append(messages)
    return "海风不错，今天鱼也多。"
```

这个假函数不发网络请求、不花钱、返回固定文本。它还能顺手记录"被调用了几次"——这正是验证冷却的关键。

**为什么生产代码要允许传 `chat_fn`？** 因为"怎么发请求"和"什么时候允许发请求"是两件事。把 `chat_fn` 做成参数，测试可以只测后者，不用联网。这不是后门，是**把外部依赖变成可替换的接口**。

### 2.2 时钟注入（clock）

冷却判断需要"现在几点"：

```python
if last is not None and now - last < self.min_interval_seconds:
    return False, "min-interval"
```

如果测试用真实的 `time.time()`，想验证"600 秒内不再调用"（测试里显式传 `min_interval_seconds=600`）就得真的等 10 分钟，或者用 `sleep` 把测试拖慢。所以引擎允许传：

```python
clock=lambda: 1000.0
```

时间被固定住，第一次调用记下 `1000.0`，第二次还在 `1000.0`，差值 `0 < 600`，必定命中冷却。**测试不需要等待，也不会因为机器慢而偶发失败。** 注意生产默认的 `min_interval_seconds` 是 0（不冷却），所以只有显式传 600 的用例才会进入这条分支。

### 2.3 `TemporaryDirectory` 与 fixture

`setUp` 里创建临时目录，`tearDown` 里 `cleanup()`。这是 `unittest` 的标准隔离手法：

```python
self.tempdir = tempfile.TemporaryDirectory()
self.root = Path(self.tempdir.name)
```

每个测试方法都有自己的目录，互不影响；测试结束目录被删掉，不会在仓库里留下垃圾。

### 2.4 JSONL 日志契约

日志一行一个 JSON：

```json
{"speaker":"你","text":"今天过得怎么样？","time":"2026-12-12T04:00:00Z"}
```

字段严格只有 `speaker / text / time` 三个。为什么强调"严格"？因为以后可能有 Web 版、回放工具、统计脚本读这个文件。多一个字段通常没事，但如果消费方用"位置解包"或严格 schema 校验，就会坏。测试用集合比较：

```python
self.assertEqual(set(event), {"speaker", "text", "time"})
```

多一个、少一个都会失败。

### 2.5 Prompt 前缀缓存

`build_messages` 的第一条消息是角色的"稳定卡"：

```python
messages = [
    {"role": "system", "content": stable_card},
    {"role": "system", "content": "\n".join(dynamic_lines)},
    ...
]
```

DeepSeek / OpenAI 这类服务会缓存**相同的前缀**。只要第一条 system 消息逐字不变，服务端就能复用之前的计算，省钱也更快。如果每次把"当前心情、最近对话"混进第一条，前缀每次都变，缓存全失效。

`test_build_messages_stable_prefix` 就是守这条设计。

### 2.6 成本闸门（cost gate）

`_api_allowed()` 按顺序判断：

1. `force_offline` → 拒绝，原因 `offline-forced`；
2. 没有 `api_key` → 拒绝，原因 `no-api-key`；
3. `min_interval_seconds > 0` 且距离上次真实调用不足该秒数 → 拒绝，原因 `min-interval`；
4. 否则允许，原因 `api`。

默认 `min_interval_seconds = 0`，第 3 步永远不会命中；`test_from_env_defaults_to_no_cooldown` 锁住了默认值，而 `test_api_is_used_once_then_cooldown` 显式传 600 来验证冷却分支本身没坏。拒绝时走本地模板，不花钱；允许时先记时间、再发请求。测试里的 `reason` 断言就是在确认"到底走了哪条分支"。

---

## 3. 代码地图

| 行号 | 内容 | 一句话 |
| --- | --- | --- |
| 1–15 | 模块 docstring | 三个关键词：离线降级、成本闸门、日志格式；教学注解说明不直接 import pygame 的原因与测试隔离三件套 |
| 17–28 | 导入 | 标准库（含 `os`、`mock`）+ `load_characters` / `DialogueEngine` / `DeepSeekConfig` / `build_messages` / `greeting_line` / `offline_reply` |
| 31–45 | `setUp` / `tearDown` | 加载角色、取陈海生、建/删临时目录 |
| 47–59 | `_engine` | 统一注入临时日志/状态路径，其余参数透传 |
| 61–78 | 离线用例 | 不调 API、写两条事件、字段严格三键 |
| 80–113 | 冷却用例 | 显式 600 秒冷却：第一次真调、第二次被拦、请求只发一次 |
| 115–128 | 失败降级用例 | API 抛异常 → 本地模板 + `api-error:` 原因 |
| 130–137 | 前缀稳定用例 | 两条 system 消息的第一条逐字一致 |
| 139–148 | 默认无冷却用例 | 不设 `DEEPSEEK_MIN_INTERVAL_SECONDS` 时 `from_env()` 得到 0 |
| 150–168 | 玩家发言去重用例 | 末尾"你"事件不再出现在 system 历史里；最后一条 `user` 是玩家原话；提示含"现实世界" |
| 170–192 | 离线台词用例 | 四角色的 `greeting_line` 不含"情绪是"；三档历史下 `offline_reply` ≤ 100 字且不含"我现在的感觉就是" |
| 194–200 | 招呼用例 | `greeting` 不写日志 |
| 203–204 | `unittest.main()` | 允许直接运行 |

---

## 4. 逐段讲解

### 4.1 第 1–15 行：测试文件也有"一句话定位"与测试隔离说明

```python
"""对话引擎测试：离线降级、成本闸门、日志格式。

教学注解：这个测试文件为什么没有直接 import pygame？
------------------------------------------------
对话逻辑（DialogueEngine + llm.py）本身不碰窗口，测试只关心角色数据、
JSON 和临时目录，所以不需要创建窗口或 dummy 显示就能跑。注意
`dialogue_engine` 会经由 `settings` 间接导入 pygame，因此环境里仍要装
pygame；真要验证纯逻辑层，可单独 import `llm`，它不依赖 pygame。

测试隔离的三件套
----------------
1. `TemporaryDirectory`：日志和冷却状态写到临时目录，不碰真实 logs/ 与 .cache/；
2. `force_offline` / `fake_chat`：不读环境变量、不联网、不花钱；
3. `clock`：固定或可控时钟，不用真的等 600 秒。
"""
```

第一行三个词对应三组用例：

- 离线降级 → `test_offline_reply_does_not_use_api`、`test_api_failure_falls_back_to_template`；
- 成本闸门 → `test_api_is_used_once_then_cooldown`、`test_from_env_defaults_to_no_cooldown`；
- 日志格式 → `test_offline_reply_does_not_use_api` 里的字段断言、`test_greeting_does_not_write_log`。

写测试文件时先写这一行，能防止你后来越加越多、忘了这个文件到底在守什么。

后面的"教学注解"澄清了一个容易误解的点：**这个测试文件只是没有直接 `import pygame`**；它导入的 `dialogue_engine` 会经由 `settings` 间接导入 pygame。所以它依然要求环境里装了 pygame，只是不需要创建窗口或 dummy 显示，CI 上照样能快速跑完。真要单独验证 `llm.py` 的纯逻辑，可以直接 `import llm`，它本身不依赖 pygame。

"测试隔离的三件套"则是后面所有用例的共同前提：

1. `TemporaryDirectory` 让每个测试拥有独立的日志与冷却状态目录；
2. `force_offline` / `fake_chat` 把网络和费用挡在测试之外；
3. `clock` 让冷却测试用固定时间戳验证逻辑，而不用真的等 600 秒。

### 4.2 第 17–28 行：只导入需要的东西

```python
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from data import load_characters
from dialogue_engine import DialogueEngine
from llm import DeepSeekConfig, build_messages, greeting_line, offline_reply
```

注意**没有直接导入 pygame**。测试自己不需要创建窗口、不需要 dummy 驱动，对话逻辑本来就和窗口无关。不过别把这句话记成"环境里不用装 pygame"：它导入的 `dialogue_engine` 会经由 `settings` 间接导入 pygame（见 `dialogue_engine.py:63-67`），所以依赖仍然要装，只是跑测试时不用开显示。

`json` 用来解析日志行；`os` + `mock.patch.dict` 用来临时摘掉/恢复环境变量（默认无冷却用例）；`tempfile` 提供临时目录；`Path` 让路径拼接比字符串更清楚；`greeting_line` / `offline_reply` 直接被离线台词用例调用。

### 4.3 第 31–45 行：每个测试一个临时世界

```python
def setUp(self) -> None:
    self.characters = load_characters()
    self.chen = self.characters[0]
    self.tempdir = tempfile.TemporaryDirectory()
    self.root = Path(self.tempdir.name)

def tearDown(self) -> None:
    self.tempdir.cleanup()
```

三个设计点：

1. **`load_characters()` 每次返回全新角色。** `data.py:421-429` 明确写了"返回一组全新的预设角色，避免调用方之间共享可变状态"。如果它返回全局单例，某个测试改了角色的心情，下一个测试就会看到被污染的数据。
2. **`self.chen = self.characters[0]`。** 第一位是陈海生。测试里不硬编码他的名字，而是用 `self.chen.identity.name` 断言日志，角色改名不会弄坏测试。
3. **`TemporaryDirectory` 而不是 `logs/test.jsonl`。** 后者会污染真实日志，还会让测试之间通过 `api_state.json` 互相影响。临时目录是"每个测试一个干净房间"。

`tearDown` 里的 `cleanup()` 在 Windows 上有个前提：**没有文件还开着。** `DialogueEngine._append_event()` 每次写完就关文件：

```python
with self.log_path.open("a", encoding="utf-8") as handle:
    handle.write(...)
```

所以清理不会遇到 `PermissionError`。如果你以后把日志改成"长期打开的文件句柄"，记得在 `tearDown` 里先关闭，否则 Windows 会拒绝删目录。

### 4.4 第 47–59 行：`_engine` 是测试的"装配台"

```python
def _engine(self, **kwargs) -> DialogueEngine:
    return DialogueEngine(
        self.characters,
        log_path=self.root / "dialogue.jsonl",
        state_path=self.root / "api_state.json",
        **kwargs,
    )
```

它固定了两件事：

- 日志和状态都写进临时目录；
- 角色列表用 `setUp` 里加载的那一份。

其余参数（`force_offline`、`config`、`chat_fn`、`clock`、`min_interval_seconds`）通过 `**kwargs` 透传。这样每个测试只需要写自己关心的差异，不用重复三行路径。

这也是一个可读性技巧：**测试方法里出现的关键字，就是它真正在测的东西。** 看到 `_engine(force_offline=True)` 就知道这个用例测离线；看到 `clock=lambda: 1000.0` 就知道它测时间相关逻辑。

### 4.5 第 61–78 行：离线时不调 API，但仍然写完整日志

```python
engine = self._engine(force_offline=True)
reply = engine.say(self.chen, "今天过得怎么样？")

self.assertFalse(reply.via_api)
self.assertEqual(reply.reason, "offline-forced")
self.assertIn("今天过得怎么样", reply.text)
```

逐条看：

**① `force_offline=True`**

`DialogueEngine.__init__` 里：

```python
if force_offline is None:
    self.force_offline = _truthy(os.getenv("FISHERMAN_OFFLINE")) or ...
else:
    self.force_offline = force_offline
```

显式传 `True` 会覆盖环境变量。**这一点很重要**：就算开发者本机设了 `FISHERMAN_OFFLINE=0`，测试也仍然离线；反过来，如果传 `None`，测试结果就会随环境变化。

**② `reply.reason == "offline-forced"`**

如果代码不小心先判断了 key 或冷却，reason 会是 `no-api-key` / `min-interval`，测试失败。这个断言不仅确认"没调 API"，还确认"是因为正确的原因没调"。

**③ `assertIn("今天过得怎么样", reply.text)`**

`offline_reply()` 会把玩家的话头接住（`llm.py:657-668`）：

```python
ask = clip(player_text, 18)
if style.length == "terse":
    variants = [
        f"“{ask}”啊。还行。眼下只惦记着{goal}。",
        ...
    ]
```

所以离线回复里应该出现玩家台词的前 18 个字符（不足 18 字则原样）。这里断言的是"离线模板确实回应了玩家"，而不是某一句固定文案。**不要断言完整句子**，否则改一个语气词测试就红。

**④ 日志恰好两行**

```python
lines = (self.root / "dialogue.jsonl").read_text(encoding="utf-8").splitlines()
self.assertEqual(len(lines), 2)
```

一次 `say()` 写两条事件：玩家一条、NPC 一条。即使离线也照写，因为日志是"发生过什么"的记录，不是"花过钱"的记录。

**⑤ 字段严格三键**

```python
events = [json.loads(line) for line in lines]
self.assertEqual(events[0]["speaker"], "你")
self.assertEqual(events[1]["speaker"], self.chen.identity.name)
for event in events:
    self.assertEqual(set(event), {"speaker", "text", "time"})
```

`make_event()` 在 `llm.py:311-340` 里构造的字典只有这三个键；`event_to_jsonl` 原样序列化。集合比较能抓住"有人偷偷加了 `id` 或 `mood` 字段"这类契约变化。

### 4.6 第 80–113 行：第一次真调，第二次必须被冷却拦住

```python
calls: list[list[dict[str, str]]] = []

def fake_chat(messages, config):
    calls.append(messages)
    return "海风不错，今天鱼也多。"

engine = self._engine(
    force_offline=False,
    config=DeepSeekConfig(api_key="测试-key", model="test-model"),
    chat_fn=fake_chat,
    clock=lambda: 1000.0,
    min_interval_seconds=600,
)

first = engine.say(self.chen, "你好")
second = engine.say(self.chen, "再聊聊？")

self.assertTrue(first.via_api)
self.assertEqual(first.reason, "api")
self.assertFalse(second.via_api)
self.assertEqual(second.reason, "min-interval")
self.assertEqual(len(calls), 1)
```

这是全篇最核心的用例，防的是**重复烧钱**。

时间线：

```text
t=1000.0  第一次 say
          _api_allowed → (True, "api")
          _last_api_at[chen] = 1000.0
          _save_api_state()          ← 先记时间，再发请求
          fake_chat() 被调用          ← calls = 1

t=1000.0  第二次 say
          _api_allowed → last=1000.0, now-last=0 < 600
          → (False, "min-interval")
          走 offline_reply，不调 fake_chat   ← calls 仍然是 1
```

几个容易忽略的细节：

1. **`clock=lambda: 1000.0` 是固定值，不是递增。** 冷却永远不会自然过期，所以第二次必定被拦。想测"过期后恢复"，要换成会递增的假时钟或不同的固定值。
2. **`min_interval_seconds=600` 显式传入。** 不传的话会从 `config.min_interval_seconds` 来，而默认是 `DEFAULT_MIN_INTERVAL_SECONDS = 0`（不冷却），第二次就会真的再发请求；冷却用例必须自己把间隔设上，才能独立验证闸门逻辑。
3. **`calls` 记录的是 messages 列表，不只是次数。** 以后想断言"发出去的 prompt 包含玩家台词"，可以直接检查 `calls[0]`。
4. **`reason` 是给 HUD 看的。** 玩家看到"冷却中"不是 bug，而是省钱策略在工作；测试确认这个原因没有被别的分支覆盖。

还有一个生产细节：**时间是在发请求之前记的**（`dialogue_engine.py:206-207`）。这样即使请求失败，冷却也已经生效，不会在冷却期内反复重试、反复烧钱。测试 3 没有直接断言这一点，但它是同一套成本策略的另一半。

### 4.7 第 115–128 行：API 失败要降级，而不是让游戏崩

```python
def broken_chat(messages, config):
    raise RuntimeError("模拟断网")

engine = self._engine(
    force_offline=False,
    config=DeepSeekConfig(api_key="测试-key"),
    chat_fn=broken_chat,
)
reply = engine.say(self.chen, "你在忙什么？")
self.assertFalse(reply.via_api)
self.assertTrue(reply.reason.startswith("api-error:"))
```

`say()` 里的异常处理：

```python
try:
    reply_text = clean_text(self.chat_fn(messages, self.config))
    if not reply_text:
        raise ValueError("空回复")
    via_api = True
    reason = "api"
except Exception as exc:
    print(f"[warn] DeepSeek 失败，改用本地模板：{exc}")
    reply_text = offline_reply(...)
    via_api = False
    reason = f"api-error:{type(exc).__name__}"
```

它捕获的是 `Exception`，不是某个具体异常。网络超时、HTTP 错误、JSON 格式错、空回复，全部走同一条降级路径。**游戏主循环不能因为一次网络抖动就崩。**

测试用 `startswith("api-error:")` 而不是 `assertEqual(reason, "api-error:RuntimeError")`：

- 前半段是契约：所有 API 失败都必须带这个前缀；
- 后半段是异常类名，属于实现细节，换一种异常不应该让测试红。

这是"断言契约，不断言实现"的好例子。

### 4.8 第 130–137 行：第一条 system 消息必须逐字稳定

```python
first = build_messages(self.chen, [], player_text="你好")
second = build_messages(self.chen, [], player_text="再见")
self.assertEqual(first[0]["content"], second[0]["content"])
self.assertEqual(first[0]["role"], "system")
```

两次调用只有玩家台词不同，但第一条 system 消息（角色稳定卡）必须完全一样。

为什么？因为服务端的 prompt 缓存按**前缀**匹配。第一条消息只要有任何一个字变化（比如混入了"当前心情：平静"），整个缓存就失效，每次请求都按全价算。对本作这种"默认离线、偶尔在线"的项目，这条测试保护的是**在线模式下的成本**。

注意它只断言了 `first[0]`，没有断言整个 messages 列表。这是刻意的：

- 第一条是稳定契约，必须逐字一致；
- 后面的动态消息本来就应该随玩家台词变化，断言完整列表会非常脆。

### 4.9 第 139–148 行：默认不冷却

```python
with mock.patch.dict(os.environ, {}, clear=False):
    os.environ.pop("DEEPSEEK_MIN_INTERVAL_SECONDS", None)
    config = DeepSeekConfig.from_env()
self.assertEqual(config.min_interval_seconds, 0)
```

旧版默认是 600 秒，玩家和同一个角色聊到第二句就会在不知情的情况下被切回本地模板，看起来像"DeepSeek 没接上"。现在 `llm.py:77` 把默认值改成 `DEFAULT_MIN_INTERVAL_SECONDS = 0`，`DeepSeekConfig` 的字段默认值和 `from_env()` 的回退都用它。

这个测试只做一件事：**即使当前终端没有设环境变量，配置拿到的也是 0**。用 `mock.patch.dict` 是为了不真的改动开发机的环境；`clear=False` 保留其他环境变量，再手动 `pop` 掉 `DEEPSEEK_MIN_INTERVAL_SECONDS`，避免测试受外部 shell 影响。想验证显式设置仍然有效，可以再加一条：

```python
with mock.patch.dict(os.environ, {"DEEPSEEK_MIN_INTERVAL_SECONDS": "600"}):
    self.assertEqual(DeepSeekConfig.from_env().min_interval_seconds, 600)
```

### 4.10 第 150–168 行：当前玩家发言只出现一次，且提示允许现实常识

```python
events = [
    {"speaker": "你", "text": "上海在哪？", "time": "2026-12-27T00:00:00Z"}
]
messages = build_messages(self.chen, events, player_text="上海在哪？")
self.assertEqual(messages[-1], {"role": "user", "content": "上海在哪？"})
self.assertNotIn("上海在哪？", messages[1]["content"])
self.assertIn("现实世界", messages[1]["content"])
```

`DialogueEngine.say()` 会先把玩家这句话追加进 `self.events`，再调用 `build_messages()`。如果不处理，玩家台词会同时出现在 system 的"[最近对话]"和最后的 `user` 消息里——模型看到两遍同一句话，容易变得更啰嗦或复读。

`build_messages()` 现在会先看历史最后一条：如果是 `speaker == "你"` 且文本与当前 `player_text` 相同，就把它从历史里去掉，再交给 `compact_context()`。测试用三条断言锁住：

1. 最后一条消息就是 `{"role": "user", "content": "上海在哪？"}`，玩家原话不再套"玩家说：……请用一句台词回应"的壳；
2. system 的历史里不再出现这句话；
3. 第二条 system（动态提示）里包含"现实世界"——提醒模型可以自然聊城市、食物、旅行等常识，不必硬扯回渔夫镇。

### 4.11 第 170–192 行：离线台词不能像状态播报

```python
long_ask = "你" * 80
for character in self.characters:
    with self.subTest(character=character.id):
        greeting = greeting_line(character)
        self.assertNotIn("情绪是", greeting)
        for count in range(3):
            events = [
                {"speaker": "你", "text": "随便聊聊", "time": "t"}
            ] * count
            reply = offline_reply(character, events, player_text=long_ask)
            self.assertLessEqual(len(reply), 100)
            self.assertNotIn("我现在的感觉就是", reply)
```

这是给"离线台词模板腔"拍的 CT：

- `with self.subTest(character=...)` 让四位居民各自独立跑一遍，某一个失败时能看到是谁；
- `count` 取 0/1/2，覆盖 `offline_reply()` 里 `index = (len(recent_events) + id 字符码和) % 3` 的三种变体，而不是只测其中一句；
- `long_ask` 是 80 个"你"，验证 `ask = clip(player_text, 18)` 之后拼出来仍然 ≤ 100 字；
- 不允许出现旧版问候语里的"情绪是"和离线模板里的"我现在的感觉就是"——这类旁白把心情逐项念出来，正是玩家觉得"像模板"的原因。

### 4.12 第 194–200 行：打招呼不写日志

```python
engine = self._engine(force_offline=True)
text = engine.greeting(self.chen)
self.assertTrue(text)
self.assertFalse((self.root / "dialogue.jsonl").exists())
```

`greeting()` 的实现只有一行：

```python
return greeting_line(character)
```

`greeting_line()` 在 `llm.py:724-756` 里纯本地拼一句话，不调 API、不写日志。

为什么这点值得测试？因为"打开对话框"和"玩家真正说话"是两件事：

- 打开对话框应该是瞬时的，不能等网络；
- 玩家还没开口，没必要先花一次 token；
- 日志应该记录"真实发生过的对话"，而不是"看了一眼招呼"。

如果哪天有人把 `greeting` 改成走 `say()`，这个测试会立刻发现日志文件被创建了。

### 4.13 断言风格：让失败信息自己说话

| 写法 | 评价 |
| --- | --- |
| `self.assertFalse(reply.via_api)` | 清楚：我们关心的是"没有走 API" |
| `self.assertEqual(False, reply.via_api)` | 能跑，但读起来像在比较两个值，意图弱 |
| `self.assertEqual(set(event), {"speaker", "text", "time"})` | 集合比较，多键少键都报得清楚 |
| `self.assertTrue(reason.startswith("api-error:"))` | 只锁前缀，不锁异常类名 |
| `self.assertEqual(len(calls), 1)` | 直接证明"只发了一次请求" |

测试的读者是未来的你。**断言应该表达意图，而不是复述实现。**

### 4.14 五个常见坑

**坑 1：不换日志/状态路径。**

如果直接 `DialogueEngine(self.characters)`，测试会写真实的 `logs/dialogue.jsonl` 和 `.cache/api_state.json`。后果：

- 仓库里的日志被测试污染；
- 冷却状态跨测试、跨运行残留，第二次跑测试时"第一次真调"可能直接被拦；
- 在 CI 上可能因为目录权限失败。

**坑 2：不显式传 `force_offline`。**

`force_offline=None` 会读 `FISHERMAN_OFFLINE` / `DEEPSEEK_OFFLINE` 环境变量。开发者的本机环境和 CI 不一定一样，测试就会"在我这过、在你那挂"。显式传 `True` 或 `False` 让测试与环境保护隔离。

**坑 3：用真实的 `deepseek_chat`。**

不传 `chat_fn` 就会走默认实现，可能真的发 HTTP：慢（默认 20 秒超时）、花钱、结果不稳定。测试必须注入 `fake_chat`，哪怕它只返回一句固定台词。

**坑 4：用真实的 `time.time()` 测冷却。**

600 秒的冷却用例要么真的等 10 分钟，要么测试偶发失败。注入 `clock` 是唯一干净的做法。注意固定时钟也意味着"冷却永远不过期"；想测过期，要换一个更大的固定值或递增函数。

**坑 5：以为生产默认会冷却，或者测试依赖外部环境变量。**

生产默认 `min_interval_seconds = 0`；如果冷却用例不显式传 `min_interval_seconds=600`，第二次 `say()` 会真的再次调用 `fake_chat`，`len(calls) == 1` 会失败。反过来，`test_from_env_defaults_to_no_cooldown` 必须自己 `pop` 掉 `DEEPSEEK_MIN_INTERVAL_SECONDS`，否则开发机或 CI 上碰巧设了环境变量，断言 0 就会失败。

---

## 5. 八个用例逐个拆：各自在防什么

### 5.1 `test_offline_reply_does_not_use_api`

| 项目 | 内容 |
| --- | --- |
| 防的回归 | 强制离线被绕过；离线时仍然尝试 API；日志少写玩家或 NPC 一条；日志字段被偷偷扩展 |
| 怎么构造 | `force_offline=True`，`say()` 一次，读临时日志 |
| 断言含义 | `via_api=False`、`reason="offline-forced"`、回复包含玩家话头、日志恰好两行、字段严格三键 |
| 局限 | 没有显式传 `fake_chat`；如果代码真的调 API，会因为没 key 抛异常并被降级，但 `reason` 会变成 `api-error:...`，仍然会被这个测试抓住 |

### 5.2 `test_api_is_used_once_then_cooldown`

| 项目 | 内容 |
| --- | --- |
| 防的回归 | 冷却判断失效；同一角色连续两次调用都发请求；时间记录在请求之后导致失败重试烧钱 |
| 怎么构造 | 固定时钟、显式 600 秒冷却、`fake_chat` 记录调用 |
| 断言含义 | 第一次 `via_api=True` / `reason="api"`；第二次 `False` / `"min-interval"`；`calls` 长度 1 |
| 局限 | 时钟固定，不测试"600 秒后恢复"；不测试不同角色各自独立冷却；不测试重启后从 state 文件恢复 |

### 5.3 `test_api_failure_falls_back_to_template`

| 项目 | 内容 |
| --- | --- |
| 防的回归 | 网络/格式异常向上冒泡，弄崩后台线程或主循环；失败后没有本地兜底 |
| 怎么构造 | `broken_chat` 直接 `raise RuntimeError` |
| 断言含义 | `via_api=False`；`reason` 以 `api-error:` 开头 |
| 局限 | 没断言玩家事件仍然写进日志；没断言失败后冷却已生效；没测"空回复"（`ValueError`）也走同一路径 |

### 5.4 `test_build_messages_stable_prefix`

| 项目 | 内容 |
| --- | --- |
| 防的回归 | 有人把动态状态（心情、时间、最近对话）混进第一条 system 消息，导致 prompt 前缀缓存失效、在线成本上升 |
| 怎么构造 | 同一角色、空历史、两个不同玩家台词，比较 `messages[0]` |
| 断言含义 | 第一条 `role="system"` 且 `content` 逐字一致 |
| 局限 | 只比较第一条；不检查第二条是否真的包含动态状态；不检查不同角色的第一条是否不同 |

### 5.5 `test_from_env_defaults_to_no_cooldown`

| 项目 | 内容 |
| --- | --- |
| 防的回归 | 默认冷却被改回 600 秒，玩家聊到第二句就悄悄退回本地模板，看起来像 DeepSeek 没接上 |
| 怎么构造 | `mock.patch.dict(os.environ, {}, clear=False)` 下 `pop("DEEPSEEK_MIN_INTERVAL_SECONDS")`，再 `DeepSeekConfig.from_env()` |
| 断言含义 | `config.min_interval_seconds == 0` |
| 局限 | 没有测显式设 `DEEPSEEK_MIN_INTERVAL_SECONDS=600` 时能读回 600；没有测非法值（如 `"十分钟"`）回退到 0 |

### 5.6 `test_build_messages_does_not_duplicate_current_player_line`

| 项目 | 内容 |
| --- | --- |
| 防的回归 | 当前玩家发言同时出现在"[最近对话]"和 `user` 消息里，模型看到两遍；或 `user` 消息又被套上"玩家说：……"的旧壳 |
| 怎么构造 | 历史里放一条 `speaker="你"`、文本与 `player_text` 相同的"上海在哪？"，调用 `build_messages` |
| 断言含义 | `messages[-1] == {"role": "user", "content": "上海在哪？"}`；`messages[1]["content"]` 不再包含"上海在哪？"；`messages[1]["content"]` 含"现实世界" |
| 局限 | 只测最后一条与当前发言相同的情况；不测历史中间还有同名旧发言时是否保留；不测 `player_text` 为空的分支 |

### 5.7 `test_offline_lines_stay_short_and_skip_mood_narration`

| 项目 | 内容 |
| --- | --- |
| 防的回归 | 离线模板又写成"你问 X 啊……我现在的感觉就是……"或"情绪是 X"这类状态播报；长输入下回复超过 100 字，在大立绘旁被截断 |
| 怎么构造 | 对四位角色各调一次 `greeting_line()`，再用 80 个"你"作为 `player_text`、三种历史长度各调一次 `offline_reply()` |
| 断言含义 | 问候语不含"情绪是"；离线回复长度 ≤ 100；不含"我现在的感觉就是" |
| 局限 | 不做语义自然度评估（那需要人工或模型评审）；只锁长度和两句最典型的模板腔，不保证所有变体都"像真人" |

### 5.8 `test_greeting_does_not_write_log`

| 项目 | 内容 |
| --- | --- |
| 防的回归 | 打开对话框时误走 `say()`，产生日志、甚至调用 API；玩家还没说话就先花钱 |
| 怎么构造 | 离线引擎，调 `greeting()`，检查日志文件不存在 |
| 断言含义 | 返回非空文本；`dialogue.jsonl` 没有被创建 |
| 局限 | 没有直接断言"没调 API"（`greeting` 根本不接收 `chat_fn`，从签名上就杜绝了） |

---

## 6. 和其他文件的配合

| 方向 | 文件 | 约定 |
| --- | --- | --- |
| 我依赖 | `data.py` | `load_characters()` 返回 4 位全新角色 |
| 我依赖 | `dialogue_engine.py` | `DialogueEngine(characters, *, config, force_offline, log_path, state_path, min_interval_seconds, chat_fn, clock)`；`say()` 返回 `Reply`；`greeting()` 返回 `str` |
| 我依赖 | `llm.py` | `DeepSeekConfig(api_key=...)`、`build_messages(character, events, player_text=...)` |
| 我依赖 | `settings.py` | 只通过默认值间接依赖 `DIALOGUE_LOG`、`API_STATE_FILE`、`HISTORY_LIMIT`；测试全部覆盖成临时路径 |
| 我不直接用 | pygame / `game/` | 不需要窗口或 dummy 驱动；但经 `dialogue_engine → settings` 间接依赖 pygame，环境里要装 |
| 我被谁跑 | 开发者 / CI | `python -m unittest discover -s tests` |

`DialogueEngine` 的构造函数参数（`dialogue_engine.py:89-101`）就是为这种测试留的接口：

```python
def __init__(
    self,
    characters,
    *,
    config=None,
    force_offline=None,
    log_path=DIALOGUE_LOG,
    state_path=API_STATE_FILE,
    history_limit=HISTORY_LIMIT,
    min_interval_seconds=None,
    chat_fn=deepseek_chat,
    clock=time.time,
) -> None:
```

**每一个默认值都可以在测试里替换**，这就是"可测试性"的具体样子。它不是抽象概念，而是"这个函数愿不愿意把外部世界（网络、时钟、文件）作为参数交出来"。

---

## 7. 怎么跑 / 怎么调试

在仓库根目录：

```powershell
cd C:\Users\qqh\PygameFishmanTown

# 只跑对话测试
.\.venv\Scripts\python -m unittest tests.test_dialogue -v

# 只跑冷却用例
.\.venv\Scripts\python -m unittest tests.test_dialogue.DialogueEngineTests.test_api_is_used_once_then_cooldown -v

# 全部测试
.\.venv\Scripts\python -m unittest discover -s tests -v
```

这个文件不需要显示器、窗口或 dummy 驱动，普通 CI 容器就能跑；但环境里仍要装好 pygame，因为 `dialogue_engine` 会经由 `settings` 间接导入它（测试文件本身不直接 `import pygame`）。

调试时可能会遇到：

| 现象 | 解释 |
| --- | --- |
| 控制台出现 `[warn] DeepSeek 失败，改用本地模板：模拟断网` | 这是失败降级用例**故意**触发的，不是测试失败 |
| 看不到临时目录 | `tearDown` 已经删了。想观察，临时在 `setUp` 里 `print(self.root)`，或把 `TemporaryDirectory` 换成固定路径（别提交） |
| 中文警告乱码 | PowerShell 编码问题，`chcp 65001` 或 `$env:PYTHONIOENCODING="utf-8"` |
| 第二次运行冷却用例仍然通过 | 正常，临时目录每次都是新的，状态不会残留 |

想亲眼看到日志内容，可以写一个一次性脚本（不要改测试）：

```python
from data import load_characters
from dialogue_engine import DialogueEngine
from pathlib import Path

engine = DialogueEngine(load_characters(), force_offline=True, log_path=Path("tmp_demo.jsonl"))
print(engine.say(load_characters()[0], "今天怎么样？"))
print(Path("tmp_demo.jsonl").read_text(encoding="utf-8"))
```

看完记得删掉 `tmp_demo.jsonl`。

---

## 8. 动手改一改

### 练习 1（简单）：验证冷却跨重启仍然生效

当前冷却用例只用一个引擎。`DialogueEngine._load_api_state()` 会在构造时读 `state_path`，所以第二个引擎应该继承冷却。写：

```python
def test_cooldown_survives_restart(self) -> None:
    calls = []

    def fake_chat(messages, config):
        calls.append(messages)
        return "嗯。"

    engine1 = self._engine(
        force_offline=False,
        config=DeepSeekConfig(api_key="测试-key"),
        chat_fn=fake_chat,
        clock=lambda: 1000.0,
        min_interval_seconds=600,
    )
    engine1.say(self.chen, "第一次")

    engine2 = self._engine(
        force_offline=False,
        config=DeepSeekConfig(api_key="测试-key"),
        chat_fn=fake_chat,
        clock=lambda: 1300.0,        # 只过了 300 秒
        min_interval_seconds=600,
    )
    reply = engine2.say(self.chen, "重启后")

    self.assertFalse(reply.via_api)
    self.assertEqual(reply.reason, "min-interval")
    self.assertEqual(len(calls), 1)
```

再把 `clock` 改成 `1700.0`（过了 700 秒），预测结果会变成 `via_api=True`。跑一遍验证。

### 练习 2（中等）：空台词必须抛 `ValueError`，且不写日志

`say()` 开头：

```python
text = clean_text(player_text)
if not text:
    raise ValueError("玩家台词不能为空")
```

写：

```python
def test_empty_player_text_raises(self) -> None:
    engine = self._engine(force_offline=True)
    with self.assertRaises(ValueError):
        engine.say(self.chen, "   ")
    self.assertFalse((self.root / "dialogue.jsonl").exists())
```

思考：为什么这个 `ValueError` 不在 `try` 里面被降级？因为它发生在"判断能不能调 API"之前，属于**调用方错误**，不是网络故障。测试同时确认了"错误输入不会留下半条日志"。

### 练习 3（进阶）：日志里的坏行必须被跳过

`_load_events()` 会逐行 `json.loads`，坏行 `continue`，字段类型不对也 `continue`。先手写一个混合日志，再构造引擎：

```python
def test_bad_log_lines_are_skipped(self) -> None:
    log = self.root / "dialogue.jsonl"
    log.write_text(
        '{"speaker":"你","text":"旧话","time":"2026-01-01T00:00:00Z"}\n'
        '这不是 JSON\n'
        '{"speaker":"你","text":123,"time":"x"}\n'
        '{"speaker":"阿木","text":"另一句","time":"2026-01-01T00:01:00Z"}\n',
        encoding="utf-8",
    )

    engine = self._engine(force_offline=True)
    texts = [event["text"] for event in engine.recent()]
    self.assertEqual(texts, ["旧话", "另一句"])
```

跑通后回答：如果坏行在文件**最后**，会不会影响下一次启动？如果整个文件都不是 JSON，`recent()` 返回什么？

### 改完之后：两个重构方向

1. **把日志变成可注入的 sink。** 现在引擎直接持有 `log_path` 并自己 `open`。如果抽出一个 `EventLog` 接口（`append(event)` / `recent()`），测试可以用内存列表，完全不需要临时目录，也不会遇到 Windows 文件锁。代价是多一层抽象。
2. **把成本策略抽成纯函数。** `_api_allowed()` 只依赖 `force_offline / api_key / last / now / min_interval`，可以做成独立的 `CostPolicy`，用参数化测试覆盖所有分支（离线、无 key、冷却、允许）。引擎只负责调用策略和执行副作用。这样成本规则的测试会比现在更细，也更容易解释给非程序员听。

---

## 9. 自测题

**Q1.** 为什么 `setUp` 里要用 `TemporaryDirectory`，而不是直接用 `logs/dialogue.jsonl`？

<details>
<summary>答案</summary>

为了隔离。直接用真实路径会污染仓库日志，还会让 `api_state.json` 的冷却状态跨测试、跨运行残留，导致测试顺序依赖和"第二次跑就失败"。临时目录每个测试一份，结束自动删除。

</details>

**Q2.** `DialogueEngine` 为什么允许传 `chat_fn` 和 `clock`？这会不会让生产代码变复杂？

<details>
<summary>答案</summary>

这是依赖注入。`chat_fn` 把"发网络请求"变成可替换的接口，测试可以注入假函数，不联网、不花钱、还能统计调用次数；`clock` 把"现在几点"变成可替换的输入，测试不用真的等 600 秒。默认值仍然是生产实现，所以正常调用方不用改。代价是构造函数多了两个参数，换来的是可测试性。

</details>

**Q3.** `test_api_is_used_once_then_cooldown` 里 `len(calls) == 1` 证明了什么？为什么光看 `second.via_api` 不够？

<details>
<summary>答案</summary>

`via_api=False` 只说明"第二次回复不是 API 来的"，但代码可能仍然发了一次请求、失败了再降级。`calls` 记录的是 `fake_chat` 的真实调用次数，长度 1 才证明"第二次根本没有发请求"，也就是冷却在请求之前就拦住了。

</details>

**Q4.** 为什么日志字段要用 `set(event) == {"speaker", "text", "time"}` 严格比较？

<details>
<summary>答案</summary>

因为日志是跨版本、跨端（Web/回放/统计）的契约。多一个字段或少一个字段都可能让消费方出错。集合比较能同时抓住"少字段"和"偷偷加字段"，比逐个 `assertIn` 更严格。

</details>

**Q5.** 冷却用例里为什么必须显式传 `force_offline=False` 和 `min_interval_seconds=600`？

<details>
<summary>答案</summary>

`force_offline=None` 会读环境变量，开发机和 CI 可能不同；`min_interval_seconds=None` 会用 `DeepSeekConfig` 的默认值 `0`（不冷却），第二次 `say()` 就会再次调用 `fake_chat`，冷却断言直接失效。显式传值让测试不依赖运行环境，结果可重复。`force_offline=False` 还确保"有 key 时真的允许调用"这条分支被走到。

</details>

**Q6.** `test_from_env_defaults_to_no_cooldown` 为什么不能直接 `assertEqual(DeepSeekConfig.from_env().min_interval_seconds, 0)`？`test_build_messages_does_not_duplicate_current_player_line` 里为什么要同时断言 `messages[-1]`、`messages[1]` 和"现实世界"？

<details>
<summary>答案</summary>

如果开发机或 CI 碰巧设了 `DEEPSEEK_MIN_INTERVAL_SECONDS=600`，`from_env()` 会读到 600，不清理环境变量的断言就会随环境漂移；`mock.patch.dict` + `pop` 把这条变量临时摘掉并在测试后恢复，才真正测到默认值。消息用例的三条断言分别守三件事：`messages[-1]` 确认当前玩家原话只以 `user` 消息出现且不带旧壳；`messages[1]` 不包含这句话确认历史已去重，模型不会看到两遍；"现实世界"确认动态提示允许模型聊镇外常识，不会把"上海在哪"硬扯回潮汐和鱼摊。只测其中一条都会留下回归口子。

</details>

---

## 10. 一页速查

```text
tests/test_dialogue.py 的职责：
  证明对话引擎"离线不花钱、冷却不重复花钱、失败能降级、日志格式稳定"

隔离三件套：
  TemporaryDirectory     日志/状态不落地到真实目录
  force_offline=True/False  不受环境变量影响
  chat_fn + clock        不联网、不等待

八个用例：
  离线          via_api=False, reason=offline-forced, 两条日志, 三字段
  冷却（显式 600） 第一次 api, 第二次 min-interval, calls 只 1 次
  失败降级      reason 以 api-error: 开头
  前缀稳定      messages[0] 逐字一致（prompt 缓存）
  默认不冷却    from_env() 在不设环境变量时 min_interval_seconds=0
  发言去重      messages[-1] 是玩家原话；历史不再重复；提示含"现实世界"
  离线台词      greeting 不含"情绪是"；三档历史下 offline_reply ≤100 字且不含"我现在的感觉就是"
  招呼          greeting 不创建日志文件

关键注入点：
  DialogueEngine(..., log_path=, state_path=, chat_fn=, clock=, min_interval_seconds=)

跑：
  .\.venv\Scripts\python -m unittest tests.test_dialogue -v

坑：
  - 不换日志路径 → 污染真实 logs/ 和冷却状态
  - 不显式 force_offline → 测试随环境漂移
  - 用真 deepseek_chat → 慢、贵、不稳定
  - 用真 time.time() → 冷却测试没法等
  - 冷却用例忘了显式 min_interval_seconds=600（默认 0 会真的再请求）
  - 默认值用例不清理 DEEPSEEK_MIN_INTERVAL_SECONDS → 结果随环境漂移
```

---

上一篇：[`14-tests-test_map.md`](14-tests-test_map.md) · 下一篇：[`16-tests-test_input.md`](16-tests-test_input.md)——输入法开关的状态机怎么测。
