"""渔夫小镇 · Pygame 本地版入口。

运行：
    python main.py

可选参数：
    python main.py --offline                 强制本地模板，不调用 DeepSeek
    python main.py --screenshot shot.png     不开窗口，保存一张截图后退出
    python main.py --screenshot shot.png --dialogue
                                             截图时顺便打开对话框

按键：
    WASD / 方向键   移动
    E / 空格        和身边的居民交谈
    1 / 2 / 3       选择对话话题
    4 / Esc         结束对话
    T / Enter       在对话中打开自由输入（Enter 发送，Esc 取消，Backspace 删除）
    H               查看对话记录
    F3              显示碰撞盒/坐标调试层
    Esc             退出游戏
"""

from __future__ import annotations

# argparse 是 Python 标准库的命令行参数解析模块，和 os、sys 一样随 Python 安装提供；
# 它不是本项目自己编写的模块，也不需要 pip 安装或联网下载。这里用它把
# `python main.py --offline` 这样的命令行参数解析成程序可读取的值。
import argparse
import os
import sys

# Pygame 导入时会检查这个环境变量：未设置或值为空时打印欢迎语；值非空时不打印。
# setdefault 只在变量尚未设置时填入 "1"，因此默认静音，同时保留用户预先设置的值。
# 注意环境变量的值都是字符串："0" 也是非空字符串，所以同样会静音，并不代表关闭隐藏。
# 想看到欢迎语，请在启动 Python 前删除这个变量，或把它设为空字符串。
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
# 允许显示系统原生输入法候选框。必须在 SDL 创建窗口（pygame 初始化）之前设置。
# 平时输入法被 prepare_input() 从窗口摘掉，不会弹出；只有对话框打开自由输入框时，
# enable_ime() 才把输入法挂回来，候选框此时才会出现。
os.environ.setdefault("SDL_IME_SHOW_UI", "1")


def parse_args() -> argparse.Namespace:
    # ArgumentParser 负责解析命令行；store_true 表示出现开关时为 True，
    # 否则为 False。metavar 只改变帮助信息中的占位符，不会检查文件路径。
    parser = argparse.ArgumentParser(description="渔夫小镇 Pygame 本地版")
    parser.add_argument(
        "--offline",
        action="store_true",
        help="强制使用本地模板，不调用 DeepSeek",
    )
    parser.add_argument(
        "--screenshot",
        metavar="PATH",
        help="无窗口渲染一帧并保存为 PNG，然后退出",
    )
    parser.add_argument(
        "--dialogue",
        action="store_true",
        help="配合 --screenshot，截图时打开第一位居民的对话框",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    if args.offline:
        # 必须在 World 创建前设置，DialogueEngine 初始化时会读取。
        os.environ["FISHERMAN_OFFLINE"] = "1"

    # 截图模式用 dummy 驱动：不需要真实显示器，CI/远程也能跑。
    if args.screenshot:
        os.environ["SDL_VIDEODRIVER"] = "dummy"
        os.environ["SDL_AUDIODRIVER"] = "dummy"

    # 注意：pygame 和项目模块都在这之后导入，
    # 这样上面的环境变量（尤其是 SDL_VIDEODRIVER）才会生效。
    import pygame

    from game.platform_input import detach_ime, prepare_input
    from game.world import World
    from settings import FPS, SCREEN_HEIGHT, SCREEN_WIDTH

    # 初始化已安装的 pygame 子模块；set_mode 的二元组是窗口宽、高（像素）。
    # 返回的 screen 是显示 Surface，之后所有绘图最终都要合成到这里。
    pygame.init()
    # set_caption 设置窗口标题，不会创建窗口；set_mode 才创建显示画布。
    pygame.display.set_caption("渔夫小镇 · Pygame 本地版")
    screen = pygame.display.set_mode((SCREEN_WIDTH, SCREEN_HEIGHT))
    # 关闭 SDL 文本输入并摘掉 Windows 输入法：
    # 否则中文输入法会截走 WASD/E/H，看起来像游戏死机。
    ime_detached = prepare_input()
    clock = pygame.time.Clock()

    world = World()

    # ---------- 截图模式 ----------
    if args.screenshot:
        world.prepare_screenshot(with_dialogue=args.dialogue)
        world.draw(screen)
        pygame.image.save(screen, args.screenshot)
        pygame.quit()
        print(f"截图已保存：{args.screenshot}")
        return 0

    # ---------- 正常游戏循环 ----------
    print("=" * 56)
    print("渔夫小镇 · Pygame 本地版")
    print(f"对话后端：{world.engine.status_text}")
    if ime_detached:
        print("输入法：已从游戏窗口分离（Windows）")
    elif sys.platform == "win32":
        print("输入法：未能自动分离；按键无反应时请按 Shift 切到英文输入")
    print("WASD/方向键移动，E/空格交谈，T/Enter 自由输入，H 看记录，F3 调试，Esc 退出")
    print("=" * 56)

    running = True
    while running:
        # tick 返回距离上一帧的毫秒数。限制最大 0.05 秒，
        # 防止拖动窗口后一帧跳太远、角色穿墙。
        dt = min(clock.tick(FPS) / 1000.0, 0.05)

        # get() 取出并清空当前事件队列；必须持续处理，窗口才能响应系统操作。
        for event in pygame.event.get():
            # 切回游戏窗口时，SDL 可能又把输入法挂回来，再摘一次。
            if event.type == pygame.WINDOWFOCUSGAINED:
                detach_ime()
                continue
            if world.handle_event(event) == "quit":
                running = False
                break

        if not running:
            break

        # 事件适合处理「按下了一次」，get_pressed 则提供当前各键的持续状态。
        keys = pygame.key.get_pressed()
        world.update(dt, keys)
        world.draw(screen)
        # 把已画好的显示 Surface 提交到窗口，而不是每画一个对象就刷新。
        pygame.display.flip()

    pygame.quit()
    return 0


if __name__ == "__main__":
    sys.exit(main())
