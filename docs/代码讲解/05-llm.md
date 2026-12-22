# `llm.py`：把角色设定变成一句台词

> 文件位置：`llm.py` · 485 行 · 难度：★★★☆☆
>
> 前置阅读：[`02-settings.md`](02-settings.md)（环境变量和路径的思路）、[`03-characters-model.md`](03-characters-model.md)（`Character` 的字段）。[`04-data.md`](04-data.md) 可以稍后再读，但至少要知道四位居民的数据都在那里。
>
> 读完后你应该能回答：
> - 一次"NPC 回一句"在发出去之前，被拼成了什么样的 JSON？
> - 为什么这个 485 行的文件里一行 `import pygame` 都没有？这换来了什么？
> - 第一条 system 消息为什么必须逐字不变？
> - 没有 API Key 时，那句听起来还挺像角色的台词是从哪来的？

---

## 0. 一句话定位

**`llm.py` 是"怎么说话"的全部逻辑：把角色卡和最近对话拼成 messages，用标准库发一次 HTTP，失败就用本地模板凑一句，最后统一成 `{speaker, text, time}` 事件。**

它不画任何东西，也不知道窗口多大。删掉它，`dialogue_engine.py` 就没有后端可调；连走近 NPC 时的第一句招呼也没了，因为 `greeting_line()` 也住在这个文件里。

这个文件只做四件事，开头第 3–8 行自己就列了出来：

1. 拼 messages；
2. 发请求；
3. 失败 / 没 key / 冷却中时生成本地台词；
4. 产出格式统一的事件。

注意这里没有"什么时候该调用"——那是 `dialogue_engine.py` 的成本闸门。`llm.py` 只回答"怎么调用"和"调用不了怎么办"。

---

## 1. 它在整个游戏里的位置

```
data.py
  │  造出 Character（人设、心情、经历）
  ▼
dialogue_engine.say()
  │  手里有 self.events（最近对话）
  ├──────────────► build_messages(character, events, player_text=...)
  │                        │
  │                        ▼
  │                 [ system(稳定卡),
  │                   system(动态状态),
  │                   system(对话对象)?,
  │                   user(玩家说 / 请开口) ]
  │                        │
  │                        ▼
  │                 deepseek_chat(messages, config)
  │                        │  urllib POST（阻塞，最多 20 秒）
  │              ┌─────────┴─────────┐
  │           成功                  失败 / 没 key
  │              │                     │
  │              ▼                     ▼
  │        clean_text()          offline_reply()（本地模板）
  │              └─────────┬───────────┘
  │                        ▼
  │                  make_event(NPC, text)
  │                        │
  │                        ▼
  └────────────────► {"speaker": ..., "text": ..., "time": ...}
```

再往外一层：

```
game/world.py  ──后台线程──►  dialogue_engine.DialogueEngine.say()
                                      │
                                      └──►  llm.py（本篇）
game/ui.py     ◄── Reply.text ────────┘
```

`llm.py` 的依赖非常干净：只 import 标准库（第 26–35 行）和 `characters.model`（第 37–41 行）。它**不 import `settings.py`**，这不是疏忽，下面 4.2 会讲原因。

---

## 2. 读之前必须懂的 6 个概念

### 2.1 Chat Completions 的 `messages` 是什么

大模型的接口不是"传一段字符串"，而是传一个**消息数组**，每条有 `role` 和 `content`：

| role | 谁在说 | 在本作里放什么 |
| --- | --- | --- |
| `system` | 规则 / 设定，模型应当服从 | 角色卡、当前状态、输出要求 |
| `user` | 用户（这里是玩家） | "玩家说：今天鱼多吗？" |
| `assistant` | 模型之前的回答 | 本作**不显式构造**，历史放在 system 的"[最近对话]"里 |

`deepseek_chat()` 把整个数组原样塞进 `payload["messages"]`（第 130 行），服务端按顺序读。

### 2.2 阻塞调用与后台线程

`urllib.request.urlopen(...)` 是同步的：这行代码会一直停在那里，直到服务器返回、超时或报错。默认超时 20 秒（第 70 行）。

如果它在 pygame 主循环里执行，这 20 秒窗口完全不响应，Windows 会给标题栏加上"未响应"。所以 `dialogue_engine` 把它放进后台线程。**`llm.py` 只负责"这个函数是阻塞的"，不负责"谁来开线程"。**

### 2.3 前缀缓存（prompt caching）

DeepSeek / OpenAI 兼容服务会缓存**相同前缀**的 prompt：下一次请求如果开头逐字一致，这部分可以复用，更快也更便宜。

这就解释了 `build_messages` 的一条硬规则：

> 第一条 system 消息永远是 `render_stable_card(character)`，逐字不变；所有会变的东西（心情、目标、最近对话）都放在它后面。

反过来，如果你在 prompt 最前面加一句"现在是 12:03"，缓存每分钟失效一次。

### 2.4 `frozen dataclass`

```python
@dataclass(frozen=True)
class DeepSeekConfig:
```

`frozen=True` 让实例创建后不能赋值：

```python
config.model = "别的"   # FrozenInstanceError
```

好处是"配置"在整个进程里不会被某个函数半路改掉。要改就 `dataclasses.replace(config, model=...)` 造一个新对象。

### 2.5 环境变量是进程级配置

API Key 不能写进代码（会跟着 git 提交出去）。惯例是从环境变量读：

```powershell
$env:DEEPSEEK_API_KEY = "sk-..."
```

`from_env()` 就是把这些变量翻译成一个 `DeepSeekConfig`。它的另一个好处是：**测试和 CI 不用改代码，只要不设变量，就自动走离线。**

### 2.6 事件契约与 JSONL

一条对话事件严格只有三个字段：

```json
{"speaker":"你","text":"今天鱼多吗？","time":"2026-12-10T04:00:00Z"}
```

- `speaker` 是显示名（`"你"` 或 `"陈海生"`），不是角色 id；
- `text` 是**单行**字符串；
- `time` 是 UTC 的 ISO 字符串。

JSONL 是"一行一个 JSON"的文本格式：只能追加，断电最多坏最后一行，用记事本就能看。第 212–214 行的 `event_to_jsonl()` 负责把事件压成这种一行。

---

## 3. 代码地图

