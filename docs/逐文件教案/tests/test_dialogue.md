# tests/test_dialogue.py：隔离网络与文件的单元测试

**建议课时**：40 分钟。**前置**：unittest、函数注入。**目标**：能解释测试夹具、假函数和断言。

## 测试夹具

`DialogueEngineTests(unittest.TestCase)` 的 `setUp` 每个测试前创建角色与 `TemporaryDirectory`；`tearDown` 清理。`_engine(**kwargs)` 将日志和状态路径指向临时目录，再透传测试配置，避免污染真实记录。`assertEqual`、`assertTrue/False`、`assertIn` 和 `assertFalse(path.exists())` 分别检查值、真假、包含关系和文件不存在。

## 用例

- 离线：验证未使用 API、原因正确、台词包含问题，并检查 JSONL 两行及字段集合。
- 冷却：`fake_chat` 记录调用，`clock=lambda: 1000.0` 固定时间，并显式传 `min_interval_seconds=600`；同一角色说两次，只允许一次假调用。
- 失败：`broken_chat` 主动抛错，断言回退及 `api-error` 原因。
- 稳定前缀：两次不同输入的第一条 system 内容相同。
- 默认不冷却：清掉 `DEEPSEEK_MIN_INTERVAL_SECONDS` 后 `DeepSeekConfig.from_env().min_interval_seconds == 0`。
- 玩家发言去重：历史末尾的当前玩家发言不再出现在 system 里，最后一条 `user` 是玩家原话，动态提示含"现实世界"。
- 离线台词：四位角色的 `greeting_line` 不含"情绪是"；80 字输入、三档历史下 `offline_reply` ≤ 100 字且不含"我现在的感觉就是"。
- 招呼：确认非空且不创建日志。

假 key 仅用于测试，不会发网络请求，因为 `chat_fn` 已替换；不要在实验中放真实密钥。

## 实验与检查

运行 `python -m unittest discover -s tests -p test_dialogue.py -v`。问题：为什么固定时钟比等待 600 秒好？**答**：快速、可重复，且能精确控制冷却边界。拓展：增加固定时钟向前推进超过间隔的用例，验证再次调用；保持测试文件路径隔离。
