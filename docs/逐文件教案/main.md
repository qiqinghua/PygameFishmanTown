# main.py：程序入口和游戏循环

**建议课时**：45 分钟。**前置**：函数、条件、循环、命令行。**目标**：能解释启动顺序、事件与按键状态的区别，并说出一帧如何产生。

## 职责与流程

入口先设置环境变量（隐藏 pygame 欢迎语，并在创建窗口前设 `SDL_IME_SHOW_UI=1` 以显示系统候选框），再延迟导入 pygame 和 `World`；之后初始化 pygame、设置窗口标题与尺寸、`prepare_input()` 先关闭输入法、创建 `Clock` 和 `World`。截图模式绘制一帧后保存并退出；正常模式循环把**所有事件**交给 `world.handle_event(event)`（含输入框用到的 `TEXTINPUT` / `TEXTEDITING`），更新世界、绘制、显示，最后 `pygame.quit()`。`if __name__ == "__main__"` 保证被其他模块导入时不会自动启动游戏，`sys.exit(main())` 将返回值作为退出码。

## 精读关键语句

- `ArgumentParser(description=...)` 定义帮助信息；`add_argument("--offline", action="store_true")` 让开关存在时为真。`--screenshot PATH` 接收路径，`metavar` 仅改变帮助中展示的名称；`--dialogue` 只有截图时被使用。
- `os.environ.setdefault(键, 值)` 只在变量未设置时写入：`PYGAME_HIDE_SUPPORT_PROMPT="1"` 静音欢迎语，`SDL_IME_SHOW_UI="1"` 允许显示 Windows 输入法候选框（SDL 默认 `"0"` 会隐藏）。截图模式则直接指定 SDL dummy 驱动。驱动和 SDL 提示都必须在 pygame 初始化之前设置，因而 pygame 导入被放在配置之后。
- `prepare_input()` 在 `display.set_mode()` 之后调用，平时关掉输入法；自由输入框打开时由 `DialogueBox.open_input()` 临时挂回。`WINDOWFOCUSGAINED` 里再调 `detach_ime()`；若此时正在输入，`platform_input` 的 `_text_input_active` 会把它变成空操作。
- `pygame.init()` 初始化 pygame 模块；`display.set_mode((宽, 高))` 返回显示用 Surface；`Clock()` 创建计时器。
- `clock.tick(FPS)` 限制帧率并返回距离上一帧的毫秒数；除以 1000 得秒，`min(..., 0.05)` 限制单次模拟时间，降低卡顿后穿墙风险，但不等于完全消除穿墙。
- `event.get()` 取出并清空事件队列；`KEYDOWN` 等事件表示发生了一次，`key.get_pressed()` 是当前按住状态。`World` 决定事件如何解释：对话框打开时普通按键、`TEXTINPUT`、`TEXTEDITING` 都转给 `DialogueBox.handle_event()`；`TEXTINPUT` 是已上屏文字，`TEXTEDITING` 只是输入法拼音预览。
- `world.update(dt, keys)` 改状态，`world.draw(screen)` 画到屏幕 Surface，`display.flip()` 更新整个显示画面。`image.save(screen, 路径)` 保存截图。

## 课堂实验

在根目录运行 `python main.py --offline --screenshot /tmp/town.png --dialogue`（Windows 可将路径替换为 `town.png`）。比较有无 `--dialogue` 的截图，并跟踪 `prepare_screenshot`。普通模式按 F3、移动并关闭窗口，观察入口与 `World` 的职责边界；走到 NPC 前按 E 打开对话，再按 T 打开自由输入框，用中文输入法打字并按 Enter 发送，观察输入框、候选框与 `Esc` 取消。

## 检查与参考答案

1. 为什么不能把阻塞网络请求放在循环里？**答**：等待期间无法持续处理事件和绘图，窗口会卡住。
2. 60 FPS 时理想 `dt` 约多少？**答**：约 `1/60` 秒，即 0.0167 秒；实际帧时可变化。
3. 拓展：把 `dt` 上限临时改小，拖动窗口后比较效果；说明模拟时间被截断而非补算。
