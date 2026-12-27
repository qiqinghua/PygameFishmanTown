# dialogue_engine.py：对话编排、冷却与持久化

**建议课时**：50 分钟。**前置**：异常、文件读写、线程锁。**目标**：画出一次回复的状态流，并区分本地与真实 API。

## 调用顺序

`World` 在后台线程调用 `DialogueEngine.say(character, player_text)`；方法先清理并拒绝空文字，获取锁，记录玩家事件，调用 `_api_allowed`。强制离线、没有 key 或仍在角色冷却期时，直接 `offline_reply`；允许时先保存本次调用时间、组装消息，再调用注入的 `chat_fn`。请求失败或空回复时打印警告并回退模板。最后记录 NPC 事件，返回不可变的 `Reply(text, via_api, reason)`。

`greeting()` 只生成本地招呼，不写日志、不调用 API。`api_enabled` 表示配置允许在线，不代表网络可用；`cooldown_remaining(id)` 返回剩余秒数的整数下限。冷却按角色 id 分别计算；默认 `min_interval_seconds = 0` 不拦截任何请求（时间戳仍记录），显式设成 600 这类正数时，冷却期内的请求走本地模板，失败的真实尝试也计入冷却。

## 参数和持久化

构造函数的 `characters` 是角色序列；`config` 提供 key 等配置；`force_offline=None` 时从环境读取；`log_path` 和 `state_path` 指向文件；`history_limit` 限制 prompt 最近记录数；`min_interval_seconds` 覆盖配置中的间隔。`chat_fn` 和 `clock` 可注入假函数，便于离线确定性测试。`*` 之后的参数必须按名称传入。

`_append_event` 将事件加入内存并追加一行 JSONL，内存最多保留 200 条；启动时 `_load_events` 从文件内容的最后 60 行筛选合法事件。冷却字典写入 JSON，重启可恢复。注意：代码对日志写失败打印警告，部分读取及状态保存失败则静默降级；持久化失败时不能假设重启后冷却一定保留。

`threading.Lock` 包围整轮问答，防止同一引擎并发交错；锁不使网络变快。该方法本身同步，调用者应避免在 pygame 主循环阻塞等待。

## 实验与检查

阅读 `tests/test_dialogue.py` 的固定时钟、显式 `min_interval_seconds=600` 和 `fake_chat`，运行单测，确认连续两次只有一次假调用；再对照 `test_from_env_defaults_to_no_cooldown` 理解默认不冷却。不要为了实验配置真实 key。

1. 玩家关闭对话框后，后台线程会取消吗？**答**：不会；完成后世界层可能丢弃不再匹配的 UI 结果。
2. API 返回失败后是否立刻允许重试？**答**：默认间隔为 0 时下一句会再次尝试；显式设置了冷却间隔时不会，因为时间在发请求前已记录。
