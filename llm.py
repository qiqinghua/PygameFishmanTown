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

DEFAULT_MODEL = "deepseek-flash"
DEFAULT_BASE_URL = "https://api.deepseek.com"
DEFAULT_HISTORY_LIMIT = 20
DEFAULT_TEMPERATURE = 0.8
DEFAULT_MAX_TOKENS = 180
# 同一角色两次真实调用之间至少隔多少秒；0 表示不限制，保证聊得下去。
DEFAULT_MIN_INTERVAL_SECONDS = 0

Event = dict[str, str]
ChatFn = Callable[[list[dict[str, str]], "DeepSeekConfig"], str]


class DeepSeekError(RuntimeError):
    """DeepSeek 调用失败。调用方应该降级到本地模板，而不是让游戏崩溃。"""


@dataclass(frozen=True)
class DeepSeekConfig:
    """一次进程内使用的 API 配置。

    frozen=True 表示创建后不能改，避免某个函数偷偷把 key 或模型换掉。
    `from_env()` 会从环境变量读取，方便你在 PowerShell 里临时设置。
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
        return bool(self.api_key)

    @classmethod
    def from_env(cls) -> "DeepSeekConfig":
        api_key = os.getenv("DEEPSEEK_API_KEY") or os.getenv("API_KEY") or None
        base_url = (
            os.getenv("DEEPSEEK_BASE_URL")
            or os.getenv("API_BASE")
            or DEFAULT_BASE_URL
        )
        model = os.getenv("DEEPSEEK_MODEL") or DEFAULT_MODEL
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
    """允许用户把 base_url 写成 `https://api.deepseek.com` 或完整 endpoint。"""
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
    """
    if not config.api_key:
        raise DeepSeekError("未配置 DEEPSEEK_API_KEY / API_KEY")

    payload = {
        "model": config.model,
        "messages": messages,
        "temperature": config.temperature,
        "max_tokens": config.max_tokens,
        "stream": False,
    }
    # Request 的 data 是 UTF-8 字节；headers 指定 JSON 和 Bearer 身份认证。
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

    try:
        data = json.loads(body)
        content = data["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise DeepSeekError("DeepSeek 返回格式异常") from exc

    text = clean_text(content)
    if not text:
        raise DeepSeekError("DeepSeek 返回了空台词")
    return text


def clean_text(value: object) -> str:
    """压成单行，并去掉模型偶尔包在外面的引号。

    事件协议要求 text 是字符串；多行台词会把对话框撑坏，所以统一压成一行。
    """
    if not isinstance(value, str):
        return ""
    # 无参数 split 会按连续空白拆分；join 用一个空格重新连接。
    normalized = " ".join(value.split())
    return normalized.strip().strip('"“”「」').strip()


def clip(text: str, limit: int) -> str:
    """按字符数截断，超出部分用省略号。中文按"字"算，不按字节算。"""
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
    """不额外调用 API 的本地摘要：说话人频次 + 最近三个片段。"""
    if not events:
        return "没有更早的对话。"
    # Counter 统计发言次数；most_common(4) 按频次取最多四位说话人。
    counts = Counter(event.get("speaker", "未知") for event in events)
    speakers = "、".join(
        f"{name} {count} 次" for name, count in counts.most_common(4)
    )
    snippets = " / ".join(
        f"{event.get('speaker', '?')}：{clip(event.get('text', ''), 24)}"
        for event in events[-3:]
    )
    return f"更早的 {len(events)} 条对话中，{speakers}；片段：{snippets}。"


def compact_context(
    events: Sequence[Event],
    limit: int = DEFAULT_HISTORY_LIMIT,
) -> tuple[str | None, list[Event]]:
    """把历史压到 `limit` 条以内：更早的做摘要，最近的保留原文。"""
    safe_limit = max(1, int(limit))
    all_events = list(events)
    if len(all_events) <= safe_limit:
        return None, all_events
    # 切片右端不包含在内；负索引从列表末尾计数。
    older = all_events[:-safe_limit]
    recent = all_events[-safe_limit:]
    return summarize_events(older), recent


def _format_recent_events(events: Sequence[Event]) -> str:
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
    """
    stable_card = render_stable_card(character)

    # say() 先把玩家事件写进日志，再调用本函数；这里去掉末尾的当前玩家发言，
    # 否则模型会同时从"最近对话"和 user 消息里看到两遍同一句话。
    history = list(recent_events)
    if player_text and history:
        last = history[-1]
        if (
            last.get("speaker") == "你"
            and str(last.get("text", "")).strip() == player_text.strip()
        ):
            history = history[:-1]
    summary, recent = compact_context(history, history_limit)

    latest_life_event = (
        character.life_events[-1].description
        if character.life_events
        else "最近没有特别的事。"
    )
    dynamic_lines = [
        render_dynamic_state(character),
        f"[最近经历] {latest_life_event}",
        f"[此刻场景] 你正在{character.state.location or '渔夫镇'}，玩家走到了你面前。",
    ]
    if summary:
        dynamic_lines.append(f"[较早对话摘要] {summary}")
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

    # Chat Completions 使用 role/content 字典序列；前缀稳定有利于服务端缓存，
    # 但是否命中缓存由服务端决定。
    messages = [
        {"role": "system", "content": stable_card},
        {"role": "system", "content": "\n".join(dynamic_lines)},
    ]

    if player_text:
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
    """
    style = character.personality.speech_style
    mood = character.state.mood or "说不上来"
    latest = (
        character.life_events[-1].description.rstrip("。")
        if character.life_events
        else "这些天没什么大事"
    )
    goal = (character.state.current_goal or "把手头的事做好").rstrip("。")
    flavor = _quirk_flavor(character)

    others = [
        event
        for event in recent_events
        if event.get("speaker") != character.identity.name
    ]
    last = (others or list(recent_events))[-1] if recent_events else None
    # 由事件数量和角色 id 确定变体，而非随机抽样：相同输入可重现。
    index = (len(recent_events) + sum(ord(ch) for ch in character.id)) % 3

    if player_text:
        # 用自己的口吻接住玩家的话头，再把话题落到眼前的事上。
        ask = clip(player_text, 18)
        if style.length == "terse":
            variants = [
                f"“{ask}”啊。还行。眼下只惦记着{goal}。",
                f"嗯，“{ask}”。{flavor}手头还得{goal}。",
                f"“{ask}”……这事一两句说不清。眼下得先{goal}。",
            ]
        elif style.length == "verbose":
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
            variants = [
                f"“{ask}”啊。{flavor}我这两天{mood}，正惦记着{goal}呢。",
                f"你问“{ask}”——{flavor}最近总想起{latest}，等{goal}，回头细聊。",
                f"“{ask}”嘛，{flavor}眼下得先{goal}，别的还没顾上。",
            ]
    elif last:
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
        variants = [
            f"{flavor}我正忙着{goal}，一时走不开。",
            f"这两天{mood}，心里惦记着{goal}。",
            f"码头也没什么新鲜事，我得先{goal}。",
        ]

    # 正文区在宽立绘旁边只有约 4 行高，离线回复也向 API 的 100 字上限看齐。
    return clip(variants[index], 100)


def greeting_line(character: Character) -> str:
    """走近 NPC 时的第一句招呼。

    这句话**永远本地生成**，不调用 API。原因：
    - 打开对话框应该是瞬间的，不能等网络；
    - 玩家还没开口，没必要先花一次 token；
    - 之后的 1/2/3 选项或自由输入才会真正触发对话。

    招呼语只写动作和眼前的事，不直接把"心情是……"念出来，
    否则玩家一打开对话框就会觉得像在读设定表。
    """
    goal = (character.state.current_goal or "手头的事").rstrip("。")
    style = character.personality.speech_style
    pronoun = "她" if character.identity.gender == "女" else "他"

    if style.length == "terse":
        return f"（{pronoun}抬眼看你。）有事？我还得先{goal}。"
    if style.length == "verbose":
        return (
            f"（{pronoun}放下手里的活。）你来得正好。"
            f"我正惦记着{goal}，一时走不开。"
        )
    return f"（{character.identity.name}朝你点点头。）来啦？我正忙着{goal}呢。"
