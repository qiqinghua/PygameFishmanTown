# tests/test_input.py：测试输入法状态切换

**建议课时**：30 分钟。**前置**：unittest、状态机。**目标**：区分状态单测和真实系统集成测试。

## 测试环境

导入 pygame 前设置 `SDL_VIDEODRIVER=dummy`；`setUpClass` 在类测试开始时初始化 pygame 并创建 64×64 显示 Surface。`tearDown` 每次关闭输入状态，避免用例间互相污染。dummy 不是实际 Windows 桌面，不能证明 Win32 输入法真正分离或恢复。

## 用例分析

`test_prepare_input_disables_text_input` 检查启动后内部状态为假；`test_enable_then_disable` 检查开关顺序；`test_focus_event_does_not_detach_while_typing` 模拟输入期间调用分离并断言返回假、状态仍真，`finally` 确保清理；`test_place_ime_window_accepts_rect` 只验证传入 `Rect(10,10,200,30)` 不抛异常。

这些测试访问 `_text_input_active` 私有变量，因此与实现耦合；它们证明的是模块状态及调用不崩溃，不证明真实候选窗口出现。Windows 手工测试应包括打开输入、中文组合、窗口失焦再聚焦及关闭输入。

## 实验与检查

运行 `python -m unittest discover -s tests -p test_input.py -v`。问题：为什么用 `finally`？**答**：即使断言失败也执行恢复，降低对后续用例的影响。