| 行号 | 内容 | 一句话 |
| --- | --- | --- |
| 1–22 | 模块 docstring | 四件事、为什么和 pygame 分开、成本控制 |
| 24–35 | 标准库 import | json / os / re / time / Counter / dataclass / datetime / typing / urllib |
| 37–41 | 项目内 import | 只依赖 `characters.model` 的三个名字 |
| 43–47 | 默认常量 | 模型、base_url、历史上限、温度、max_tokens |
| 49–50 | 类型别名 | `Event`、`ChatFn` |
| 53–54 | `DeepSeekError` | 所有 API 失败的统一出口 |
| 57–104 | `DeepSeekConfig` | frozen 配置 + `from_env()` |
| 107–112 | `_chat_completions_url()` | 补全 `/chat/completions` |
| 115–167 | `deepseek_chat()` | 真正发 HTTP、解析、清洗 |
| 170–179 | `clean_text()` | 压成单行、去首尾引号 |
| 182–187 | `clip()` | 按字符数截断 |
| 190–209 | `make_event()` | 造严格三字段事件 |
| 212–214 | `event_to_jsonl()` | 一条一行 |
| 217–219 | 分隔注释 | Prompt 拼装区 |
| 222–235 | `summarize_events()` | 本地摘要，不花钱 |
| 238–250 | `compact_context()` | 老的做摘要、近的留原文 |
| 253–259 | `_format_recent_events()` | 把事件排成"谁：说了什么" |
| 262–339 | `build_messages()` | 稳定前缀 + 动态状态 + user |
| 342–344 | 分隔注释 | 本地模板区 |
| 346–354 | `_QUIRK_FLAVORS` | 怪癖关键词 → 风格句 |
| 357–364 | `_quirk_flavor()` | 在怪癖里做一次轻量正则匹配 |
| 367–462 | `offline_reply()` | 离线时拼一句角色台词 |
| 465–485 | `greeting_line()` | 走近时的免费招呼 |

---

## 4. 逐段讲解

### 4.1 第 1–22 行：把"成本"写在文件最上面

docstring 里有两段很值得学。

第一段解释**为什么拆出来**（第 10–14 行）：可以不开窗口测对话；以后能接到 Web 或命令行；读代码时不被 Surface、Rect 打断。

第二段直接列成本控制（第 16–21 行）：

```
- 没有 DEEPSEEK_API_KEY：永远走本地模板，0 token。
- 设置 FISHERMAN_OFFLINE=1：强制本地模板。
- 同一个角色 10 分钟内只允许真实调用一次（在 dialogue_engine.py 里判断）。
- 本地模板不是"通用废话"，它会读取角色的心情、目标、说话风格和最近经历。
```

这四行是整本书里"如何在设计阶段就把钱看住"的样本。注意第三条明确写了"在 dialogue_engine.py 里判断"——`llm.py` 不越权做闸门。

### 4.2 第 24–41 行：没有 pygame 的 import 列表

```python
import json
import os
import re
import time
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Sequence
from urllib import error as urlerror
from urllib import request as urlrequest

from characters.model import (
    Character,
    render_dynamic_state,
    render_stable_card,
)
```

这几行就是"这一层不导入 pygame"的证据。它带来三个具体好处：

1. **可测试**：单独 import `llm` 不需要 SDL、显示器或音频设备，`build_messages` / `offline_reply` 可以直接在 REPL 里跑。（`tests/test_dialogue.py` 因为还测引擎，会经由 `dialogue_engine → settings` 间接 import pygame；但那只要求装好包，不需要开窗口。）
2. **可移植**：同一套 prompt 和模板可以接到命令行工具或 Web 后端，只要换掉"谁来调用"。
3. **读起来不串台**：你在这里只需要想字符串和 HTTP，不用同时想 Rect 和 Surface。

> **为什么它不 import `settings.py`？**
> 从代码看，最可能的原因是：`settings.py` 第 21 行有 `import pygame`。`llm.py` 只需要"历史上限 20"这类默认值，如果为了这个去 import settings，就会把 pygame 一并拖进来，失去"纯逻辑层"的意义。所以第 45 行自己写了一份 `DEFAULT_HISTORY_LIMIT = 20`。这是**用一点点重复换依赖干净**，不是忘记复用。

`from __future__ import annotations`（第 24 行）让函数注解延迟求值。但要注意：它**管不到下面第 50 行的类型别名赋值**，那是运行时真正执行的语句。

### 4.3 第 43–54 行：常量、类型别名、异常

```python
DEFAULT_MODEL = "deepseek-flash"
DEFAULT_BASE_URL = "https://api.deepseek.com"
DEFAULT_HISTORY_LIMIT = 20
DEFAULT_TEMPERATURE = 0.8
DEFAULT_MAX_TOKENS = 180

Event = dict[str, str]
ChatFn = Callable[[list[dict[str, str]], "DeepSeekConfig"], str]
```

`Event` 只是一个**别名**，不是 `TypedDict`：它不会在运行时检查键，也不会阻止你塞第四个字段。真正的检查发生在两个边界——`make_event()` 只造三个键，`_load_events()` 只收三个键。

`ChatFn` 描述"聊天函数"的形状：收 `(messages, config)`，返回 `str`。它存在的意义是**依赖注入**：测试里可以传一个假的聊天函数，不联网也能验证闸门和降级。

注意 `"DeepSeekConfig"` 外面的引号。`ChatFn = ...` 是普通赋值，Python 会立刻求值右边；此时 `DeepSeekConfig` 类还没定义（第 57 行才定义），不加引号就是 `NameError`。加引号后 `typing` 会把它存成前向引用，稍后再解析。

```python
class DeepSeekError(RuntimeError):
    """DeepSeek 调用失败。调用方应该降级到本地模板，而不是让游戏崩溃。"""
```

为什么要自定义异常，而不是直接让 `URLError` 冒出去？

- 调用方只需要认一种异常，不用分别处理 HTTP、超时、JSON 格式；
- 异常名字本身就说明了应对策略：**降级，不是崩溃**；
- 以后换供应商（OpenAI、本地 Ollama），上层代码不用改 catch 的分支。

它继承 `RuntimeError`，所以任何"宽泛地 catch Exception"的代码仍然能兜住它。

### 4.4 第 57–104 行：配置与 `from_env()`

字段一共七个（第 65–72 行）：

| 字段 | 默认 | 用途 |
| --- | --- | --- |
| `api_key` | `None` | 没有就走离线 |
| `base_url` | `https://api.deepseek.com` | 也可指向代理 / 兼容网关 |
| `model` | `deepseek-flash` | 请求里的 `model` |
| `temperature` | `0.8` | 0 最稳，越高越飘 |
| `max_tokens` | `180` | 单次回复上限，也是成本上限 |
| `timeout_seconds` | `20.0` | 网络阻塞的最长时间 |
| `min_interval_seconds` | `600` | 冷却；实际由 `DialogueEngine` 执行 |

```python
@property
def enabled(self) -> bool:
    return bool(self.api_key)
```

`enabled` 只回答"有没有 key"，不回答"现在能不能调用"。后者还要看强制离线和冷却，属于引擎的事。

`from_env()` 有几个细节：

```python
api_key = os.getenv("DEEPSEEK_API_KEY") or os.getenv("API_KEY") or None
```

