"""对话引擎：把"玩家说话"变成"NPC 回一句"，并负责成本闸门和日志。

它介于 pygame 和 llm.py 之间：

    pygame 对话框
        │  玩家选了"今天过得怎么样？"
        ▼
    DialogueEngine.say(角色, 玩家台词)
        ├─ 先记一条玩家事件（speaker="你"）
        ├─ 判断能不能真实调用 API
        │    ├─ 能：build_messages -> deepseek_chat
        │    └─ 不能：offline_reply（本地模板）
        ├─ 记一条 NPC 事件
        └─ 追加写入 logs/dialogue.jsonl

为什么要单独一个引擎？
- 游戏循环只关心"有没有结果"，不关心 HTTP 怎么发；
- 成本规则集中在一个地方，不会这里漏一个、那里漏一个；
- 日志格式统一，以后想接 Web 或做回放，直接读同一个 jsonl 即可。

线程模型
--------
`deepseek_chat` 是阻塞的，可能等十几秒。主循环绝对不能直接调用。
World 会开一个后台线程调用 `say()`，主循环继续画"对方正在想…"。
同一个引擎同一时间只处理一轮对话（`self._lock`），避免连点选项时
同时发两个请求、烧两份 token。

教学注解：锁 ≠ 冷却
-------------------
- `self._lock` 只保证"串行"：两个线程同时调用 say() 时，第二个会等第一个
  释放锁后再继续，不会同时发两个 HTTP 请求。
- 但"第二个要不要真的再发一次"由 `_api_allowed()` 决定：
  默认 `min_interval_seconds = 0` → 第二个也会真实调用；
  显式设成 600 → 第二个看到 `now - last < 600`，返回 `min-interval` 走本地模板。
- UI 层的 `_pending` 则是第三道防抖：正在等待回复时直接忽略新的按键。

所以默认配置下的防连点主要靠 UI 的 `_pending`；想靠引擎省钱，就显式设冷却。
"""

from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence

from characters.model import Character
from llm import (
    ChatFn,
    DeepSeekConfig,
    Event,
    build_messages,
    clean_text,
    deepseek_chat,
    event_to_jsonl,
    greeting_line,
    make_event,
    offline_reply,
)
from settings import (
    API_STATE_FILE,
    DIALOGUE_LOG,
    HISTORY_LIMIT,
)

PLAYER_SPEAKER = "你"
MAX_EVENTS_IN_MEMORY = 200


@dataclass(frozen=True)
class Reply:
    """一次 NPC 回复的结果，附带"是否真的花了 token"的审计信息。"""

    text: str
    via_api: bool
    reason: str


def _truthy(value: str | None) -> bool:
    return (value or "").strip().lower() in {"1", "true", "yes", "on"}


