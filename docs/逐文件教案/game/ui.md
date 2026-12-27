# game/ui.py：手写界面与对话状态机

**建议课时**：55 分钟。**前置**：Pygame Surface、条件分支。**目标**：实现文字换行的思路，描述对话框的状态转换。

## 基础绘制

`DIALOGUE_OPTIONS` 保存显示用按键与文本，需与 `world.PLAYER_LINES` 的前三项保持一致。`wrap_text(font,text,max_width)` 先按换行切段，逐字符测量 `font.size(candidate)[0]` 的像素宽度；超过时换行。单个字符超宽仍会保留，不保证所有行都不超过极小的宽度。`limit_text_lines(font,text,max_width,max_lines)` 在换行后限制行数：超出时只留前 `max_lines` 行，并把最后一行逐字删到补上 `…` 也不超宽；对话框回声最多 2 行，正文按选项区上方剩余高度算行数。

`load_portrait(character_id)` 从 `PORTRAIT_DIR / f"{character_id}.png"` 懒加载透明 PNG：`convert_alpha()`（无显示模式时吞掉异常用原图）、按 `PORTRAIT_HEIGHTS`（默认 310，`su_yao` 为 350）等比 `smoothscale()`，结果存入 `_PORTRAIT_CACHE`；缺图/坏图返回 `None` 并同样缓存。

`draw_panel(target,rect,*,color,alpha,border,radius)` 在 `SRCALPHA` 临时画布画填充和 `width=2` 边框，再贴到目标。`draw_keycap` 画键帽并用 `Font.render(label, True, color)` 产生文字 Surface，`True` 表示抗锯齿；`get_rect(center=...)` 方便居中。

## 状态机

`DialogueState` 保存 NPC、文本、玩家回显、是否 pending、原因、是否 API、已过时间和可见字符数，以及自由输入状态 `input_active` / `input_text` / `composition`；`typing` 比较可见长度与文本长度。`DialogueBox.open` 立即显示完整招呼；`set_pending` 清空文本并等待；`set_reply` 设置回复并从零开始打字；`update(dt)` 以 40 字符/秒推进。`handle_event(event)` 把事件翻成动作：`handle_key(key)` 在普通模式返回 `("choice", 零基索引)`、`("close",0)` 或 `None`，输入模式提交时返回 `("say", 非空文本)`：等待时 Esc 可退出；打字中按数字先显示全文；完成后 1～3 选择、4/Esc 关闭。按 `T` / `Enter` 调用 `open_input()` 打开输入框（`enable_ime`），`TEXTINPUT` 追加文字、`TEXTEDITING` 记录拼写提示，`Enter` 发送返回 `("say", text)`，`Esc` 先取消拼写再退出输入框，并调用 `disable_ime()`。输入最多 `MAX_INPUT_CHARS=80` 字。

`draw` 优先画大立绘：左缘 `panel.x + 14`、底边 `option_top - 6`，顶部自然探出面板，文字区左边界 `content_left = portrait_rect.right + 24`；缺图时退回 86×86 像素头像（`subsurface((0,0,32,40))` + `transform.scale` 到 64×80，`content_left = panel.x + 120`）。名字、住处、来源徽章、玩家回声、正文和底部区域都跟着 `content_left` 排；正文底边限制在 `option_top - 6`，用 `limit_text_lines()` 截断；原因文案按 `panel.right - 宽度 - 22` 动态右对齐。选项第三行是 `T` 自由输入入口。输入框激活时改画 `_draw_input_box`：已上屏文字用正文色、输入法拼接中的拼音用强调色、末尾闪烁光标，并显示 `Enter 发送 · Esc 取消 · Backspace 删除 · 字数/80`。`HUD.draw` 展示地点、后端和操作提示；`HistoryOverlay` 用 offset 和 `PAGE_SIZE=5` 从事件末尾切片，显示最近记录。`_format_time` 把 ISO 字符串格式化成时分，`_reason_label` 转换状态码。

## 实验与检查

离线对话时观察招呼、等待、逐字、完整四阶段，试着在打字途中按数字。问题：第一次数字键为何不提交新问题？**答**：先补全当前回复；需要再次按键选择。若 40 字符/秒、经过 0.5 秒，理论可显示多少字符？**答**：最多 20，且不超过文本总长度。