用 `or` 串联别名：空字符串也会被当成"没有"，最后落到 `None`。`base_url`、`model` 同理。

两个数字字段都用 `try` 兜底，而不是让程序在启动时崩：

```python
try:
    min_interval = max(0, int(os.getenv("DEEPSEEK_MIN_INTERVAL_SECONDS", "600")))
except ValueError:
    min_interval = 600

try:
    timeout = max(3.0, float(os.getenv("DEEPSEEK_TIMEOUT_SECONDS", "20")))
except ValueError:
    timeout = 20.0
```

- `int("十分钟")` 会抛 `ValueError`，兜底回 600；
- `max(0, ...)` 防止有人写负数，把冷却变成"永远允许"；
- `max(3.0, ...)` 防止超时写成 0，导致请求必然失败；
- 注意这里**没有**对环境变量做去空格，`" 600 "` 会让 `int()` 失败并静默回到默认值。这是可以接受的保守行为。

`from_env()` 只设置了 api_key / base_url / model / 冷却 / 超时，**没有**从环境变量读 temperature 和 max_tokens。想改这两个，目前只能改代码或自己构造 `DeepSeekConfig`。

### 4.5 第 107–112 行：URL 到底补不补

```python
def _chat_completions_url(base_url: str) -> str:
    """允许用户把 base_url 写成 `https://api.deepseek.com` 或完整 endpoint。"""
    base = base_url.rstrip("/")
    if base.endswith("/chat/completions"):
        return base
    return f"{base}/chat/completions"
```

三种输入的结果：

| 输入 | 输出 |
| --- | --- |
| `https://api.deepseek.com` | `https://api.deepseek.com/chat/completions` |
| `https://api.deepseek.com/` | 同上（`rstrip` 去掉斜杠） |
| `https://api.deepseek.com/chat/completions/` | 去掉尾斜杠后命中，返回 `.../chat/completions` |
| `https://网关/v1` | `https://网关/v1/chat/completions` |

这个函数让"复制粘贴官方 base_url"和"复制粘贴完整 endpoint"都不会出错。局限是它只认这一种后缀；如果网关的路径是 `/v1/chat/completions?api-version=...`，就会拼错。遇到这种情况，把完整 URL 写进 `DEEPSEEK_BASE_URL` 也救不了，需要改代码。

### 4.6 第 115–167 行：`deepseek_chat()`，一次真正的 HTTP

这是全文件唯一会花钱的函数。

**第一步：没有 key 直接拒绝。**

```python
if not config.api_key:
    raise DeepSeekError("未配置 DEEPSEEK_API_KEY / API_KEY")
```

它不返回空字符串，而是抛异常。因为"没有 key"是配置问题，应该显式暴露；引擎会在闸门阶段就拦住，正常不会走到这里。

**第二步：payload。**

```python
payload = {
    "model": config.model,
    "messages": messages,
    "temperature": config.temperature,
    "max_tokens": config.max_tokens,
    "stream": False,
}
```

| 字段 | 含义 | 改了会怎样 |
| --- | --- | --- |
| `model` | 用哪个模型 | 写错会 400 / 404 |
| `messages` | 完整对话数组 | 结构错会 400 |
| `temperature` | 采样随机性 | 调低更稳定，调高更容易跑题 |
| `max_tokens` | 最多生成多少 token | 太小会半句截断，太大成本上限变高 |
| `stream` | 是否流式返回 | 本作必须 `False`，否则返回的是一串 SSE 文本，`json.loads` 会失败 |

**第三步：构造请求。**

```python
request = urlrequest.Request(
    _chat_completions_url(config.base_url),
    data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
    headers={
        "Content-Type": "application/json",
        "Authorization": f"Bearer {config.api_key}",
    },
    method="POST",
)
```

两个容易忽略的点：

- `ensure_ascii=False` 让中文以 UTF-8 直接发出去，而不是 `\u4f60\u597d`。服务端两种都认，但前者体积小、抓包可读。
- `Authorization` 是 `Bearer ` 加 key，注意中间那个空格。少了它就是 401。

**为什么不用 `openai` SDK 或 `requests`？**

| 方案 | 好处 | 代价 |
| --- | --- | --- |
| `urllib`（本作） | 零依赖，能看到 HTTP 原貌，异常直接 | 要自己拼 JSON、自己处理超时和重试 |
| `requests` | 写法短 | 多装一个包；离线环境/新手多一步 |
| `openai` SDK | 自动重试、流式、类型 | 依赖最重，隐藏了"请求到底长什么样" |

这是一个教学项目的合理取舍：**让读者看见请求本身**。真实生产项目里，SDK 的重试和超时管理通常更省心。

**第四步：异常分诊。**这是全函数最值得逐行读的地方。

```python
try:
    with urlrequest.urlopen(request, timeout=config.timeout_seconds) as response:
        body = response.read().decode("utf-8")
except urlerror.HTTPError as exc:
    detail = exc.read().decode("utf-8", "replace")[:300]
    raise DeepSeekError(f"DeepSeek HTTP {exc.code}: {detail}") from exc
except (urlerror.URLError, TimeoutError, OSError) as exc:
    raise DeepSeekError(f"DeepSeek 网络错误: {exc}") from exc
```

| 异常 | 什么时候出现 | 处理 |
| --- | --- | --- |
| `HTTPError` | 服务器回了 4xx / 5xx（401、402、429、500） | 读出响应体前 300 字符，带状态码抛出 |
| `URLError` | DNS 失败、连接被拒、TLS 失败 | 归为"网络错误" |
| `TimeoutError` | 超过 `timeout_seconds` | 同上 |
| `OSError` | 连接被重置、管道断开等底层错误 | 同上 |

**顺序不能反。** `HTTPError` 是 `URLError` 的子类；如果先写 `except URLError`，401 会被当成"网络错误"，服务端返回的"余额不足 / key 无效"就被吞掉了。

`exc.read()` 能用，是因为 `HTTPError` 同时是一个可读的响应对象。`decode(..., "replace")` 防止错误页不是合法 UTF-8 时二次崩溃。

**第五步：解析。**

```python
try:
    data = json.loads(body)
    content = data["choices"][0]["message"]["content"]
except (ValueError, KeyError, IndexError, TypeError) as exc:
    raise DeepSeekError("DeepSeek 返回格式异常") from exc
```

`json.JSONDecodeError` 是 `ValueError` 的子类，所以一个 `ValueError` 就够。`KeyError` 对应字段缺失，`IndexError` 对应 `choices` 为空，`TypeError` 对应 `content` 是 `None` 之类。

**第六步：清洗 + 空检查。**

```python
text = clean_text(content)
if not text:
    raise DeepSeekError("DeepSeek 返回了空台词")
return text
```

为什么不直接 `return content`？

