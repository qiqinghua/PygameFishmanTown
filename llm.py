"""和 LLM 打交道的纯逻辑层（不导入 pygame）。

这一层只做四件事：

1. 把角色设定 + 最近对话拼成 DeepSeek 能理解的 messages；
2. 真正发 HTTP 请求（只用 Python 标准库 urllib）；
3. 请求失败 / 没有 key / 仍在冷却时，用本地模板生成一句有角色感的台词；
4. 生成统一格式的事件：`{"speaker": ..., "text": ..., "time": ...}`。

为什么把它和 pygame 分开？
因为"怎么说话"和"怎么画"是两件独立的事。分开以后：
- 可以单独测试对话逻辑，不需要开窗口；
- 以后想把同一套逻辑接到 Web 或命令行，也不用改 pygame 代码；
- 读代码时不会被 Surface、Rect 这些图形概念打断。

成本控制
--------
- 没有 `DEEPSEEK_API_KEY`：永远走本地模板，0 token。
- 设置 `FISHERMAN_OFFLINE=1`：强制本地模板。
- 默认不做冷却限流，有 key 时每次对话都会真实调用；想省钱可设
  `DEEPSEEK_MIN_INTERVAL_SECONDS=600`（在 dialogue_engine.py 里判断）。
- 本地模板不是"通用废话"，它会读取角色的目标、说话风格和最近经历。

阅读路线（教学注解）
--------------------
第一次读这个文件，建议按下面的顺序追一条数据从输入到输出的完整路径：

    DeepSeekConfig.from_env()   读取环境变量，决定"能不能联网、连哪里"
        ↓
    build_messages()            把角色卡 + 历史 + 本轮玩家发言拼成 messages
        ↓
    deepseek_chat()             发 HTTP 请求（可能抛 DeepSeekError）
        ↓
    clean_text()                清洗模型返回的文字
        ↓ 失败/离线/冷却
    offline_reply()             用角色数据拼一句不花钱的本地台词

`dialogue_engine.py` 负责决定"这一轮到底走在线还是离线"；本文件只提供
"在线怎么问"和"离线怎么答"两种能力。这样拆分后，本文件可以完全脱离 pygame
单独测试（见 tests/test_dialogue.py）。
"""

from __future__ import annotations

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

# 默认模型名、接口地址和生成长度。它们都只是"默认值"，环境变量可以覆盖。
DEFAULT_MODEL = "deepseek-flash"
DEFAULT_BASE_URL = "https://api.deepseek.com"
DEFAULT_HISTORY_LIMIT = 20
DEFAULT_TEMPERATURE = 0.8
DEFAULT_MAX_TOKENS = 180

# 同一角色两次真实调用之间至少隔多少秒；0 表示不限制。
# 教学注解：
# - 旧版默认是 600 秒（10 分钟），本意是省钱，但玩家聊到第二句就会在
#   不知不觉中命中冷却，看到的回复突然从 DeepSeek 变成离线模板，体感上
#   很像"DeepSeek 根本没接上"。
# - 现在默认 0：有 key 就每句话真实调用，把"是否限流"交给玩家通过环境变量
#   `DEEPSEEK_MIN_INTERVAL_SECONDS` 显式决定。
# - 真正执行冷却判断的是 dialogue_engine._api_allowed()；这里只提供默认值。
DEFAULT_MIN_INTERVAL_SECONDS = 0

# 类型别名只是给读者看的"说明书"，Python 运行时不会检查：
# Event 约定一条对话事件严格只有 speaker / text / time 三个字符串字段；
# ChatFn 是"发请求并返回一句文本"的函数签名，测试可以注入假函数替换网络。
Event = dict[str, str]
ChatFn = Callable[[list[dict[str, str]], "DeepSeekConfig"], str]


class DeepSeekError(RuntimeError):
    """DeepSeek 调用失败。调用方应该降级到本地模板，而不是让游戏崩溃。"""


