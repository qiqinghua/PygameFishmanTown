# tests/test_input.py：测试输入法开关与对话框自由输入

**建议课时**：35 分钟。**前置**：unittest、状态机、`DialogueBox`。**目标**：区分状态单测和真实系统集成测试，能解释自由输入框的事件接线。

## 测试环境

导入 pygame 前设置 `SDL_VIDEODRIVER=dummy`。`InputSwitchTests.setUpClass` 初始化 pygame 并创建 64×64 显示 Surface，`DialogueInputTests.setUpClass` 在还没有显示 Surface 时补建一个（`DialogueBox` 构造时加载字体/`convert_alpha` 需要它）；两组的 `tearDown` 都关闭输入状态，后一组还会关闭对话框。dummy 不是实际 Windows 桌面，不能证明 Win32 输入法真正分离或恢复。

## 用例分析

`test_prepare_input_disables_text_input` 检查启动后内部状态为假；`test_enable_then_disable` 检查开关顺序；`test_focus_event_does_not_detach_while_typing` 模拟输入期间调用分离并断言返回假、状态仍真，`finally` 确保清理；`test_place_ime_window_accepts_rect` 只验证传入 `Rect(10,10,200,30)` 不抛异常。

`DialogueInputTests`（10 个用例）用 dummy 驱动下的 `DialogueBox` 和真实 `World` 测自由输入与立绘/截断：按 `T`/`Enter` 打开输入框并调用 `enable_ime()`；`TEXTINPUT` 累积草稿、`Enter` 返回 `("say", text)` 并调用 `disable_ime()`；`TEXTEDITING` 拼写期间 `Backspace`/`Enter` 不误删不发送，`Esc` 先清拼写再退出输入框；过滤换行并限制 `MAX_INPUT_CHARS=80`；打字机未完成时按 `T` 先补全；长文本加拼写提示的 `draw()` 冒烟；遍历四位居民验证 `assets/portraits/{id}.png` 能经 `load_portrait()` 加载并 `draw()`、缺失 id 返回 `None`（触发像素头像回退）；`limit_text_lines(80 字, 460px, 2 行)` 返回 2 行且末行以 `…` 结尾；`World.handle_event` 把 `KEYDOWN` 与 `TEXTINPUT` 路由到 `_start_reply()`。

这些测试访问 `_text_input_active` 私有变量，因此与实现耦合；它们证明的是模块状态、输入框事件状态机和 `World` 接线，不证明真实候选窗口出现或真实输入法事件顺序。Windows 手工测试应包括打开输入、中文组合、窗口失焦再聚焦、发送/取消及关闭输入后 WASD 恢复移动。

## 实验与检查

运行 `python -m unittest discover -s tests -p test_input.py -v`。问题：为什么用 `finally`？**答**：即使断言失败也执行恢复，降低对后续用例的影响。再问：为什么拼写中按 `Enter` 不发送？**答**：`composition` 非空说明输入法还在选词，`Enter` 可能只是上屏，必须等 `TEXTINPUT` 到达后再由玩家按 Enter 提交。
