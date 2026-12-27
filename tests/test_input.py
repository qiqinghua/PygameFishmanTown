"""输入法开关与对话框自由输入测试。

这里不测试 Windows API 有没有真的生效（那需要真实窗口，CI 上跑不了），
只测试两件事：

1. 输入法开关的状态机是对的：
   - 游戏启动后处于"关闭输入法"状态；
   - 打开输入框时 enable_ime() 会把状态切成"允许输入"；
   - 这期间窗口重新获得焦点，不应该又把输入法摘掉；
   - 关闭输入框后 disable_ime() 恢复"关闭输入法"。
2. 对话框在 dummy 驱动下能正确收集文字、处理拼写/退格/取消和长度限制，
   并把提交的文字经 World.handle_event 路由到回复逻辑。

状态机错了，玩家就会遇到两种相反的问题：
  * 平时按 WASD 被输入法吃掉（该关的时候没关）；
  * 想打字却打不出来（该开的时候没开）。
"""

from __future__ import annotations

import os
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame

from game import platform_input
from game.sprites import NPC
from game.ui import DialogueBox, MAX_INPUT_CHARS
from settings import SCREEN_HEIGHT, SCREEN_WIDTH


class InputSwitchTests(unittest.TestCase):
    # setUpClass 每个测试类执行一次；显示 Surface 必须先于输入法辅助函数创建。
    @classmethod
    def setUpClass(cls) -> None:
        pygame.init()
        pygame.display.set_mode((64, 64))

    def tearDown(self) -> None:
        # 每个测试结束后都回到"关闭输入法"，避免影响其他测试。
        platform_input.disable_ime()

    def test_prepare_input_disables_text_input(self) -> None:
        platform_input.prepare_input()
        self.assertFalse(platform_input._text_input_active)

    def test_enable_then_disable(self) -> None:
        platform_input.disable_ime()
        platform_input.enable_ime()
        self.assertTrue(platform_input._text_input_active)

        platform_input.disable_ime()
        self.assertFalse(platform_input._text_input_active)

    def test_focus_event_does_not_detach_while_typing(self) -> None:
        platform_input.enable_ime()
        try:
            # 正在输入时，焦点事件里调 detach_ime() 必须什么都不做，
            # 否则输入法被摘掉，玩家就打不出中文了。
            self.assertFalse(platform_input.detach_ime())
            self.assertTrue(platform_input._text_input_active)
        finally:
            platform_input.disable_ime()

    def test_place_ime_window_accepts_rect(self) -> None:
        # 只是保证不会抛异常；dummy 驱动下候选框位置没有实际意义。
        platform_input.place_ime_window(pygame.Rect(10, 10, 200, 30))