- 模型可能返回多行、带引号、带前后空白；
- 有些兼容网关在触发内容过滤时返回 `content: ""`，空台词进对话框会变成"对方看着你，一言不发"；
- 抛成 `DeepSeekError` 后，上层统一降级成本地模板，玩家至少能听到一句话。

> **再次强调：这个函数是阻塞的。** `urlopen` 这一行可能停 20 秒。主线程调用 = 窗口卡死 20 秒。`dialogue_engine.py` 的 docstring 和 `game/world.py` 的 `threading.Thread` 就是为这件事存在的。

### 4.7 第 170–187 行：单行化与截断

```python
def clean_text(value: object) -> str:
    if not isinstance(value, str):
        return ""
    normalized = " ".join(value.split())
    return normalized.strip().strip('"“”「」').strip()
```

逐句看：

- `not isinstance(value, str)`：模型返回 `None`、数字、对象时统一变空串。参数类型标的是 `object` 而不是 `str`，就是因为它要接住"不确定是什么"的东西。
- `value.split()` 不带参数，会按**任意空白**切分：空格、`\n`、`\t`、全角空格 `\u3000` 都算。然后 `" ".join(...)` 用半角空格拼回去。效果是"所有硬换行和连续空白都压成一个空格"。
- `.strip()` 去前后空白。
- `.strip('"“”「」')` 会从两端反复剥掉这些引号字符，所以 `「“你好”」` 会变成 `你好`。它**不**处理英文单引号 `'`、书名号 `『』`，也不动句子中间的引号。

为什么必须压成一行？对话框虽然会按像素自动换行（`game/ui.py:53` 的 `wrap_text`），但它把 `\n` 当**强制分段**：模型如果返回"嗯。\n\n海风不错。"，你会得到一行半截 + 一个空行，排版很参差。另外事件要写进 JSONL，一条事件必须占一行。入口处统一压平，后面所有环节都省心。

```python
def clip(text: str, limit: int) -> str:
    text = " ".join(str(text).split())
    if len(text) <= limit:
        return text
    return text[: max(1, limit - 1)].rstrip() + "…"
```

`clip` 先做同样的空白压缩，再按 **字符数** 截。中文一个字算一个字符，不像字节那样一个汉字算三个。超长时保留 `limit-1` 个字符再加一个省略号，所以结果通常是 `limit` 个字符。

边界：`limit=1` 时会得到 `text[:1] + "…"`，也就是 2 个字符，超过了 1。这个函数在项目里只被 `24/80/150` 这样的值调用，碰不到这个边界；如果你要复用，记得 `limit >= 2`。

### 4.8 第 190–214 行：事件是这一层的产品

```python
def make_event(
    speaker: str,
    text: str,
    *,
    clock: Callable[[], float] = time.time,
) -> Event:
    cleaned = clean_text(text)
    if not cleaned:
        raise ValueError("事件台词不能为空")
    created = datetime.fromtimestamp(clock(), tz=timezone.utc)
    return {
        "speaker": speaker,
        "text": cleaned,
        "time": created.isoformat(timespec="seconds").replace("+00:00", "Z"),
    }
```

几个设计决定：

- **严格三个字段**：返回的是新建字典，调用方没办法顺手塞 `mood`、`via_api` 进来。日志格式因此稳定。
- **`clock` 可注入**：默认 `time.time`，测试里可以传 `lambda: 0`，得到确定的时间字符串。这和 `DialogueEngine(clock=...)` 是同一套思路。
- **UTC + ISO + `Z`**：`fromtimestamp(..., tz=timezone.utc)` 保证不受本机时区影响；`isoformat(timespec="seconds")` 精确到秒；`.replace("+00:00", "Z")` 换成 Web 更常见的写法。结果是 `2026-12-10T04:00:00Z`。
- **为什么 `time` 是字符串**：`datetime` 不能直接 `json.dumps`；字符串跨语言、跨进程都好传；按字典序排也等于按时间排（同一时区格式下）。代价是精确到秒，同一秒内的两条事件时间相同——**顺序要靠文件里的行序，不要靠 `time` 字段排序。**
- **只校验 `text`**：`speaker` 传空字符串也会被接受。这是信任调用方的选择；`_load_events` 那边只校验类型，不校验非空。

```python
def event_to_jsonl(event: Event) -> str:
    return json.dumps(event, ensure_ascii=False, separators=(",", ":"))
```

- `ensure_ascii=False`：日志里直接是"今天鱼多吗？"，不是 `\u4eca\u5929...`，用记事本能读。
- `separators=(",", ":")`：去掉 `json.dumps` 默认的 `", "` 和 `": "` 空格。一行一条，体积小，肉眼仍然能读。
- 结果不带换行；换行由调用方 `handle.write(... + "\n")` 补（`dialogue_engine.py:266`）。这样函数本身只负责"一条"，不负责"追加"。

### 4.9 第 222–259 行：不花钱的摘要

历史长了会烧 token，但"把老对话全带上"通常没必要。`summarize_events` 用纯本地计算做压缩：

```python
counts = Counter(event.get("speaker", "未知") for event in events)
speakers = "、".join(f"{name} {count} 次" for name, count in counts.most_common(4))
snippets = " / ".join(
    f"{event.get('speaker', '?')}：{clip(event.get('text', ''), 24)}"
    for event in events[-3:]
)
return f"更早的 {len(events)} 条对话中，{speakers}；片段：{snippets}。"
```

它输出类似：

```
更早的 14 条对话中，你 8 次、陈海生 5 次、林小满 1 次；片段：你：今天鱼多吗 / 陈海生：潮水…… / 你：那明天呢。
```

关键点：

- **没有第二次 API 调用**。摘要不是"再问一次模型"，而是数数 + 截三个片段。
- `Counter.most_common(4)` 只列前四名，防止角色多时摘要膨胀。
- 片段只取最后三条，每条截 24 字。
- 这不是"语义摘要"，会丢信息；但它足够让模型知道"之前聊过什么、谁话多"。

`compact_context` 决定"哪些留原文"：

```python
safe_limit = max(1, int(limit))
all_events = list(events)
if len(all_events) <= safe_limit:
    return None, all_events
older = all_events[:-safe_limit]
recent = all_events[-safe_limit:]
return summarize_events(older), recent
```

- 不超过上限：`(None, 全部)`，调用方就不加摘要段。
- 超过上限：老的做摘要，近的 `limit` 条留原文。
- `limit` 是**事件条数**，不是 token 数。20 条短句和 20 条长句差别很大，这是这个方案最粗糙的地方。
- `max(1, int(limit))` 防止 0 或负数导致 `[-0:]` 取到全部这种意外。

`_format_recent_events` 把事件排成模型好读的文本：

```python
if not events:
    return "（还没人开口，码头只有潮声。）"
return "\n".join(
    f"{event.get('speaker', '?')}：{clip(event.get('text', ''), 80)}"
    for event in events
)
```

