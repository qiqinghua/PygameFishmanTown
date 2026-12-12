"""对话引擎测试：离线降级、成本闸门、日志格式。"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from data import load_characters
from dialogue_engine import DialogueEngine
from llm import DeepSeekConfig, build_messages


class DialogueEngineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.characters = load_characters()
        self.chen = self.characters[0]
        # 每个测试有独立临时目录，不会改动真实游戏日志或 API 冷却文件。
        self.tempdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tempdir.name)

    def tearDown(self) -> None:
        self.tempdir.cleanup()

    def _engine(self, **kwargs) -> DialogueEngine:
        return DialogueEngine(
            self.characters,
            log_path=self.root / "dialogue.jsonl",
            state_path=self.root / "api_state.json",
            **kwargs,
        )

    def test_offline_reply_does_not_use_api(self) -> None:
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
        calls: list[list[dict[str, str]]] = []

        def fake_chat(messages, config):
            calls.append(messages)
            return "海风不错，今天鱼也多。"

        # 注入假的网络函数和固定时钟，验证冷却逻辑时不联网、不等待。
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
        # 第二次不能真的发请求。
        self.assertEqual(len(calls), 1)

    def test_api_failure_falls_back_to_template(self) -> None:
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

    def test_build_messages_stable_prefix(self) -> None:
        first = build_messages(self.chen, [], player_text="你好")
        second = build_messages(self.chen, [], player_text="再见")
        # 第一条 system 消息必须逐字一致，方便服务端缓存。
        self.assertEqual(first[0]["content"], second[0]["content"])
        self.assertEqual(first[0]["role"], "system")

    def test_greeting_does_not_write_log(self) -> None:
        engine = self._engine(force_offline=True)
        text = engine.greeting(self.chen)
        self.assertTrue(text)
        self.assertFalse((self.root / "dialogue.jsonl").exists())


if __name__ == "__main__":
    unittest.main()