class DialogueInputTests(unittest.TestCase):
    """对话框自由输入：打开输入法、收集文字、提交和取消。"""

    @classmethod
    def setUpClass(cls) -> None:
        if pygame.display.get_surface() is None:
            pygame.init()
            pygame.display.set_mode((64, 64))

    def setUp(self) -> None:
        platform_input.disable_ime()
        self.box = DialogueBox()
        self.npc = NPC("chen", "陈海生", 0, 0, home_name="海生船屋")
        self.box.open(self.npc, "你好。")

    def tearDown(self) -> None:
        self.box.close()
        platform_input.disable_ime()

    def _open_input(self) -> None:
        self.box.handle_event(pygame.event.Event(pygame.KEYDOWN, {"key": pygame.K_t}))
        self.assertTrue(self.box.state is not None)
        self.assertTrue(self.box.state.input_active)

    def _text(self, text: str) -> None:
        self.box.handle_event(pygame.event.Event(pygame.TEXTINPUT, {"text": text}))

    def _key(self, key: int):
        return self.box.handle_event(pygame.event.Event(pygame.KEYDOWN, {"key": key}))

    def test_t_opens_input_and_enter_submits(self) -> None:
        self._open_input()
        # 打开输入框期间输入法必须处于"允许输入"状态。
        self.assertTrue(platform_input._text_input_active)

        self._text("今")
        self._text("天钓到了什么？")
        self.assertEqual(self.box.state.input_text, "今天钓到了什么？")

        action = self._key(pygame.K_RETURN)
        self.assertEqual(action, ("say", "今天钓到了什么？"))
        self.assertFalse(self.box.state.input_active)
        self.assertFalse(platform_input._text_input_active)

    def test_enter_also_opens_input(self) -> None:
        self.box.handle_event(
            pygame.event.Event(pygame.KEYDOWN, {"key": pygame.K_RETURN})
        )
        self.assertTrue(self.box.state.input_active)

    def test_composition_backspace_and_escape_cancel(self) -> None:
        self._open_input()
        self._text("hello")
        self.box.handle_event(
            pygame.event.Event(pygame.TEXTEDITING, {"text": "ni", "start": 0, "length": 2})
        )
        self.assertEqual(self.box.state.composition, "ni")
        # 拼写中的 Backspace/Enter 交给输入法，不能删已上屏文字，也不能发送。
        self.assertIsNone(self._key(pygame.K_BACKSPACE))
        self.assertEqual(self.box.state.input_text, "hello")
        self.assertIsNone(self._key(pygame.K_RETURN))
        self.assertTrue(self.box.state.input_active)

        # 上屏后多出汉字，拼写提示清空。
        self._text("你")
        self.assertEqual(self.box.state.input_text, "hello你")
        self.assertEqual(self.box.state.composition, "")

        # 拼写为空时 Backspace 删除最后一个已上屏字符。
        self._key(pygame.K_BACKSPACE)
        self.assertEqual(self.box.state.input_text, "hello")

        # 第一次 Esc 退出输入框但不关闭对话框；对话框仍在，输入法被摘掉。
        self.assertIsNone(self._key(pygame.K_ESCAPE))
        self.assertFalse(self.box.state.input_active)
        self.assertTrue(self.box.visible)
        self.assertFalse(platform_input._text_input_active)

        # 第二次 Esc（普通模式）才关闭对话。
        self.assertEqual(self._key(pygame.K_ESCAPE), ("close", 0))

    def test_input_length_newlines_and_empty_submit(self) -> None:
        self._open_input()
        # 空内容或只有空白时按 Enter 不发送，也不退出输入模式。
        self.assertIsNone(self._key(pygame.K_RETURN))
        self._text("   ")
        self.assertIsNone(self._key(pygame.K_RETURN))
        self.assertTrue(self.box.state.input_active)

        self._text("第一行\n第二行")
        self.assertEqual(self.box.state.input_text, "   第一行第二行")

        self._text("字" * (MAX_INPUT_CHARS + 10))
        self.assertEqual(len(self.box.state.input_text), MAX_INPUT_CHARS)

    def test_input_truncates_at_limit_and_submits(self) -> None:
        self._open_input()
        self._text("字" * (MAX_INPUT_CHARS + 10))
        expected = "字" * MAX_INPUT_CHARS
        self.assertEqual(self.box.state.input_text, expected)
        self.assertEqual(self._key(pygame.K_RETURN), ("say", expected))

    def test_typing_animation_completes_before_opening_input(self) -> None:
        # set_reply 后 visible_chars=0，处于打字机动画中。
        self.box.set_reply("这是一句比较长的回复。", via_api=False, reason="offline-forced")
        self.assertTrue(self.box.state.typing)
        self.assertIsNone(self._key(pygame.K_t))
        self.assertFalse(self.box.state.input_active)
        self.assertFalse(self.box.state.typing)
        # 再按一次才真正打开输入框。
        self.assertIsNone(self._key(pygame.K_t))
        self.assertTrue(self.box.state.input_active)

    def test_draw_input_box_with_composition_and_long_text(self) -> None:
        self._open_input()
        self._text("字" * 60)
        self.box.handle_event(pygame.event.Event(pygame.TEXTEDITING, {"text": "pinyin"}))
        surface = pygame.Surface((SCREEN_WIDTH, SCREEN_HEIGHT))
        self.box.draw(surface)

    def test_portrait_assets_load_and_draw_for_all_npcs(self) -> None:
        # 四位居民都要有透明立绘；缺图时应退回像素头像而不是让对话框报错。
        from data import load_characters
        from game.ui import load_portrait

        characters = load_characters()
        surface = pygame.Surface((SCREEN_WIDTH, SCREEN_HEIGHT))
        for character in characters:
            with self.subTest(character=character.id):
                portrait = load_portrait(character.id)
                self.assertIsNotNone(portrait)
                self.assertGreater(portrait.get_height(), 200)
                npc = NPC(
                    character.id,
                    character.identity.name,
                    0,
                    0,
                    home_name="测试地点",
                )
                self.box.open(npc, "你好。")
                self.box.draw(surface)
                self.box.close()
        self.assertIsNone(load_portrait("__missing__"))

    def test_limit_text_lines_truncates_with_ellipsis(self) -> None:
        # 窄正文区放不下超长回声/回复时，只保留限定行数并在末尾加省略号。
        from game.ui import limit_text_lines
        from settings import load_font

        lines = limit_text_lines(load_font(15), "字" * 80, 460, 2)
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[-1].endswith("…"))

    def test_world_routes_free_text_to_reply_handler(self) -> None:
        # 用真实 World 验证事件接线：TEXTINPUT 必须在对话框可见时被接住。
        from game.world import World

        world = World()
        world.dialogue_box.open(world.npcs[0], "你好。")
        captured: list[str] = []
        world._start_reply = lambda text: captured.append(text)  # type: ignore[method-assign]

        world.handle_event(pygame.event.Event(pygame.KEYDOWN, {"key": pygame.K_RETURN}))
        world.handle_event(pygame.event.Event(pygame.TEXTINPUT, {"text": "自由聊天"}))
        world.handle_event(pygame.event.Event(pygame.KEYDOWN, {"key": pygame.K_RETURN}))

        self.assertEqual(captured, ["自由聊天"])
        self.assertFalse(platform_input._text_input_active)
        self.assertFalse(world.dialogue_box.state.input_active)


if __name__ == "__main__":
    unittest.main()