单条截 80 字。这里的 `\n` 是**prompt 内部的换行**，完全没问题——我们要求的是"模型输出"单行，不是"发给模型的文本"单行。这两个概念经常被混淆。

### 4.10 第 262–339 行：`build_messages()`，缓存友好的拼装

这是全文件的核心。结构如下：

```
[0] system  render_stable_card(character)          ← 永远逐字不变
[1] system  动态状态 + 最近经历 + 场景 + 摘要 + 最近对话 + 输出要求
[2] system  [对话对象]（仅玩家主动说话时）
[3] user    "玩家说：..." 或 "现在轮到你开口..."
```

**第一条：稳定卡。**

```python
stable_card = render_stable_card(character)
```

`characters/model.py:114` 的 `render_stable_card` 只取不随对话变化的东西：姓名、年龄、性别、职业、家乡、Big Five、价值观、说话风格、学历、最近 5 条人生经历。它**刻意不含** `state`（心情、位置、目标）。

**第二条：所有会变的东西。**

```python
dynamic_lines = [
    render_dynamic_state(character),
    f"[最近经历] {latest_life_event}",
    f"[此刻场景] 你正在{character.state.location or '渔夫镇'}，玩家走到了你面前。",
]
if summary:
    dynamic_lines.append(f"[较早对话摘要] {summary}")
dynamic_lines.extend([
    "[最近对话]",
    _format_recent_events(recent),
    "[这次开口的要求]",
    "只输出一句中文台词，像在渔夫小镇里随口说话。",
    "不要旁白、不要加引号、不要解释设定，也不要复述角色卡。",
    "台词要能听出你的说话风格、当前心情和最近经历，控制在 100 字以内。",
])
```

顺序有讲究：

1. 先状态（模型最先要知道"我现在什么心情"）；
2. 再摘要（如果有）；
3. 再最近对话（越近越靠后，符合"近因"）；
4. 最后才是输出要求（紧挨着 user 消息，约束力最强）。

`latest_life_event` 取 `character.life_events[-1].description`，没有经历时给一句"最近没有特别的事。"

**为什么这样能省钱？**

服务端缓存的单位是 token 前缀。第一条 system 逐字不变，第二条每次对话都可能变。于是每次请求至少能命中"第一条 system 的全部 token"这段前缀。角色卡越长，省得越多。

反例（会破坏缓存）：

```python
# 不要这样
messages = [{"role": "system", "content": f"现在是 {datetime.now()}。\n" + stable_card}]
```

时间每秒都变，前缀永远不命中；而且模型并不需要知道真实时间。

**玩家主动说话的分支。**

```python
if player_text:
    messages.append({"role": "system", "content": "[对话对象] 玩家（刚来镇上的渔夫）正在直接和你说话。只回应玩家，不要旁白、不要解释设定。"})
    messages.append({"role": "user", "content": f"玩家说：{player_text}\n请用一句中文台词回应，保持你的说话风格、当前心情和最近经历，100 字以内。"})
else:
    messages.append({"role": "user", "content": f"现在轮到你（{character.identity.name}）开口，只说这一句。"})
```

- 有玩家台词：加一条 system 明确"对话对象是谁"，再用 user 把玩家的话原样放进去。
- 没有玩家台词：只给一句"轮到你开口"，用于 NPC 自言自语或主动搭话的场景。目前游戏里主要走的是有 `player_text` 的分支。

**一个值得注意的重复**：`say()` 会先把玩家事件追加进 `self.events`，再调用 `build_messages`。所以玩家这句话会同时出现在"[最近对话]"和最后的 user 消息里。

这不是 bug：

- "[最近对话]"让模型看到**对话流**（上一句是谁说的、气氛如何）；
- user 消息是**这次必须回应的指令**，权重更高。

代价是十几到几十个 token。如果你在意，可以在构造 recent 时排除最后一条玩家事件，但要想清楚"模型还能不能理解上下文"。

**输出要求为什么要写三行？**

模型的默认行为是" helpful assistant "：它会解释、会加旁白、会写"（他抬起头）"。三行要求分别封死：

1. 只输出一句中文台词；
2. 不要旁白、引号、设定解释、角色卡复述；
3. 长度和风格约束。

即使这样，仍然需要 `clean_text` 兜底——**prompt 是请求，不是保证。**

### 4.11 第 346–462 行：没有网络时，台词从哪来

本地模板不是随机句库。它读取角色数据，按规则拼装。

**怪癖映射。**

```python
_QUIRK_FLAVORS = (
    (r"潮汐|鱼汛", "潮水有涨有落，话也一样，急不得。"),
    (r"吆喝|掰手指", "哎——账要慢慢算，话也得说清楚。"),
    (r"榫卯|木料", "话跟榫头一样，卡准了才牢。"),
    (r"光影|颜色", "这事有点像逆光，乍看糊，退半步才看清。"),
    (r"哼", "哼。"),
)
```

`_quirk_flavor` 把角色的 `quirks` 列表拼成一个字符串，然后用 `re.search` 找第一个命中的模式：

```python
for pattern, flavor in _QUIRK_FLAVORS:
    if re.search(pattern, quirks):
        return flavor
return ""
```

- 顺序敏感：陈海生的怪癖是"爱用潮汐和鱼汛打比方"和"开口前习惯先哼一声"，先命中"潮汐|鱼汛"，所以用潮水那句，而不是"哼。"
- 只做很轻的匹配，不追求覆盖所有角色；没命中就返回空串，句子照样成立。
- `re.search` 不是 `re.match`：模式可以出现在字符串中间。

**选择哪一句。**

```python
index = (len(recent_events) + sum(ord(ch) for ch in character.id)) % 3
```

三种变体（0/1/2）由这个下标选。它由两部分组成：

- `sum(ord(ch) for ch in character.id)`：角色 id 的字符码之和。同一个角色永远得到同一个偏移，不同角色大概率不同。
- `len(recent_events)`：历史长度也参与下标计算。

于是：**同样的角色 + 同样的历史长度 + 同样的输入，永远得到同一句。** 这就是为什么离线台词可以被测试断言，也不会每帧刷新时乱跳。随着对话进行，事件每次加 2 条，`% 3` 的结果按 2 循环，所以台词会换，但不是随机换。

**话题开头。**

```python
if player_text:
    ask = clip(player_text, 14)
    topic_variants = [f"你问“{ask}”啊", f"“{ask}”这话", f"说到“{ask}”"]
elif last:
    topic_variants = [...]
else:
    topic_variants = ["码头上还没什么动静", ...]
```

优先级：玩家刚说话 > 最近有别人说话 > 什么都没发生。玩家的话截到 14 字，避免开头太长。

**语气 opener。**