@dataclass(frozen=True)
class DeepSeekConfig:
    """一次进程内使用的 API 配置。

    frozen=True 表示创建后不能改，避免某个函数偷偷把 key 或模型换掉。
    `from_env()` 会从环境变量读取，方便你在 PowerShell 里临时设置。

    教学注解：
    - 这是一个"值对象"：只装配置，不发请求，也不读文件。把它单独抽出来，
      测试就能用 `DeepSeekConfig(api_key="测试-key", model="test-model")`
      构造一个完全可控的配置，不需要碰真实环境变量。
    - `api_key` 可能为 None。`enabled` 只看"有没有 key"，不代表网络一定通；
      `DialogueEngine` 还会检查强制离线、冷却和请求异常。
    - 字段默认值集中放在模块顶部，改默认行为时只改一处，避免散落魔法数字。
    """

    api_key: str | None = None
    base_url: str = DEFAULT_BASE_URL
    model: str = DEFAULT_MODEL
    temperature: float = DEFAULT_TEMPERATURE
    max_tokens: int = DEFAULT_MAX_TOKENS
    timeout_seconds: float = 20.0
    # 这个值由 DialogueEngine 使用；放在配置里，方便统一从环境变量读。
    # 默认 0：有 key 时每句话都走 DeepSeek，避免第二轮突然变回模板。
    min_interval_seconds: int = DEFAULT_MIN_INTERVAL_SECONDS

    @property
    def enabled(self) -> bool:
        """是否配置了 key。空字符串和 None 都视为"离线"。"""
        return bool(self.api_key)

    @classmethod
    def from_env(cls) -> "DeepSeekConfig":
        """从环境变量读取配置，并对非法数值做容错。

        为什么用"读环境变量"而不是写死在文件里？
        因为 API key 属于机密，不应该进入 git；同时同一个程序可以在不同终端
        里用不同的 key / 模型 / 预算运行，不需要改代码。

        读取优先级（以 key 为例）：
        1. `DEEPSEEK_API_KEY`
        2. `API_KEY`（兼容更短的名字 / 旧脚本）
        3. 都没有 → None，游戏自动走本地模板。

        数值字段单独说明：
        - `DEEPSEEK_MIN_INTERVAL_SECONDS`：非负整数，缺省用
          `DEFAULT_MIN_INTERVAL_SECONDS`（0）；填了无法转成整数的文字
          （比如 "十分钟"）时回退默认值，而不是让游戏启动崩溃。
        - `DEEPSEEK_TIMEOUT_SECONDS`：浮点秒数，最小 3 秒，防止设得太小
          导致正常网络波动也必然超时；非法值回退 20 秒。
        """
        # `or` 的短路特性：前一个环境变量不存在或为空字符串时，才看下一个。
        api_key = os.getenv("DEEPSEEK_API_KEY") or os.getenv("API_KEY") or None
        base_url = (
            os.getenv("DEEPSEEK_BASE_URL")
            or os.getenv("API_BASE")
            or DEFAULT_BASE_URL
        )
        model = os.getenv("DEEPSEEK_MODEL") or DEFAULT_MODEL

        # 教学注解：环境变量读出来永远是 str，必须显式 int() 转换。
        # max(0, ...) 把负数钳成 0；int("abc") 会抛 ValueError，所以用 try 兜底。
        # 注意：默认值通过 str(DEFAULT_MIN_INTERVAL_SECONDS) 传进去，
        # 避免这里再写一次 "0" 导致和常量不一致。
        try:
            min_interval = max(
                0,
                int(
                    os.getenv(
                        "DEEPSEEK_MIN_INTERVAL_SECONDS",
                        str(DEFAULT_MIN_INTERVAL_SECONDS),
                    )
                ),
            )
        except ValueError:
            min_interval = DEFAULT_MIN_INTERVAL_SECONDS

        # 超时同理：float() 可能失败，max(3.0, ...) 防止过小值。
        try:
            timeout = max(3.0, float(os.getenv("DEEPSEEK_TIMEOUT_SECONDS", "20")))
        except ValueError:
            timeout = 20.0
        return cls(
            api_key=api_key,
            base_url=base_url,
            model=model,
            min_interval_seconds=min_interval,
            timeout_seconds=timeout,
        )


def _chat_completions_url(base_url: str) -> str:
    """允许用户把 base_url 写成 `https://api.deepseek.com` 或完整 endpoint。

    教学注解：
    - 用户配置代理地址时经常多写一个结尾斜杠，`rstrip("/")` 先把它去掉，
      避免拼出 `//chat/completions` 这种有的网关会 404 的地址。
    - 如果用户已经写全了 endpoint，就原样返回；否则补上标准路径。
      这样同一个字段既能填"服务根地址"，也能填"完整接口地址"。
    """
    base = base_url.rstrip("/")
    if base.endswith("/chat/completions"):
        return base
    return f"{base}/chat/completions"


