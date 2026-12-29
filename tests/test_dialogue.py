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

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from data import load_characters
from dialogue_engine import DialogueEngine
from llm import DeepSeekConfig, build_messages, greeting_line, offline_reply


class DialogueEngineTests(unittest.TestCase):
    """每个测试方法执行前都会跑一遍 setUp，执行后再跑 tearDown。"""

    def setUp(self) -> None:
        # load_characters() 每次返回全新的角色对象，防止测试之间共享可变状态。
        self.characters = load_characters()
        # 第一位固定是陈海生；后面用 self.chen，不依赖列表顺序以外的假设。
        self.chen = self.characters[0]
        # 每个测试有独立临时目录，不会改动真实游戏日志或 API 冷却文件。
        # TemporaryDirectory 在 cleanup() 时递归删除目录，测试失败也会执行 tearDown。
        self.tempdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tempdir.name)

    def tearDown(self) -> None:
        self.tempdir.cleanup()

    def _engine(self, **kwargs) -> DialogueEngine:
        """构造一个"路径隔离"的引擎；其余参数（force_offline/chat_fn/...）透传。

        教学注解：**kwargs 的作用是把"隔离日志"这件每测试都要做的事集中在一处，
        各个测试只写自己关心的参数。注意 `**kwargs` 放在显式参数之后，
        如果测试传了 log_path 会触发 TypeError（重复关键字），正好防止误用。
        """
        return DialogueEngine(
            self.characters,
            log_path=self.root / "dialogue.jsonl",
            state_path=self.root / "api_state.json",
            **kwargs,
        )

    def test_offline_reply_does_not_use_api(self) -> None:
        # 验证目标：force_offline=True 时绝不调用 API，日志格式严格三字段。
        engine = self._engine(force_offline=True)
        reply = engine.say(self.chen, "今天过得怎么样？")

        self.assertFalse(reply.via_api)
        self.assertEqual(reply.reason, "offline-forced")
        self.assertIn("今天过得怎么样", reply.text)

        # 一次对话应写入两条事件：玩家 + NPC。
        lines = (self.root / "dialogue.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 2)

        events = [json.loads(line) for line in lines]
        self.assertEqual(events[0]["speaker"], "你")
        self.assertEqual(events[1]["speaker"], self.chen.identity.name)
        for event in events:
            self.assertEqual(set(event), {"speaker", "text", "time"})

    def test_api_is_used_once_then_cooldown(self) -> None:
        # 验证目标：显式设置 600 秒冷却后，第二次 say() 被闸门拦下，不发请求。
        # 注意：生产默认是 0（不冷却）；这里必须显式传 min_interval_seconds=600，
        # 否则第二次会真的再调用 fake_chat，len(calls) 会变成 2。
        calls: list[list[dict[str, str]]] = []

        def fake_chat(messages, config):
            # 假网络函数：记录收到的 messages 并返回固定台词。
            # 它替代了 deepseek_chat，所以整个测试不联网、不花钱。
            calls.append(messages)
            return "海风不错，今天鱼也多。"

        # 注入假的网络函数和固定时钟，验证冷却逻辑时不联网、不等待。
        # clock=lambda: 1000.0：第一次和第二次拿到的时间戳完全相同，
        # 差值 0 < 600，必然命中冷却；同时每次写日志的时间也是同一个值。
        engine = self._engine(
            force_offline=False,
            config=DeepSeekConfig(api_key="测试-key", model="test-model"),
            chat_fn=fake_chat,
            clock=lambda: 1000.0,
            min_interval_seconds=600,
        )

        first = engine.say(self.chen, "你好")
        second = engine.say(self.chen, "再聊聊？")

        # 第一轮：允许调用，via_api=True，reason="api"。
        self.assertTrue(first.via_api)
        self.assertEqual(first.reason, "api")
        # 第二轮：被冷却拦截，走本地模板，reason="min-interval"。
        self.assertFalse(second.via_api)
        self.assertEqual(second.reason, "min-interval")
        # 关键断言：第二次不能真的发请求。calls 里只有第一轮的 messages。
        self.assertEqual(len(calls), 1)

    def test_api_failure_falls_back_to_template(self) -> None:
        # 验证目标：网络函数抛异常时游戏不崩溃，自动降级成本地模板。
        def broken_chat(messages, config):
            raise RuntimeError("模拟断网")

        engine = self._engine(
            force_offline=False,
            config=DeepSeekConfig(api_key="测试-key"),
            chat_fn=broken_chat,
        )
        reply = engine.say(self.chen, "你在忙什么？")
        self.assertFalse(reply.via_api)
        # 只断言前缀：reason 形如 "api-error:RuntimeError"，异常类名是细节。
        self.assertTrue(reply.reason.startswith("api-error:"))

    def test_build_messages_stable_prefix(self) -> None:
        # 验证目标：prompt 第一条 system 是稳定前缀，不同玩家输入时逐字一致。
        first = build_messages(self.chen, [], player_text="你好")
        second = build_messages(self.chen, [], player_text="再见")
        # 第一条 system 消息必须逐字一致，方便服务端缓存。
        # 这是一个"防回归"测试：以后往 stable_card 里塞当前时间/随机数会立刻失败。
        self.assertEqual(first[0]["content"], second[0]["content"])
        self.assertEqual(first[0]["role"], "system")

    def test_from_env_defaults_to_no_cooldown(self) -> None:
        # 验证目标：不设环境变量时，默认冷却为 0，而不是旧版的 600。
        # 教学注解：为什么不能直接 assertEqual(DeepSeekConfig.from_env().min_interval_seconds, 0)？
        # 因为开发机/CI 可能恰好设了 DEEPSEEK_MIN_INTERVAL_SECONDS=600，那样
        # 测到的就不是"默认值"而是环境值。mock.patch.dict 临时改环境变量，
        # clear=False 保留其他变量，pop 只摘掉冷却这一条；退出 with 后自动恢复。
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("DEEPSEEK_MIN_INTERVAL_SECONDS", None)
            config = DeepSeekConfig.from_env()
        self.assertEqual(config.min_interval_seconds, 0)

    def test_build_messages_does_not_duplicate_current_player_line(self) -> None:
        # 验证目标：
        # 1) 本轮玩家原话只作为最后一条 user 消息出现，且不带旧版"玩家说：…"壳；
        # 2) system 的 [最近对话] 里不再重复同一句话；
        # 3) 动态提示包含"现实世界"，确保模型可以自然聊镇外常识。
        #
        # 为什么构造这条 events？因为真实 say() 会先把玩家事件写进历史，
        # 再调用 build_messages()；这里手工模拟"历史末尾正好是当前玩家发言"。
        events = [
            {"speaker": "你", "text": "上海在哪？", "time": "2026-12-27T00:00:00Z"}
        ]
        messages = build_messages(self.chen, events, player_text="上海在哪？")
        # 断言 1：最后一条恰好等于 {role: user, content: 玩家原话}。
        self.assertEqual(messages[-1], {"role": "user", "content": "上海在哪？"})
        # 断言 2：messages[1] 是动态 system（索引 0 是稳定角色卡）；
        # 其中不应再出现"上海在哪？"，说明去重生效。
        self.assertNotIn("上海在哪？", messages[1]["content"])
        # 断言 3：动态 system 里包含允许现实世界常识的提示词。
        self.assertIn("现实世界", messages[1]["content"])

    def test_offline_lines_stay_short_and_skip_mood_narration(self) -> None:
        # 验证目标：离线模板也要像随口聊天：
        # - 招呼语不出现"情绪是……"这种状态播报；
        # - 即使玩家输入 80 字长句，回复也 <= 100 字（大立绘旁放得下）；
        # - 回复不出现旧模板的"我现在的感觉就是……"。
        # 教学注解：long_ask 故意用 80 个"你"，让 offline_reply 里的
        # clip(player_text, 18) 走截断路径，验证截断后拼出来的整句仍不超长。
        long_ask = "你" * 80
        for character in self.characters:
            # subTest 让四位居民各自独立通过/失败：
            # 如果只有苏遥失败，报错会标出 character="su_yao"。
            with self.subTest(character=character.id):
                greeting = greeting_line(character)
                self.assertNotIn("情绪是", greeting)
                # 历史长度 0/1/2 会让 offline_reply 的 index 分别取到 3 个变体，
                # 所以循环 3 次确保三种文案都过一遍长度和模板腔检查。
                for count in range(3):
                    events = [
                        {"speaker": "你", "text": "随便聊聊", "time": "t"}
                    ] * count
                    reply = offline_reply(character, events, player_text=long_ask)
                    self.assertLessEqual(len(reply), 100)
                    self.assertNotIn("我现在的感觉就是", reply)

    def test_greeting_does_not_write_log(self) -> None:
        # 验证目标：greeting() 是本地招呼，不应产生对话日志（更不该花钱）。
        engine = self._engine(force_offline=True)
        text = engine.greeting(self.chen)
        self.assertTrue(text)
        # 连日志文件都不应该被创建：打开对话框本身不算一轮对话。
        self.assertFalse((self.root / "dialogue.jsonl").exists())


if __name__ == "__main__":
    unittest.main()
