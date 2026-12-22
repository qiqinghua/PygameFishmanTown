"""输入法开关测试。

这里不测试 Windows API 有没有真的生效（那需要真实窗口，CI 上跑不了），
只测试"开关的状态机"是对的：

- 游戏启动后处于"关闭输入法"状态；
- 打开输入框时 enable_ime() 会把状态切成"允许输入"；
- 这期间窗口重新获得焦点，不应该又把输入法摘掉；
- 关闭输入框后 disable_ime() 恢复"关闭输入法"。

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


if __name__ == "__main__":
    unittest.main()