def deepseek_chat(messages: list[dict[str, str]], config: DeepSeekConfig) -> str:
    """用标准库发一次 Chat Completions 请求，返回一句清理过的台词。

    这里故意不用 openai SDK：
    - 少一个依赖，学习时能看到 HTTP 请求到底长什么样；
    - 出错时异常信息更直接。

    注意：这个函数会阻塞（同步 HTTP）。游戏主循环里不能直接调用，
    否则窗口会卡住；`dialogue_engine.py` 会把它放到后台线程。

    教学注解：一次请求可以拆成五步看
    ---------------------------------
    1. 参数校验：没有 key 就直接抛 DeepSeekError，不发无意义的请求。
    2. 组装 payload：model / messages / temperature / max_tokens / stream。
    3. 构造 Request：URL + UTF-8 编码的 JSON 字节 + 认证 / 内容类型请求头。
    4. 发送并读取：urlopen 的 timeout 以秒为单位；with 保证响应被关闭。
    5. 解析并校验：从 JSON 的 choices[0].message.content 取文本；
       任何网络、HTTP、格式或空内容问题都统一转成 DeepSeekError，
       让上层（DialogueEngine）只需要捕获一种异常就能降级到本地模板。
    """
    # 第 1 步：没有 key 时不用发请求。抛异常而不是返回空串，是为了让
    # 调用方知道"这是失败"，能在日志 / UI 上显示具体原因。
    if not config.api_key:
        raise DeepSeekError("未配置 DEEPSEEK_API_KEY / API_KEY")

    # 第 2 步：Chat Completions 接口的请求体。
    # - temperature 越高回答越发散；0.8 是闲聊场景常用的折中值；
    # - max_tokens 同时限制回复长度和花费，和 prompt 里"100 字以内"呼应；
    # - stream=False 表示一次性拿完整 JSON，不处理 SSE 流。
    payload = {
        "model": config.model,
        "messages": messages,
        "temperature": config.temperature,
        "max_tokens": config.max_tokens,
        "stream": False,
    }
    # 第 3 步：Request 的 data 是 UTF-8 字节；ensure_ascii=False 让中文在
    # 调试抓包时保持可读。headers 指定 JSON 和 Bearer 身份认证。
    # API Key 来自环境变量，不能写进代码、日志或提交到版本库。
    request = urlrequest.Request(
        _chat_completions_url(config.base_url),
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {config.api_key}",
        },
        method="POST",
    )

    # 第 4 步：网络 I/O。这里刻意把两类失败分开捕获：
    # - HTTPError 是"服务器回话了，但状态码不是 2xx"（401、429、500…），
    #   响应体里通常有错误说明，截前 300 个字符写进异常，方便排查；
    # - URLError / TimeoutError / OSError 是"根本没连上或读超时"。
    # `raise ... from exc` 保留原始异常链，调试时能看到根因。
    try:
        # timeout 的单位是秒；with 在读取结束或出错时关闭响应。
        with urlrequest.urlopen(request, timeout=config.timeout_seconds) as response:
            body = response.read().decode("utf-8")
    except urlerror.HTTPError as exc:
        # HTTPError 里通常有服务端返回的 JSON，截一小段方便排查。
        detail = exc.read().decode("utf-8", "replace")[:300]
        raise DeepSeekError(f"DeepSeek HTTP {exc.code}: {detail}") from exc
    except (urlerror.URLError, TimeoutError, OSError) as exc:
        raise DeepSeekError(f"DeepSeek 网络错误: {exc}") from exc

    # 第 5 步：解析 JSON。不要假设模型一定按格式回复——网关错误页、
    # 限流说明、缺少 choices 等情况都可能发生，所以把 ValueError /
    # KeyError / IndexError / TypeError 一起转成 DeepSeekError。
    try:
        data = json.loads(body)
        content = data["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise DeepSeekError("DeepSeek 返回格式异常") from exc

    # 返回给 UI 前先清洗：压成单行、去外层引号；空内容也算失败。
    text = clean_text(content)
    if not text:
        raise DeepSeekError("DeepSeek 返回了空台词")
    return text


def clean_text(value: object) -> str:
    """压成单行，并去掉模型偶尔包在外面的引号。

    事件协议要求 text 是字符串；多行台词会把对话框撑坏，所以统一压成一行。

    教学注解：
    - `str.split()` 不带参数时，会把任意连续空白（空格、换行、Tab）都当作
      分隔符，并自动丢掉首尾空白；再用单个空格 join，就得到"单行版"。
    - `.strip('"“”「」')` 只去掉两端这些引号字符，不会误删台词中间的内容。
      strip 后再补一次 strip()，是为了处理"引号里面还有空格"的情况。
    """
    if not isinstance(value, str):
        return ""
    # 无参数 split 会按连续空白拆分；join 用一个空格重新连接。
    normalized = " ".join(value.split())
    return normalized.strip().strip('"“”「」').strip()


def clip(text: str, limit: int) -> str:
    """按字符数截断，超出部分用省略号。中文按"字"算，不按字节算。

    教学注解：
    - Python 的 len() 对 str 统计的是 Unicode 码点数量，所以一个汉字算 1，
      不需要像 C 语言那样处理 UTF-8 字节数。
    - 超长时只取 `limit - 1` 个字符，留 1 个位置给省略号；常见 limit>=2 时
      结果长度不超过 limit。`max(1, ...)` 防止 limit<=1 时切片变成空串。
    - `rstrip()` 避免在省略号前留下多余空格。
    """
    text = " ".join(str(text).split())
    if len(text) <= limit:
        return text
    return text[: max(1, limit - 1)].rstrip() + "…"


def make_event(
    speaker: str,
    text: str,
    *,
    clock: Callable[[], float] = time.time,
) -> Event:
    """创建一条严格只有 speaker / text / time 三个字段的事件。

    时间用 UTC，格式和 Web 版保持一致，例如 `2026-12-10T04:00:00Z`。

    教学注解：
    - 字段集合是硬契约：只能有 speaker / text / time 三个键，日志、历史
      恢复和测试都依赖这一点，不要随手加字段。
    - `clock` 默认是 `time.time`，测试可以注入 `lambda: 1000.0` 固定时间，
      让日志时间和冷却测试都可重复。
    - `datetime.fromtimestamp(..., tz=timezone.utc)` 显式使用 UTC，避免
      同一份日志在不同时区的电脑上显示成不同时间。
    - `isoformat(timespec="seconds")` 输出到秒；把 `+00:00` 替换成 `Z`
      是 ISO 8601 的常见 UTC 写法，也更短。
    """
    cleaned = clean_text(text)
    if not cleaned:
        raise ValueError("事件台词不能为空")
    # clock 返回 Unix 时间戳；显式指定 UTC 避免依赖运行机器的本地时区。
    created = datetime.fromtimestamp(clock(), tz=timezone.utc)
    return {
        "speaker": speaker,
        "text": cleaned,
        "time": created.isoformat(timespec="seconds").replace("+00:00", "Z"),
    }


def event_to_jsonl(event: Event) -> str:
    """一条事件一行，方便追加和用文本编辑器查看。"""
    return json.dumps(event, ensure_ascii=False, separators=(",", ":"))


# ---------------------------------------------------------------------------
# Prompt 拼装
# ---------------------------------------------------------------------------


def summarize_events(events: Sequence[Event]) -> str:
    """不额外调用 API 的本地摘要：说话人频次 + 最近三个片段。

    教学注解：为什么自己写摘要而不是让模型总结？
    - 省钱：总结历史本身也要 token，历史越长越贵；
    - 确定性：同样的历史永远得到同样的字符串，方便测试和 prompt 缓存；
    - 够用：聊天上下文只需要"谁说过几次 + 最近聊了什么"的粗略印象，
      不需要文学级摘要。

    例：7 条更早的对话 → "更早的 7 条对话中，你 4 次、陈海生 3 次；
    片段：……。" 这样既保留了参与者信息，又限制了长度。
    """
    if not events:
        return "没有更早的对话。"
    # Counter 统计发言次数；most_common(4) 按频次取最多四位说话人。
    # event.get(..., 默认值) 是防御式写法：坏日志缺字段也不至于让游戏崩溃。
    counts = Counter(event.get("speaker", "未知") for event in events)
    speakers = "、".join(
        f"{name} {count} 次" for name, count in counts.most_common(4)
    )
    # events[-3:] 取最后三条做片段；每段再用 clip(..., 24) 限制长度，
    # 防止某条超长发言把整段摘要撑爆。
    snippets = " / ".join(
        f"{event.get('speaker', '?')}：{clip(event.get('text', ''), 24)}"
        for event in events[-3:]
    )
    return f"更早的 {len(events)} 条对话中，{speakers}；片段：{snippets}。"


def compact_context(
    events: Sequence[Event],
    limit: int = DEFAULT_HISTORY_LIMIT,
) -> tuple[str | None, list[Event]]:
    """把历史压到 `limit` 条以内：更早的做摘要，最近的保留原文。

    返回值是 `(摘要或 None, 最近事件列表)`。
    教学注解：
    - "最近 limit 条"保留原文，因为模型需要看清最近的语气、指代和细节；
    - 更早的事件只留一句本地摘要，既保留"聊过哪些人"的线索，又省 token；
    - 用 `all_events[:-safe_limit]` / `all_events[-safe_limit:]` 切片，
      比手写下标循环更不容易越界。注意 `-safe_limit` 是负数，表示从末尾数。
    """
    # 防止调用方传入 0 / 负数 / 字符串：至少保留 1 条最近事件。
    safe_limit = max(1, int(limit))
    all_events = list(events)
    if len(all_events) <= safe_limit:
        # 没有更早的历史时返回 None，build_messages 就不会拼"较早对话摘要"。
        return None, all_events
    # 切片右端不包含在内；负索引从列表末尾计数。
    older = all_events[:-safe_limit]
    recent = all_events[-safe_limit:]
    return summarize_events(older), recent


def _format_recent_events(events: Sequence[Event]) -> str:
    """把最近事件排成"说话人：文本"的多行文本，供 system 消息阅读。

    每条文本再用 clip(..., 80) 限长：历史里可能有玩家输入的 80 字长句，
    保留完整长度通常够用；万一日志里混进超长内容，也不会让 prompt 失控。
    """
    if not events:
        return "（还没人开口，码头只有潮声。）"
    return "\n".join(
        f"{event.get('speaker', '?')}：{clip(event.get('text', ''), 80)}"
        for event in events
    )


def build_messages(
    character: Character,
    recent_events: Sequence[Event],
    *,
    player_text: str | None = None,
    history_limit: int = DEFAULT_HISTORY_LIMIT,
) -> list[dict[str, str]]:
    """构造发给 DeepSeek 的消息列表。

    设计要点：
    - 第一条 system 消息永远等于 `render_stable_card(character)`，逐字不变。
      DeepSeek/OpenAI 这类服务可以缓存相同前缀，省钱也更快。
    - 会变的东西（心情、目标、最近经历、最近对话）全部放在后面。
    - 调用方传进来的 `recent_events` 可能已经包含本轮玩家的话；先去掉它，
      避免同一句话在"最近对话"和最后一条 user 消息里重复出现。
    - 玩家主动说话时，把玩家的话作为最后一条 user 消息；提示词只要求
      "自然接话"，不再强迫每句都汇报心情、经历或怪癖，否则回答会像模板。

    教学注解：最终 messages 的"分层结构"
    -------------------------------------
        [0] system  稳定角色卡（几乎不变，适合服务端前缀缓存）
        [1] system  动态状态 + 最近经历 + 场景 + 摘要 + 最近对话 + 输出要求
        [2] system  本轮对话对象说明（仅当 player_text 非空时插入）
        最后一条 user：玩家原话；没有 player_text 时是"轮到你开口"的本地占位

    为什么要分这么多层，而不是全塞进一条 system？
    - 稳定前缀单独放第一条，只要角色卡不变，服务端就有机会复用缓存；
      动态内容放后面，角色心情/历史变化时不会污染可缓存的前缀。
    - 把"人设"和"这轮怎么回答"分开写，模型更不容易把输出要求误当成
      角色设定的一部分（比如开口说"根据设定，我是一个渔夫……"）。
    - 玩家的原话直接作为 user 消息，而不是包在"玩家说：……请回应"里；
      模型对 user 角色的指令服从度更高，回答更像直接接话。
    """
    # 先渲染稳定角色卡：它只依赖 character（人设、说话风格、固定背景），
    # 与本轮对话/历史无关，所以必须放在任何动态内容之前并保持逐字不变。
    stable_card = render_stable_card(character)

    # ------------------------------------------------------------------
    # 第 1 步：整理历史，去掉"本轮玩家发言"的重复副本。
    # ------------------------------------------------------------------
    # 先复制一份列表，避免修改调用方传进来的 recent_events（它常常就是
    # DialogueEngine.events 本身；直接 pop 会把引擎的历史删掉）。
    history = list(recent_events)
    if player_text and history:
        last = history[-1]
        # 为什么会有这条重复？
        # DialogueEngine.say() 的顺序是：写玩家事件 → 调 build_messages()。
        # 所以 recent_events[-1] 往往正好是"你：<本轮这句话>"。如果不删掉，
        # 同一句话会出现在 [最近对话] 的 system 文本和最后一条 user 消息里，
        # 模型可能因此复读、加重语气，或者误以为玩家说了两遍。
        # 这里比较前先 strip()，容忍首尾空白差异；只删"末尾且完全相同"的
        # 一条，不会误删玩家在更早轮次说过的同名句子。
        if (
            last.get("speaker") == "你"
            and str(last.get("text", "")).strip() == player_text.strip()
        ):
            history = history[:-1]

    # 把历史压到 history_limit 条以内：太早的交给本地摘要，最近的保留原文。
    summary, recent = compact_context(history, history_limit)

    # ------------------------------------------------------------------
    # 第 2 步：拼动态 system 消息（会随角色状态和对话变化的部分）。
    # ------------------------------------------------------------------
    # 没有人生经历时给一个温和的默认句，避免索引越界或留下空段落。
    latest_life_event = (
        character.life_events[-1].description
        if character.life_events
        else "最近没有特别的事。"
    )
    dynamic_lines = [
        # render_dynamic_state 来自 characters.model：心情、目标、所在地等。
        render_dynamic_state(character),
        f"[最近经历] {latest_life_event}",
        f"[此刻场景] 你正在{character.state.location or '渔夫镇'}，玩家走到了你面前。",
    ]
    if summary:
        # 只有确实存在更早历史时才添加摘要段，避免无意义的"没有更早的对话"。
        dynamic_lines.append(f"[较早对话摘要] {summary}")

    # 下面是 prompt 的"输出要求"，也是修复"回答像模板"的核心位置：
    # - 旧版要求"能听出当前心情和最近经历"，模型于是每句都硬塞心情和经历；
    # - 新版明确允许聊现实世界，并告诉它"只有自然相关时才提"；
    # - 同时给出长度、句数、口吻、禁止项，让回复能放进对话框正文区。
    dynamic_lines.extend(
        [
            "[最近对话]",
            _format_recent_events(recent),
            "[这次开口的要求]",
            "你是渔夫镇的居民，不是客服、旁白或设定朗读器；像真人闲聊一样，"
            "直接回应用户最后说的那句话。",
            "可以自然聊现实世界的常识（城市、食物、旅行、天气等）。遇到没听过、"
            "没见过的东西，坦率承认或好奇反问，不要硬扯回潮汐、木料、颜料或鱼摊。",
            "不要每次都汇报心情、最近经历或怪癖；只有和话题自然相关时才提。"
            "回答 1～3 句，口语化，控制在 100 字以内。",
            "不要旁白、不要舞台提示、不要加引号、不要复述角色卡，"
            "也不要提到自己是 AI 或正在扮演角色。",
        ]
    )

    # ------------------------------------------------------------------
    # 第 3 步：组装 messages 列表（OpenAI / DeepSeek 兼容的 role/content 格式）。
    # ------------------------------------------------------------------
    # [0] 稳定角色卡：只依赖 character，不随对话轮次变化。
    # [1] 动态 system：把上面拼好的行用换行符连成一个字符串。
    # 是否命中服务端缓存由服务端决定，但保持前缀稳定是前提。
    messages = [
        {"role": "system", "content": stable_card},
        {"role": "system", "content": "\n".join(dynamic_lines)},
    ]

    # ------------------------------------------------------------------
    # 第 4 步：放本轮指令和 user 消息。
    # ------------------------------------------------------------------
    if player_text:
        # 玩家主动说话：补一条很短的对话对象说明，再把原话原样作为 user。
        # 注意这里不再拼"请用一句中文台词回应"的长壳：system 里已经说过
        # 输出要求了，user 保持纯原话，模型更容易直接接住内容。
        messages.append(
            {
                "role": "system",
                "content": (
                    "[对话对象] 玩家（刚来镇上的渔夫）正在和你闲聊。"
                    "只回应玩家这句话，不要旁白、不要解释设定。"
                ),
            }
        )
        messages.append({"role": "user", "content": player_text})
    else:
        # 没有玩家发言（例如引擎自己想生成一句开场白）时，让模型扮演角色开口。
        messages.append(
            {
                "role": "user",
                "content": f"现在轮到你（{character.identity.name}）开口，只说这一句。",
            }
        )

    return messages


# ---------------------------------------------------------------------------
# 本地模板（没有 key / 冷却中 / 请求失败时使用）
# ---------------------------------------------------------------------------

# 把角色卡里的"怪癖"映射成一句风格化的话。
# 这些正则只做很轻的匹配，不追求覆盖所有情况。
_QUIRK_FLAVORS = (
    (r"潮汐|鱼汛", "潮水有涨有落，话也一样，急不得。"),
    (r"吆喝|掰手指", "哎——账要慢慢算，话也得说清楚。"),
    (r"榫卯|木料", "话跟榫头一样，卡准了才牢。"),
    (r"光影|颜色", "这事有点像逆光，乍看糊，退半步才看清。"),
    (r"哼", "哼。"),
)


def _quirk_flavor(character: Character) -> str:
    quirks = " ".join(character.personality.speech_style.quirks)
    if not quirks:
        return ""
    for pattern, flavor in _QUIRK_FLAVORS:
        if re.search(pattern, quirks):
            return flavor
    return ""


def offline_reply(
    character: Character,
    recent_events: Sequence[Event],
    *,
    player_text: str | None = None,
) -> str:
    """没有 API 时，用角色数据拼一句"像是他会说的话"。

    它不是随机从固定句库里抽，而是读取：
    - speech_style.length：terse（短）/ normal / verbose（长）
    - speech_style.quirks（通过 _quirk_flavor 变成一句口头禅）
    - state.mood、state.current_goal
    - 最近一条 life_event
    - 最近对话里的上一位说话人
    - 玩家刚说的话（如果这次是玩家主动交谈）

    离线模板只求"能接住话头、不冷场"，所以不再每句都硬塞心情和经历；
    同一个 NPC 在不同历史长度下仍会换一种说法。

    教学注解：离线模板的设计取舍
    ----------------------------
    - 这里的"模板"不是要冒充大模型，而是在没有 key / 网络失败 / 冷却时
      保证游戏永远有回复，不会卡在"正在想…"。
    - 旧版模板每一句都按固定结构"先报心情 → 再提最近经历 → 再报目标"，
      角色之间只换几个词，玩家很容易一眼看出是模板。新版做了三件事：
        1. 去掉 `tone` 对应的固定开场白（`tone_open`），不再每句都"直说吧"；
        2. 玩家开口时先接住玩家的话头（`ask`），而不是自说自话；
        3. 心情 / 最近经历只在 `verbose` 或部分变体里出现，并统一限制 100 字。
    - `index` 是确定式的伪随机：同样的角色 + 同样的历史长度 → 同样的变体。
      这样你可以复现问题，测试也不必 mock 随机数。
    """
    # ------------------------------------------------------------------
    # 第 1 步：把角色数据里要用到的字段取出来，并给空值兜底。
    # ------------------------------------------------------------------
    style = character.personality.speech_style
    mood = character.state.mood or "说不上来"
    latest = (
        character.life_events[-1].description.rstrip("。")
        if character.life_events
        else "这些天没什么大事"
    )
    # rstrip("。") 是因为模板后面会自己加句号或逗号，避免出现"。。"或"。，"。
    goal = (character.state.current_goal or "把手头的事做好").rstrip("。")
    flavor = _quirk_flavor(character)

    # ------------------------------------------------------------------
    # 第 2 步：找"上一位不是自己的说话人"。
    # ------------------------------------------------------------------
    # `say()` 在调用本函数前刚把玩家的新事件塞进 recent_events，
    # 所以如果只看 recent_events[-1]，拿到的通常是玩家而非 NPC 上一句；
    # 先过滤掉自己说过的话（speaker == 当前 NPC 名字），让"接话"更自然。
    # 若过滤后为空（比如历史上只有 NPC 自己说过话），就退回原始列表。
    others = [
        event
        for event in recent_events
        if event.get("speaker") != character.identity.name
    ]
    last = (others or list(recent_events))[-1] if recent_events else None

    # ------------------------------------------------------------------
    # 第 3 步：确定第几号变体。
    # ------------------------------------------------------------------
    # 教学注解：这不是随机数！`sum(ord(ch) ...)` 把角色 id 的字符码加起来，
    # 再加历史条数，对 3 取模，得到 0/1/2。效果是：
    # - 同一角色在历史变长后，说法会轮换（看起来不总是一句）；
    # - 同样的输入永远得到同样的输出，测试可以稳定断言。
    index = (len(recent_events) + sum(ord(ch) for ch in character.id)) % 3

    # ------------------------------------------------------------------
    # 第 4 步：按"玩家是否主动说话 / 有没有历史 / 是否首次开口"分三支。
    # ------------------------------------------------------------------
    if player_text:
        # 分支 A：玩家主动开口。先接住玩家的话头，再落到角色自己的目标。
        # clip(player_text, 18)：自由输入最多 80 字，但模板里只引用前 18 字，
        # 否则一句引用就会把整条回复撑到 100 字上限以上，且在立绘旁被截断。
        ask = clip(player_text, 18)
        if style.length == "terse":
            # 短句角色：句子短、停顿多，不展开讲心情。
            variants = [
                f"“{ask}”啊。还行。眼下只惦记着{goal}。",
                f"嗯，“{ask}”。{flavor}手头还得{goal}。",
                f"“{ask}”……这事一两句说不清。眼下得先{goal}。",
            ]
        elif style.length == "verbose":
            # 话多角色：可以提心情 / 最近经历，但仍控制在 3 个分句内。
            variants = [
                (
                    f"你问“{ask}”啊。说实话，我这两天{mood}，"
                    f"脑子里总绕着{latest}。眼下还得先{goal}。"
                ),
                (
                    f"“{ask}”这话让我停了半拍。{flavor}"
                    f"最近总想起{latest}，等{goal}，回头细聊。"
                ),
                (
                    f"说到“{ask}”，{flavor}这两天心里{mood}，"
                    f"手头还得先{goal}。"
                ),
            ]
        else:
            # 普通角色：介于两者之间，部分变体带心情或经历。
            variants = [
                f"“{ask}”啊。{flavor}我这两天{mood}，正惦记着{goal}呢。",
                f"你问“{ask}”——{flavor}最近总想起{latest}，等{goal}，回头细聊。",
                f"“{ask}”嘛，{flavor}眼下得先{goal}，别的还没顾上。",
            ]
    elif last:
        # 分支 B：没有本轮玩家文本，但历史里有人说过话（比如自动触发）。
        # 先选一个"承接上一位说话人"的引子，再拼目标 / 心情。
        speaker = last.get("speaker", "有人")
        topic_variants = [
            f"接着{speaker}刚才的话头",
            f"说到{speaker}刚才提的事",
            f"{speaker}刚才那句话",
        ]
        topic = topic_variants[index]
        variants = [
            f"{topic}，{flavor}我眼下还得先{goal}。",
            f"{topic}啊。我这两天{mood}，等{goal}再说。",
            f"{topic}我听见了。{flavor}手头还得先{goal}。",
        ]
    else:
        # 分支 C：完全没有历史，是真正的"第一句"。不提上一位说话人，
        # 只给一个带角色风味的日常状态。
        variants = [
            f"{flavor}我正忙着{goal}，一时走不开。",
            f"这两天{mood}，心里惦记着{goal}。",
            f"码头也没什么新鲜事，我得先{goal}。",
        ]

    # ------------------------------------------------------------------
    # 第 5 步：统一收尾。
    # ------------------------------------------------------------------
    # 正文区在宽立绘旁边只有约 4 行高，离线回复也向 API 的 100 字上限看齐。
    # 注意是在选出变体之后统一 clip，保证无论哪条分支、哪个角色都不会超长。
    return clip(variants[index], 100)


def greeting_line(character: Character) -> str:
    """走近 NPC 时的第一句招呼。

    这句话**永远本地生成**，不调用 API。原因：
    - 打开对话框应该是瞬间的，不能等网络；
    - 玩家还没开口，没必要先花一次 token；
    - 之后的 1/2/3 选项或自由输入才会真正触发对话。

    招呼语只写动作和眼前的事，不直接把"心情是……"念出来，
    否则玩家一打开对话框就会觉得像在读设定表。

    教学注解：
    - "（她抬眼看你。）"这种括号动作只是本地氛围描写，不会进入日志或
      模型历史——它只在打开对话框时显示，玩家之后选话题才会触发 say()。
    - 不同 `speech_style.length` 给不同长度的招呼，让角色一开口就有区分度；
      但三种都只包含"动作 + 眼前目标"，不读取 mood，避免状态播报感。
    """
    goal = (character.state.current_goal or "手头的事").rstrip("。")
    style = character.personality.speech_style
    # NPC 目前只有"男 / 女"两种设定；未知性别默认用"他"。
    pronoun = "她" if character.identity.gender == "女" else "他"

    if style.length == "terse":
        # 短句角色：动作短、问句短、马上回到自己的事。
        return f"（{pronoun}抬眼看你。）有事？我还得先{goal}。"
    if style.length == "verbose":
        # 话多角色：动作更具体，招呼更长，但仍在两句话以内。
        return (
            f"（{pronoun}放下手里的活。）你来得正好。"
            f"我正惦记着{goal}，一时走不开。"
        )
    # 普通角色：用名字而不是代词开头，语气最平和。
    return f"（{character.identity.name}朝你点点头。）来啦？我正忙着{goal}呢。"