```python
tone_open = {
    "blunt": "直说吧，",
    "warm": "你问这个，我就直说啦——",
    "sarcastic": "呵，",
    "neutral": "嗯，",
}.get(style.tone, "嗯，")
```

数据里只该出现这四种 `tone`；出现别的值时用 `"嗯，"` 兜底。

**长度分档。**

| `style.length` | 风格 | 模板长度 |
| --- | --- | --- |
| `terse` | 短句、断句多 | 两句以内 |
| `normal` | 三句左右 | 会带上 goal |
| `verbose` | 长句、比喻多 | 三到四句，带"想一层""调匀颜色"这类铺陈 |

最后：

```python
return clip(variants[index], 150)
```

上限 150 字。比 prompt 里要求的"100 字以内"宽一点——模板是死拼出来的，截到 100 容易把"目标"或"最近经历"整段切掉。对话框能自动换行，150 字仍可读。

### 4.12 第 465–485 行：`greeting_line()`，永远免费

```python
def greeting_line(character: Character) -> str:
    mood = character.state.mood or "平静"
    goal = (character.state.current_goal or "手头的事").rstrip("。")
    style = character.personality.speech_style
    pronoun = "她" if character.identity.gender == "女" else "他"

    if style.length == "terse":
        return f"（{pronoun}看了你一眼，情绪是{mood}。）有事？我正惦记着{goal}。"
    if style.length == "verbose":
        return (
            f"（{pronoun}把手里的东西放下。）你来得正好。我这两天{mood}，"
            f"脑子里一直绕着{goal}。"
        )
    return f"（{character.identity.name}朝你点点头。）我正忙着{goal}，心里{mood}。"
```

为什么第一句永远本地：

- 按 E 打开对话框应该**瞬间**出现，不能等网络；
- 玩家还没开口，没必要先花一次 token；
- 真正的调用留给玩家开口之后：1/2/3 固定选项，或自由输入框按 Enter 提交的文字（两者都进入 `World._start_reply(player_text)`）。

`game/ui.py:170` 的 `DialogueBox.open()` 会把招呼语直接显示完，不走打字机——和第 174 行的注释"玩家刚走过来，应该马上能选话题"对上了。

注意 `terse` 分支连名字都不提，只用"她/他"，这是刻意的：陈海生这种寡言的人，不会先自报家门。性别不是"女"就一律用"他"，包括数据里可能出现的空字符串。

### 4.13 成本控制：四条闸门分别在哪

| 闸门 | 在哪实现 | 效果 |
| --- | --- | --- |
| 没有 `DEEPSEEK_API_KEY` | `config.enabled` / 引擎 `_api_allowed` | 永远本地模板 |
| `FISHERMAN_OFFLINE=1` / `DEEPSEEK_OFFLINE=1` | `dialogue_engine.__init__` | 强制本地模板 |
| 同一角色 10 分钟一次 | `dialogue_engine._api_allowed` + `api_state.json` | 冷却期内本地模板 |
| 请求失败降级 | `say()` 的 `except Exception` | 失败也有一句台词，且冷却已记 |
| 招呼语 | `greeting_line()` | 0 token，瞬间显示 |

`llm.py` 自己只守第一道（没 key 就抛异常），其余都在引擎。这就是"职责分开"：**这一层不决定花不花钱，只决定怎么花。**

### 4.14 四个常见坑

**坑 1：把 API Key 写进代码。**

```python
# 绝对不要
config = DeepSeekConfig(api_key="sk-xxxx")
```

一旦 `git push`，key 就泄露了；即使后来删除，历史提交里还在。正确做法是环境变量，且 `.gitignore` 里排除 `.env`。这个项目的 `from_env()` 已经把正确路径铺好了。

**坑 2：在 prompt 最前面放"当前时间"。**

```python
# 会让前缀缓存永远失效
content = f"现在是 {datetime.now():%H:%M:%S}\n" + render_stable_card(c)
```

模型不需要真实时间；这个小镇的时间是叙事时间。要放"此刻场景"，也应该放在第二条 system 里，而且只有位置/目标这种低频变化的内容。

**坑 3：把模型返回的多行文本直接塞进对话框。**

`deepseek_chat()` 已经调用了 `clean_text`，但如果你自己写了一个新的调用函数、或者绕过它直接拿 `content`，就会遇到：

- 对话框里出现半截短行、空行；
- 日志里一条事件跨多行，JSONL 直接坏掉；
- 打字机把 `\n` 也算进字符数，出现"停顿一下才继续"的错觉。

规则：**进入 `make_event` 之前，文本必须是单行。**

**坑 4：为了"方便"改用 `requests`。**

`requests` 很好用，但这个项目的卖点之一是"标准库就能跑"。加依赖会让第一次运行多一步 `pip install`，也让读者看不到 HTTP 请求的真实结构。如果你确实要换，至少保留 `DeepSeekError` 这个统一出口，别让 `requests.exceptions.*` 泄漏到 pygame 层。

### 4.15 如果你来重构，我会先动这三处

1. **统一配置来源。** `DEFAULT_HISTORY_LIMIT = 20` 和 `settings.HISTORY_LIMIT = 20` 是两份；`settings.MIN_API_INTERVAL_SECONDS = 600` 则完全没被用到（引擎用的是 `DeepSeekConfig` 的默认值）。可以引入一个不 import pygame 的 `config_defaults.py`，让 `llm.py` 和 `settings.py` 都从那里取值。这是"重复"和"依赖干净"之间的第三种解法。
2. **给 `ChatFn` 一个协议，而不是裸 `Callable`。** 现在 `chat_fn` 的签名靠约定；可以定义 `class ChatBackend(Protocol): def __call__(self, messages, config) -> str: ...`，再加一个 `FakeChat` 供测试。类型检查器能更早发现"参数顺序写反"。
3. **把"输出清洗"从 HTTP 层拆出来。** `deepseek_chat` 同时负责传输、解析、清洗，职责偏多。可以拆成 `_post_json()` / `_extract_content()` / `clean_text()`，这样换供应商时只改前两个，清洗规则仍然只有一份。

---

## 5. 关键函数逐个拆

### `DeepSeekConfig.from_env() -> DeepSeekConfig`

- **输入**：`os.environ`
- **返回**：新的 frozen 配置
- **读取**：`DEEPSEEK_API_KEY` / `API_KEY`、`DEEPSEEK_BASE_URL` / `API_BASE`、`DEEPSEEK_MODEL`、`DEEPSEEK_MIN_INTERVAL_SECONDS`、`DEEPSEEK_TIMEOUT_SECONDS`
- **异常**：数字解析失败不抛，静默回默认值
- **边界**：空字符串等同于没设置；temperature / max_tokens 不从环境变量读

### `_chat_completions_url(base_url: str) -> str`

