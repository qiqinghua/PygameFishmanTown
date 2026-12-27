# llm.py：提示词、HTTP 和离线回复

**建议课时**：50 分钟。**前置**：字典、JSON、函数、异常。**目标**：能解释消息构造、网络边界及本地降级；不需要调用付费服务。

## 配置与请求

`DeepSeekConfig` 是 `frozen=True` 的 dataclass：创建后字段不能正常重新赋值。`from_env()` 从环境读取 key、base URL、模型、冷却和超时，并为无效数值提供默认值。默认冷却 `DEFAULT_MIN_INTERVAL_SECONDS = 0`：控制在线时每句话都能真实调用，避免聊到第二句突然退回本地模板；想控制成本才设 `DEEPSEEK_MIN_INTERVAL_SECONDS=600`。`_chat_completions_url` 去除末尾斜杠，避免重复追加端点。

`deepseek_chat(messages, config)` 构造 JSON：`model` 为模型名，`messages` 为角色/内容列表，`temperature` 控制采样，`max_tokens` 限制生成 token 数，`stream=False` 表示等待完整响应。`Request(..., data=字节, headers=..., method="POST")` 发请求；`urlopen(..., timeout=秒)` 等待响应；读取 `choices[0].message.content`。HTTP、网络、格式与空回复分别转换为 `DeepSeekError`。本函数同步阻塞；后台线程由 `World` 创建，并非本文件创建。

密钥来自环境变量，不能提交、截图或记录。真实服务可能收费；配置在线不保证请求成功，也不保证服务端缓存命中。

## 文本和上下文

`clean_text` 将空白压成单行并去外层引号；非字符串变为空串。`clip(text, limit)` 按字符截断并添加省略号。`make_event` 使用注入的时钟创建 UTC 时间，返回 `speaker/text/time` 三字段；`event_to_jsonl` 把一条事件变成单行 JSON。

`compact_context` 保留最近 `limit` 条，更早的交给 `summarize_events` 以说话次数和片段摘要。`build_messages` 第一条 system 是角色稳定卡；如果历史末尾正好是当前玩家刚说的那句（`speaker="你"` 且文本与 `player_text` 相同），会先从历史里去掉，再拼动态状态、近期事件和输出要求，最后把玩家原话作为 `user` 消息，避免同一句话出现两遍。输出要求明确说可以聊现实世界常识、不强行扯回渔夫镇、不逐句汇报心情/经历/怪癖，1～3 句且 100 字以内。稳定前缀有利于服务端可能提供的缓存，但角色经历变化也可能改变卡片。

`offline_reply` 读取 `speech_style.length`、`quirks`、心情、目标、经历、上一位说话人和玩家原话，按角色 id 与历史长度确定三个变体之一；不是模型推理，也不是随机选择。它不再使用 `tone` 的固定开场白，也不写"情绪是……""我现在的感觉就是……"这类播报，最后统一 `clip(..., 100)` 限制在 100 字内。`greeting_line` 只根据 `length` 和当前目标生成快速本地问候，同样不播报心情。

## 实验与检查

不设置 key，运行对话测试并阅读生成的 `messages`。尝试向 `compact_context` 传 3 条事件和 `limit=2`，检查摘要和最近列表。

1. 最近列表包含几条？**答**：2 条；最早一条进入本地摘要。
2. 为什么 JSON 要 `encode("utf-8")`？**答**：HTTP 请求体需要字节；响应读取后再解码成字符串。