class DialogueEngine:
    """管理所有角色的对话历史、API 冷却和本地降级。"""

    def __init__(
        self,
        characters: Sequence[Character],
        *,
        config: DeepSeekConfig | None = None,
        force_offline: bool | None = None,
        log_path: Path = DIALOGUE_LOG,
        state_path: Path = API_STATE_FILE,
        history_limit: int = HISTORY_LIMIT,
        min_interval_seconds: int | None = None,
        chat_fn: ChatFn = deepseek_chat,
        clock: Callable[[], float] = time.time,
    ) -> None:
        if not characters:
            raise ValueError("至少需要一个角色")

        # 以角色 id 建索引；注入 chat_fn 和 clock 让测试能替换网络和时间。
        self.characters = {character.id: character for character in characters}
        self.config = config or DeepSeekConfig.from_env()

        if force_offline is None:
            self.force_offline = _truthy(os.getenv("FISHERMAN_OFFLINE")) or _truthy(
                os.getenv("DEEPSEEK_OFFLINE")
            )
        else:
            self.force_offline = force_offline

        self.log_path = Path(log_path)
        self.state_path = Path(state_path)
        self.history_limit = max(1, int(history_limit))
        # 冷却间隔的三层优先级：显式参数 > config > 默认值。
        # 教学注解：这里的 `if min_interval_seconds is None` 不能用 `or` 代替！
        # 如果写成 `min_interval_seconds or self.config.min_interval_seconds`，
        # 传入 0（"明确要求不冷却"）会被当成假值，错误地回退到 config。
        # 必须用 `is None` 区分"没传"和"传了 0"。max(0, ...) 再把负数钳成 0。
        self.min_interval_seconds = max(
            0,
            int(
                self.config.min_interval_seconds
                if min_interval_seconds is None
                else min_interval_seconds
            ),
        )
        self.chat_fn = chat_fn
        self.clock = clock

        # 内存里保留最近一部分事件用于 prompt；完整历史在 jsonl 里。
        self.events: list[Event] = self._load_events()
        self._last_api_at: dict[str, float] = self._load_api_state()
        self._lock = threading.Lock()
        self.last_reason = "idle"

        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self.state_path.parent.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # 公开属性：给 UI 显示状态用
    # ------------------------------------------------------------------

    @property
    def api_enabled(self) -> bool:
        """配置了 key 且没有强制离线，才叫"在线"。"""
        return self.config.enabled and not self.force_offline

    @property
    def status_text(self) -> str:
        if self.api_enabled:
            return f"DeepSeek 在线 · {self.config.model}"
        if self.force_offline:
            return "离线模板（已强制离线）"
        return "离线模板（没有 API Key）"

    def recent(self, limit: int = 12) -> list[Event]:
        """返回最近若干条事件的副本，避免 UI 拿到内部列表后误改。"""
        return [dict(event) for event in self.events[-limit:]]

    def greeting(self, character: Character) -> str:
        """走近时的第一句招呼：纯本地，瞬间显示，不花 token。"""
        return greeting_line(character)

    # ------------------------------------------------------------------
    # 核心：玩家说一句，NPC 回一句
    # ------------------------------------------------------------------

    def say(self, character: Character, player_text: str) -> Reply:
        """同步执行一轮对话。**必须在后台线程里调用**，否则会卡住窗口。"""
        text = clean_text(player_text)
        if not text:
            raise ValueError("玩家台词不能为空")

        # with 退出时自动释放锁，包括异常路径；一次完整的问答必须串行。
        with self._lock:
            # 1) 玩家的话先入历史。即使后面 API 失败，玩家也说过这句话。
            player_event = make_event(PLAYER_SPEAKER, text, clock=self.clock)
            self._append_event(player_event)

            # 2) 判断是否允许真实调用。
            allowed, reason = self._api_allowed(character)

            if not allowed:
                reply_text = offline_reply(
                    character,
                    self.events,
                    player_text=text,
                )
                reply_event = make_event(
                    character.identity.name,
                    reply_text,
                    clock=self.clock,
                )
                self._append_event(reply_event)
                self.last_reason = reason
                return Reply(reply_text, False, reason)

            # 3) 允许调用：先记时间，再发请求。
            #    这样即使请求失败，也不会在冷却期内反复重试、反复烧钱。
            # 先记录尝试时间而非成功时间：失败也占用冷却期。
            self._last_api_at[character.id] = self.clock()
            self._save_api_state()

            messages = build_messages(
                character,
                self.events,
                player_text=text,
                history_limit=self.history_limit,
            )
            try:
                reply_text = clean_text(self.chat_fn(messages, self.config))
                if not reply_text:
                    raise ValueError("空回复")
                via_api = True
                reason = "api"
            except Exception as exc:  # 网络、额度、格式问题都降级，不中断游戏
                # 只打印一行警告，不把整段异常抛给 pygame 主循环。
                print(f"[warn] DeepSeek 失败，改用本地模板：{exc}")
                reply_text = offline_reply(
                    character,
                    self.events,
                    player_text=text,
                )
                via_api = False
                reason = f"api-error:{type(exc).__name__}"

            reply_event = make_event(
                character.identity.name,
                reply_text,
                clock=self.clock,
            )
            self._append_event(reply_event)
            self.last_reason = reason
            return Reply(reply_text, via_api, reason)

    # ------------------------------------------------------------------
    # 成本闸门
    # ------------------------------------------------------------------

    def _api_allowed(self, character: Character) -> tuple[bool, str]:
        """返回 (是否允许, 原因)。原因会显示在 HUD 上，方便你确认没乱花钱。

        教学注解：这是"成本闸门"的核心，按从上到下的顺序短路判断。
        ------------------------------------------------
        1. `force_offline`：玩家/测试强制离线 → offline-forced；
        2. 没有 api_key → no-api-key；
        3. 冷却：`last` 存在且 `now - last < min_interval_seconds`
           → min-interval；
        4. 以上都没有命中 → api，允许真实调用。

        为什么返回 `(bool, str)` 而不是只返回 bool？
        因为 UI 需要知道"为什么走了本地模板"来显示原因，测试也需要断言
        具体命中了哪一条规则；只返回 bool 会丢失诊断信息。

        边界：当 `min_interval_seconds == 0` 时，`now - last < 0` 恒为假
        （正常时钟单调不减），所以第 3 条永远不会命中——这就是"默认不冷却"。
        冷却按角色 id 分别计算：陈海生冷却中，不妨碍和苏遥真实调用。
        """
        if self.force_offline:
            return False, "offline-forced"
        if not self.config.api_key:
            return False, "no-api-key"

        # 冷却按角色 id 分别计算；clock 返回 Unix 时间戳，单位为秒。
        # 教学注解：`last` 可能不存在（从没调用过），所以先判 `is not None`；
        # 不要用 `last or 0`——时间戳 0 是合法值，会被误当成"没有记录"。
        last = self._last_api_at.get(character.id)
        now = self.clock()
        if last is not None and now - last < self.min_interval_seconds:
            return False, "min-interval"
        return True, "api"

    def cooldown_remaining(self, character_id: str) -> int:
        """给 UI 用：距离这个角色下次可以真实调用还有几秒。

        返回值是 `int` 秒数：还剩 12.7 秒时返回 12（向下取整），
        没有记录、已经冷却完或默认 `min_interval_seconds == 0` 时返回 0。
        教学注解：`max(0, ...)` 防止时钟被测试调快/系统时间回拨时出现负数。
        """
        last = self._last_api_at.get(character_id)
        if last is None:
            return 0
        remaining = self.min_interval_seconds - (self.clock() - last)
        return max(0, int(remaining))

    # ------------------------------------------------------------------
    # 事件与持久化
    # ------------------------------------------------------------------

    def _append_event(self, event: Event) -> None:
        self.events.append(event)
        # 内存里只留最近 200 条，防止玩几个小时后越来越慢。
        if len(self.events) > MAX_EVENTS_IN_MEMORY:
            self.events = self.events[-MAX_EVENTS_IN_MEMORY:]

        # 日志用追加模式：一行一条 JSON，断电最多丢最后一行。
        try:
            # "a" 是追加模式；with 结束时自动关闭文件，异常也会关闭。
            with self.log_path.open("a", encoding="utf-8") as handle:
                handle.write(event_to_jsonl(event) + "\n")
        except OSError as exc:
            # 日志写失败不应该让游戏崩溃；控制台提醒即可。
            print(f"[warn] 无法写入对话日志：{exc}")

    def _load_events(self) -> list[Event]:
        """从 jsonl 读最近的历史，让下次启动还能接着聊。"""
        if not self.log_path.exists():
            return []

        events: list[Event] = []
        try:
            lines = self.log_path.read_text(encoding="utf-8").splitlines()
        except OSError:
            return []

        # 只读最后 60 行；prompt 本来也只带最近 20 条。
        # JSONL 每行是独立 JSON；坏行不会使其余有效历史全部丢失。
        for line in lines[-60:]:
            line = line.strip()
            if not line:
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not all(
                isinstance(event.get(key), str)
                for key in ("speaker", "text", "time")
            ):
                continue
            events.append(
                {
                    "speaker": event["speaker"],
                    "text": event["text"],
                    "time": event["time"],
                }
            )
        return events[-MAX_EVENTS_IN_MEMORY:]

    def _load_api_state(self) -> dict[str, float]:
        """读取"上次真实调用时间"，重启后仍按配置的冷却间隔判断。"""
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

    def _save_api_state(self) -> None:
        try:
            self.state_path.write_text(
                json.dumps(self._last_api_at, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError:
            pass