- **输入**：可能带尾斜杠、可能已经是完整 endpoint 的 URL
- **返回**：以 `/chat/completions` 结尾的 URL
- **副作用**：无
- **边界**：带 query string 的完整 endpoint 会被误拼；这是已知限制

### `deepseek_chat(messages, config) -> str`

- **输入**：`list[dict[str, str]]`、`DeepSeekConfig`
- **返回**：清洗后的单行非空台词
- **副作用**：**网络请求、消耗 token、阻塞当前线程**
- **异常**：所有失败统一抛 `DeepSeekError`（没 key、HTTP 错误、网络错误、格式异常、空台词）
- **边界**：`timeout_seconds` 默认 20 秒；HTTP 错误体只保留 300 字符；不重试

### `clean_text(value: object) -> str`

- **输入**：任何东西
- **返回**：单行字符串；非字符串返回 `""`
- **副作用**：无
- **边界**：只去首尾的 `"“”「」`；中间引号保留；全角空白也会被压成半角空格

### `clip(text: str, limit: int) -> str`

- **输入**：任意可转字符串的文本、字符上限
- **返回**：压缩空白后的文本，超长则截断加 `…`
- **副作用**：无
- **边界**：`limit=1` 时结果会是 2 个字符；负数没有防护

### `make_event(speaker, text, *, clock=time.time) -> Event`

- **输入**：说话人显示名、台词、可注入时钟
- **返回**：`{"speaker", "text", "time"}` 三键字典
- **副作用**：无（不写日志）
- **异常**：清洗后台词为空 → `ValueError`
- **边界**：`speaker` 不校验非空；`time` 精确到秒；同一秒内不保证唯一

### `summarize_events(events) -> str`

- **输入**：事件序列
- **返回**：一句中文摘要；空输入返回"没有更早的对话。"
- **副作用**：无，不调用 API
- **边界**：只统计前四名说话人；片段只取最后三条、每条 24 字

### `compact_context(events, limit=20) -> (str | None, list[Event])`

- **输入**：事件序列、保留条数
- **返回**：`(摘要或 None, 最近的 limit 条)`
- **副作用**：无；返回的是新列表，但元素仍是原字典
- **边界**：`limit` 被 `max(1, int(limit))` 夹住；按条数而非 token 压缩

### `build_messages(character, recent_events, *, player_text=None, history_limit=20) -> list[dict]`

- **输入**：角色、历史、可选玩家台词、历史上限
- **返回**：2–4 条消息的列表
- **副作用**：无
- **保证**：`messages[0]["content"] == render_stable_card(character)`，且与历史无关
- **边界**：`player_text=""` 会走"请开口"分支；玩家台词不做长度截断（依赖调用方）

### `offline_reply(character, recent_events, *, player_text=None) -> str`

- **输入**：角色、历史、可选玩家台词
- **返回**：一句本地拼装的台词，最多 150 字
- **副作用**：无，不发网络请求
- **确定性**：同一角色 + 同一历史长度 + 同一输入 → 同一句
- **边界**：没有 `life_events`、没有 `current_goal`、没有怪癖都有兜底文案

### `greeting_line(character) -> str`

- **输入**：角色
- **返回**：一句带括号动作的招呼
- **副作用**：无
- **边界**：只按 `length` 三档分支；性别不是"女"就用"他"

---

## 6. 和其他文件的配合

| 方向 | 文件 | 约定 |
| --- | --- | --- |
| 我 import | `characters/model.py` | `Character`、`render_stable_card`、`render_dynamic_state` |
| 我 **不** import | `settings.py` | 避免把 pygame 拖进来；默认值自己写一份 |
| 我 **不** import | `pygame` | 这一层永远能在无窗口环境运行 |
| 调用我 | `dialogue_engine.py` | `build_messages` / `deepseek_chat` / `offline_reply` / `make_event` / `event_to_jsonl` / `greeting_line` |
| 调用我 | `tests/test_dialogue.py` | 测 `build_messages` 的稳定前缀，以及引擎的离线、冷却、降级 |
| 数据来源 | `data.py` | 提供 `id`、`identity.name`、`quirks`、`mood`、`life_events` |
| 下游 | `game/ui.py` | 消费 `Reply.text` / `via_api` / `reason`，不关心 prompt |

三个必须记住的契约：

1. **事件只有三个字符串字段。** 加字段 = 改日志格式 = 可能弄坏旧日志的读取。
2. **`text` 必须单行非空。** 空字符串会让 `make_event` 抛 `ValueError`。
3. **`speaker` 用显示名，不用 id。** 日志里是"陈海生"，不是 `chen_haisheng`；改名会让历史"换一个人"。

---

## 7. 怎么调试

### 看拼出来的 prompt（不花钱）

```powershell
.\.venv\Scripts\python -c "import json, llm; from data import load_characters; c=load_characters()[0]; print(json.dumps(llm.build_messages(c, [], player_text='今天鱼多吗？'), ensure_ascii=False, indent=2))"
```

重点检查三件事：

1. `messages[0]` 是不是角色卡，且两次调用完全一样；
2. 第二条 system 里有没有你不想要的内容（比如真实时间）；
3. user 消息是不是只有一句玩家台词 + 一句要求。

### 看离线模板

```powershell
.\.venv\Scripts\python -c "from data import load_characters; from llm import offline_reply; c=load_characters()[0]; print(offline_reply(c, [], player_text='今天鱼多吗？'))"
```

把 `player_text` 换掉、把 `[]` 换成两条假事件，观察开头和结尾怎么变。控制台如果中文乱码，先设 `$env:PYTHONIOENCODING="utf-8"`。

### 看真实 HTTP 的返回

如果游戏里只显示"本地模板"而你想知道为什么，先用 PowerShell 直接打一次接口，把"网络问题"和"代码问题"分开：

```powershell
$body = @{ model="deepseek-chat"; messages=@(@{role="user"; content="说一句话"}); stream=$false } | ConvertTo-Json -Depth 5
Invoke-RestMethod -Uri https://api.deepseek.com/chat/completions -Method Post -Headers @{Authorization="Bearer $env:DEEPSEEK_API_KEY"} -ContentType "application/json" -Body $body
```

- 401：key 没设对 / 多了空格；
- 402：余额不足；
- 400 + `model not found`：换 `DEEPSEEK_MODEL`（官方常见名是 `deepseek-chat`）；
- 能返回但游戏不走 API：问题在引擎的闸门，不在本文件。

### 看异常类型

`deepseek_chat` 的所有失败都会变成 `DeepSeekError`，消息前缀很好认：

| 前缀 | 含义 |
| --- | --- |
| `未配置` | 没有 key |
| `DeepSeek HTTP 4xx/5xx` | 服务端拒绝，后面带响应体片段 |
| `DeepSeek 网络错误` | DNS / 连接 / 超时 |
| `DeepSeek 返回格式异常` | 不是预期 JSON |
| `DeepSeek 返回了空台词` | 内容为空或被过滤 |

