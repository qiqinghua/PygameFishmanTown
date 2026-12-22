# game/platform_input.py：输入法与跨平台边界

**建议课时**：40 分钟。**前置**：平台判断、模块状态、异常。**目标**：区分游戏按键和文字输入，理解 Windows 特有调用。

## 问题与状态

中文输入法可能拦截字母和方向键。游戏平时不需要文本输入，`prepare_input()` 调用 `disable_ime()`：将模块级 `_text_input_active` 设为假，尝试 `pygame.key.stop_text_input()`，再调用 `detach_ime()`。窗口获得焦点时主循环会再次尝试分离；输入框启用期间不能分离，因此状态变量会阻止操作。玩家在对话框按 `T` / `Enter` 打开自由输入框时，`DialogueBox.open_input()` 会先 `place_ime_window()`、再 `enable_ime()`、再补一次 `place_ime_window()` 定位候选框；发送、取消或关闭对话框时经 `_end_input()` 调用 `disable_ime()`。`main.py` 需在初始化前设置 `SDL_IME_SHOW_UI=1` 才能显示系统候选框。

`enable_ime()` 将状态设真并尝试 `pygame.key.start_text_input()`；Windows 上尝试恢复默认输入法上下文。`disable_ime()` 做相反动作。`place_ime_window(rect)` 将输入候选位置交给 SDL；rect 是输入框位置和尺寸。平台相关操作失败时函数可能返回 `False`；非 Windows 上返回 `False` 不代表 SDL 文本输入一定失败。

## Win32 接口

`_get_hwnd()` 通过 `pygame.display.get_wm_info()` 获取窗口句柄，需先 `display.set_mode`。Windows 才导入 `ctypes`，用 `WinDLL("imm32")` 加载系统库；`argtypes` 和 `restype` 描述 C 参数及返回类型。`ImmAssociateContext(hwnd, None)` 请求解除关联；`ImmAssociateContextEx(hwnd, None, IACE_DEFAULT)` 请求默认关联。当前代码的 True 表示执行了对应调用，并未检查 Win32 返回值证明系统状态一定切换成功。

自由输入框打开时需处理 `TEXTINPUT`（提交文本）和 `TEXTEDITING`（组合中的文本），关闭时再禁用；不要把 `KEYDOWN` 当作完整中文文本。当前实现位于 `DialogueBox.handle_event()`，输入框打开时只把 `Esc` / `Enter` / `Backspace` 当作编辑键，其余 `KEYDOWN` 留给输入法。

## 实验与检查

运行 `python -m unittest discover -s tests -p test_input.py -v`。dummy 驱动不能证明真实 Windows 输入法行为，真实验证需 Windows 桌面及输入法。

问题：焦点恢复时正在输入为什么不能调用分离操作？**答**：会中断输入法组合；模块用 `_text_input_active` 提前返回。
