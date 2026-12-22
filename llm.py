"""和 LLM 打交道的纯逻辑层（不导入 pygame）。

这一层只做四件事：

1. 把角色设定 + 最近对话拼成 DeepSeek 能理解的 messages；
2. 真正发 HTTP 请求（只用 Python 标准库 urllib）；
3. 请求失败 / 没有 key / 冷却中时，用本地模板生成一句有角色感的台词；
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
- 同一个角色 10 分钟内只允许真实调用一次（在 dialogue_engine.py 里判断）。
- 本地模板不是"通用废话"，它会读取角色的心情、目标、说话风格和最近经历。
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
    min_interval_seconds: int = 600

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
                int(os.getenv("DEEPSEEK_MIN_INTERVAL_SECONDS", "600")),
            )
        except ValueError:
            min_interval = 600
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
    - 玩家主动说话时，把玩家的话作为最后一条 user 消息；
      模型只负责"回一句"，不要旁白、不要解释设定。
    """
    stable_card = render_stable_card(character)
    summary, recent = compact_context(recent_events, history_limit)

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
            "只输出一句中文台词，像在渔夫小镇里随口说话。",
            "不要旁白、不要加引号、不要解释设定，也不要复述角色卡。",
            "台词要能听出你的说话风格、当前心情和最近经历，控制在 100 字以内。",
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
                    "[对话对象] 玩家（刚来镇上的渔夫）正在直接和你说话。"
                    "只回应玩家，不要旁白、不要解释设定。"
                ),
            }
        )
        messages.append(
            {
                "role": "user",
                "content": (
                    f"玩家说：{player_text}\n"
                    "请用一句中文台词回应，保持你的说话风格、当前心情"
                    "和最近经历，100 字以内。"
                ),
            }
        )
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
    - speech_style.tone：warm / neutral / blunt / sarcastic
    - state.mood、state.current_goal
    - 最近一条 life_event
    - 最近对话里的上一位说话人
    - 玩家刚说的话（如果这次是玩家主动交谈）

    所以同一个 NPC 在"忙"和"闲"时，台词会不一样。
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
        # 玩家刚开口时，先把玩家的话头接住，再补自己的状态。
        ask = clip(player_text, 14)
        topic_variants = [
            f"你问“{ask}”啊",
            f"“{ask}”这话",
            f"说到“{ask}”",
        ]
    elif last:
        topic_variants = [
            f"刚才{last.get('speaker', '有人')}把话头递了过来",
            f"接着{last.get('speaker', '有人')}刚才的话头",
            f"{last.get('speaker', '有人')}刚才那句话还在耳边",
        ]
    else:
        topic_variants = [
            "码头上还没什么动静",
            "潮声比人声还响",
            "海风把话吹得有点散",
        ]
    topic = topic_variants[index]

    tone_open = {
        "blunt": "直说吧，",
        "warm": "你问这个，我就直说啦——",
        "sarcastic": "呵，",
        "neutral": "嗯，",
    }.get(style.tone, "嗯，")
    opening = f"{tone_open}{topic}。"

    if style.length == "terse":
        variants = [
            f"{opening}我心里{mood}，最近总想起{latest}。",
            f"{opening}{flavor}心里{mood}。最近总想起{latest}；眼下我只想{goal}。",
            f"{opening}别急。心里{mood}，最近总想起{latest}。",
        ]
    elif style.length == "verbose":
        variants = [
            (
                f"{opening}这话让我停了半拍。{flavor}我最近{mood}，"
                f"脑子里总绕着这件事：{latest}。至于{goal}，我想先看看潮水怎么走。"
            ),
            (
                f"{opening}{flavor}我这两天{mood}，反复想起{latest}。"
                f"所以{goal}这件事，我还得再想一层。"
            ),
            (
                f"{opening}听上去像一笔没调匀的颜色。{flavor}我最近{mood}。"
                f"最近的事是：{latest}。等我把{goal}想明白，也许就能画出来了。"
            ),
        ]
    else:
        variants = [
            f"{opening}{flavor}我这两天{mood}，最近总想起{latest}。眼下最想做的，是{goal}。",
            f"{opening}{flavor}最近总想起{latest}，心里就{mood}。所以我还惦记着{goal}。",
            f"{opening}{flavor}最近{mood}；{latest}。等忙完{goal}，再跟你细说。",
        ]

    return clip(variants[index], 150)


def greeting_line(character: Character) -> str:
    """走近 NPC 时的第一句招呼。

    这句话**永远本地生成**，不调用 API。原因：
    - 打开对话框应该是瞬间的，不能等网络；
    - 玩家还没开口，没必要先花一次 token；
    - 之后的 1/2/3 选项才会真正触发对话。
    """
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