在引擎里它还会被包一层 `api-error:DeepSeekError`，显示在对话框底部。

---

## 8. 动手改一改

### 练习 1（简单）：给本地模板加一个"口头禅"

目标：让某个角色在离线时多说一句有辨识度的话。

在 `_QUIRK_FLAVORS`（第 348 行）里加一条：

```python
_QUIRK_FLAVORS = (
    (r"潮汐|鱼汛", "潮水有涨有落，话也一样，急不得。"),
    # 新增：匹配"旱烟"
    (r"旱烟|烟斗", "（他把烟斗在鞋底磕了磕。）这事得慢慢说。"),
    ...
)
```

然后在 `data.py` 里给某个角色的 `quirks` 加上"旱烟"两个字，运行 `offline_reply` 看是否命中。

思考：如果两个模式都能匹配，哪一句会生效？为什么顺序重要？

### 练习 2（中等）：加"天气"，但别破坏缓存

目标：在 prompt 里加入一句天气，同时保证第一条 system 逐字不变。

骨架：

```python
def build_messages(character, recent_events, *, player_text=None,
                   history_limit=DEFAULT_HISTORY_LIMIT, weather="晴"):
    stable_card = render_stable_card(character)   # 不要动
    ...
    dynamic_lines = [
        render_dynamic_state(character),
        f"[天气] 今天{weather}，海面很平。",   # 放这里
        ...
    ]
```

验收标准：

```python
a = build_messages(c, [], player_text="你好", weather="晴")
b = build_messages(c, [], player_text="你好", weather="雨")
assert a[0] == b[0]          # 稳定前缀不变
assert a[1] != b[1]          # 动态段变了
```

再想一步：天气如果每分钟变一次，会影响缓存吗？影响的是哪一段？

### 练习 3（进阶）：按 token 预算压缩历史

`compact_context` 现在按"条数"压缩，20 条长句可能比 40 条短句还大。试着改成按估算 token 压缩。

骨架：

```python
def estimate_tokens(text: str) -> int:
    # 极粗的估算：平均 2 个字符算 1 token；只用于演示预算思路
    return max(1, len(text) // 2)

def compact_by_budget(events, budget=1200):
    kept = []
    used = 0
    for event in reversed(events):
        cost = estimate_tokens(event.get("text", ""))
        if used + cost > budget and kept:
            break
        kept.append(event)
        used += cost
    kept.reverse()
    older = events[: len(events) - len(kept)]
    summary = summarize_events(older) if older else None
    return summary, kept
```

验收：

- 空历史返回 `(None, [])`；
- 历史很短时全部保留；
- 超预算时至少保留最后一条（否则模型没有上下文）；
- 第一条 system 仍然不变。

思考：摘要本身也占 token，怎么把它的开销算进预算？

---

## 9. 自测题

**Q1.** 为什么 `llm.py` 不 import `settings.py`，明明那里已经有 `HISTORY_LIMIT`？

<details>
<summary>答案</summary>

因为 `settings.py` 顶部 `import pygame`。`llm.py` 想保持"纯逻辑、无图形依赖"，这样测试和命令行工具可以在没有 SDL/显示器的环境里 import 它。为了一个默认值把 pygame 拖进来不划算，所以它自己定义了 `DEFAULT_HISTORY_LIMIT = 20`。代价是两份常量可能不同步——这是有意识的取舍。

</details>

**Q2.** `deepseek_chat` 里为什么必须先 `except HTTPError`，再 `except URLError`？

<details>
<summary>答案</summary>

`HTTPError` 是 `URLError` 的子类。Python 按顺序匹配 `except`，如果先写 `URLError`，401/402/429 都会被当成"网络错误"，服务端返回的 JSON（比如"余额不足"）就不会被读出来，排查时只剩一句笼统的网络错误。

</details>

**Q3.** 第一条 system 消息为什么必须逐字不变？如果把"当前心情"挪到第一条里会怎样？

<details>
<summary>答案</summary>

服务端按 token 前缀做缓存。第一条 system 是角色卡，稳定不变，所以每次请求都能命中这段前缀，省钱也更快。如果把心情挪进去，心情一变前缀就变，缓存失效；而且第二条 system 本来就要放动态状态，挪过去没有额外成本。

</details>

**Q4.** `make_event` 的 `time` 为什么用字符串，而不是 `datetime` 对象？

<details>
<summary>答案</summary>

`datetime` 不能直接 `json.dumps`；字符串可以跨语言、跨进程传输，写进 JSONL 后人类可读，ISO 格式的字典序也等于时间序。代价是只精确到秒，同一秒内的顺序要靠日志行序，不能靠 `time` 排序。

</details>

**Q5.** 没有 API Key 时，`offline_reply` 每次都会给出同一句话吗？为什么？

<details>
<summary>答案</summary>

只要"角色 + 历史长度 + 玩家台词"完全相同，就会给出同一句。因为 `index = (len(recent_events) + sum(ord(ch) for ch in character.id)) % 3` 没有任何随机数。历史每轮增加 2 条，所以下标会轮换，台词会变，但变化是确定的、可测试的。这也是它和"随机抽句库"最大的区别。

</details>

---

## 10. 一页速查

```text
llm.py = 只说话，不画图，不决定花不花钱

输入：Character + 最近事件 + 玩家台词?
输出：一句台词（str），或 {"speaker","text","time"} 事件

调用链：
  build_messages
    [0] system  render_stable_card   ← 逐字不变，命中前缀缓存
    [1] system  动态：mood/goal/经历/摘要/最近对话/输出要求
    [2] system  [对话对象]（玩家主动说话时）
    [3] user    玩家说：... / 现在轮到你开口
  deepseek_chat
    urllib POST {base}/chat/completions
    payload: model/messages/temperature/max_tokens/stream=False
    失败 → DeepSeekError（HTTP / 网络 / 格式 / 空台词）
  降级
    offline_reply → 读 length/tone/mood/goal/经历/上一位说话人
    greeting_line → 永远本地，0 token，瞬间显示

三条硬规则：
  1. text 必须单行、非空
  2. 事件只有三个字段，speaker 用显示名
  3. 会变的内容永远放在稳定卡后面

四个坑：
  key 写进代码 / prompt 放当前时间 / 多行文本直接进对话框 / 为省事换 requests

成本四条：
  没 key → 离线
  FISHERMAN_OFFLINE=1 → 离线
  10 分钟冷却（引擎管）→ 离线
  请求失败 → 离线，且冷却已记
```

下一篇：[`dialogue_engine.py`](06-dialogue_engine.md)——谁来决定这次到底花不花钱。
