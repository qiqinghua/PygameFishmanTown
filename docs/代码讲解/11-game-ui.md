# `game/ui.py`：没有控件库，就自己画 HUD、对话框和历史记录

> 文件位置：`game/ui.py` · 1025 行 · 难度：★★★☆☆
>
> 前置阅读：[`02-settings.md`](02-settings.md)（颜色、字体、`load_font`）、[`10-game-sprites.md`](10-game-sprites.md)（`npc.frames` 从哪来）、[`13-game-platform_input.md`](13-game-platform_input.md)（输入法开关）。
>
> 读完后你应该能回答：
> - 中文没有空格，`wrap_text` 凭什么知道该在哪换行？
> - 为什么半透明面板不能直接 `pygame.draw.rect(screen, (r,g,b,180))`？
> - 对话框有 4 个固定选项，为什么对话引擎只收到 3 句玩家台词？第 4 个去哪了？
> - 自由输入框（`T` / `Enter`）怎么打开、收字、处理拼音和 80 字上限？为什么它不会让平时操作被输入法吃掉？
> - 四张透明 PNG 立绘怎么加载、缩放、缓存？缺图时为什么会退回旧的像素小头像？文字区又怎么跟着立绘右移？
> - 玩家回声和 NPC 回复都很长时，`limit_text_lines()` 怎么保证不压住下面的选项？
> - 打字机为什么按时间推进而不是每帧加一个字？历史记录的 `offset` 到底从哪头数？

---

## 0. 一句话定位

**`ui.py` 用最原始的 `font.render` + `blit` + `draw.rect` 手写三块界面：常驻 HUD、底部对话框（含大立绘/回退头像、打字机、固定选项和自由输入框）、按 H 打开的对话记录。**

pygame 没有按钮、文本框、布局系统。这个文件就是“没有控件库时，一个界面要怎么写”的完整样本。它不产生对话内容，也不决定玩家选了哪句之后发生什么——那些在 `world.py` 和 `dialogue_engine.py`。

删掉它会怎样？游戏还能跑，但屏幕上没有任何文字和面板；`world.py` 的 `HUD()`、`DialogueBox()`、`HistoryOverlay()` 三行直接报 `ImportError`。

---

## 1. 它在整个游戏里的位置

```
                         dialogue_engine.py
                    greeting() / say() / recent(40)
                    status_text / api_enabled / last_reason
                              │
World.handle_event           │              World.draw
  world.py:97                │                world.py:253
  ├─ history.handle_key ─────┼──► HistoryOverlay.draw(screen, events)
  └─ dialogue_box.handle_event (所有事件) ─┼──► DialogueBox.draw(screen)
       │                      │         └─ state.npc.frames["down"][0]
       │                      │
       ├─ ("choice", i) ──────┼──► _start_reply(PLAYER_LINES[i])
       ├─ ("say", text) ──────┼──► _start_reply(text)   ← 自由输入
       └─ ("close", 0) ───────┴──► dialogue_box.close()
                              │
                              └──► HUD.draw(screen, engine=..., ...)
```

三条调用链要分开记：

1. **事件**：`World.handle_event` 在对话框打开时把**所有事件**交给 `DialogueBox.handle_event`，拿回一个元组，再由 `World` 决定关框还是发请求。普通游玩和历史记录打开时只处理 `KEYDOWN`；自由输入模式下 `DialogueBox` 还会消费 `TEXTINPUT` / `TEXTEDITING`。
2. **每帧更新**：只有 `DialogueBox.update(dt)`，负责打字机计时。
3. **绘制**：`HUD → DialogueBox → HistoryOverlay`，后画的盖住先画的。历史记录最上层，所以它能压暗整个屏幕。

UI 不直接调用对话引擎，只通过 `World` 传进来的 `engine` 读三个属性，通过 `state` 拿 NPC。这条边界让 UI 可以在没有网络、没有引擎的情况下单独构造测试——`tests/test_input.py` 的 `DialogueInputTests` 就是这样在 dummy 驱动下测输入框的。

---

## 2. 读之前必须懂的 9 个概念

### 2.1 Surface 与 blit

`font.render(text, True, color)` 返回一张刚好包住文字的 Surface；`target.blit(surface, (x, y))` 把它贴到目标画布上。UI 的每一个字、每一块面板，最终都是这样贴上去的。

### 2.2 为什么文字不能直接 `print`

`print` 去控制台，`blit` 去窗口。游戏里所有可见文字都必须先变成 Surface，再贴到 `screen`。字号、颜色、粗体在 `render` 时就固定了。

### 2.3 中文字体与缓存

pygame 默认字体不含中文。`settings.load_font(size, bold)` 会按候选路径找微软雅黑/黑体等（`settings.py:99-109`），并用 `_FONT_CACHE` 按 `(size, bold)` 缓存（`settings.py:112-142`）。

字体文件解析很贵（毫秒级）。**缓存后，每帧调用 `load_font(18)` 只是一次字典查找；没有缓存，60 FPS 下会明显掉帧。**

### 2.4 SRCALPHA 与半透明

普通 Surface 只有 RGB。带 `pygame.SRCALPHA` 的 Surface 每个像素多一个 alpha 通道，`blit` 时才会和底下的内容混合。

直接往主屏幕画一个带 alpha 的颜色，alpha 通常会被忽略（主屏幕不是 per-pixel alpha Surface），结果是一块不透明的色块。正确做法：先在离屏 `SRCALPHA` Surface 上画，再整体 `blit`。

### 2.5 打字机（typewriter）

不是“每帧加一个字”，而是记录“已经显示了多少字”：`visible_chars = int(elapsed * 每秒字数)`。这样 30 FPS 和 144 FPS 的阅读速度一致。

### 2.6 元组协议

`DialogueBox.handle_event` / `DialogueBox.handle_key` 不直接关窗口、不发请求，只返回：

- `("choice", 0..2)`：玩家选了第 1/2/3 个话题；
- `("say", "玩家输入的句子")`：玩家在自由输入框里按 Enter 提交了文字；
- `("close", 0)`：玩家要走（按 4、Esc 或输入模式下 Esc 退出输入框后的下一次 Esc）；
- `None`：这次事件/按键没有产生动作（包括：打开/关闭输入框、收字、删字、跳过打字机）。

**UI 只表达意图，`World` 执行副作用。** 这是这个文件最好的一处设计。

### 2.7 文字输入事件与输入法（IME）

打开输入框后，输入法不是“自动就有”的：需要 `platform_input.enable_ime()` 把输入法挂回窗口，并用 `place_ime_window()` 告诉系统候选框该出现在哪。此时 pygame 会多发两类事件：

| pygame 事件 | 字段 | 含义 | 游戏怎么处理 |
| --- | --- | --- | --- |
| `pygame.TEXTINPUT` | `event.text` | 已经上屏的文字（通常是一个或多个汉字/字母） | `_append_text()` 追加到 `input_text`、清空 `composition` |
| `pygame.TEXTEDITING` | `event.text`、`start`、`length` | 输入法正在拼写的预览（如 `"ni"`），还没上屏 | `_set_composition()` 只存到 `composition`，绘制时用强调色显示 |
| `pygame.KEYDOWN` | `event.key` | 普通按键；输入模式下还可能是 Esc/Enter/Backspace | `handle_key()` 分流到 `_handle_input_key()` |

关键点：**`composition` 永远不进入最终发送的 `input_text`**；`TEXTINPUT` 到达说明这轮拼写结束，才清掉 `composition`。输入法开关本身在 `game/platform_input.py`，这里只负责在 `open_input()` / `_end_input()` 调用它。

### 2.8 透明 PNG、`convert_alpha()` 与缓存

立绘是带 alpha 通道的透明 PNG（`assets/portraits/{character_id}.png`）。`pygame.image.load()` 读进来后：

- 调用 `convert_alpha()` 把像素格式转成和显示 Surface 匹配的带 alpha 格式，之后每帧 `blit` 更快；测试里用普通 `Surface`、没有显示模式时会抛 `pygame.error`，所以这里吞掉异常继续用原图。
- 用 `pygame.transform.smoothscale()` 等比缩到目标高度（默认 310px，苏遥 350px），宽度按原图比例算，不拉伸。
- 缩放很贵，所以结果缓存在 `_PORTRAIT_CACHE` 里，键是 `character_id`，值是 Surface 或 `None`。**`None` 也会缓存**：缺图或坏图只需检查一次，之后每帧直接走回退分支，不会反复读磁盘。

### 2.9 自适应文字区与省略号截断

大立绘从面板左下方探出来，横向胸像宽约 380–400px，会把文字区挤到它右侧。`draw()` 里所有文字坐标都用 `content_left`（立绘右缘 + 24px；回退头像时则是 `panel.x + 120`）推导：

- 玩家回声先用 `limit_text_lines(small_font, echo, body_width, 2)` 限制最多 2 行；
- 正文可用的底边是 `option_top - 6`，按 `(body_bottom - body_top) // 23` 算出当前还剩几行，再交给 `limit_text_lines()`；
- `limit_text_lines()` 先调用 `wrap_text()` 换行，如果行数没超就原样返回；超了就只保留前 `max_lines` 行，并不断删掉最后一行的字、补上 `…`，直到加上省略号也不超过 `body_width`。

这样无论立绘多宽、回复多长、玩家自由输入多少字，文字都不会压到下面的选项或立绘上。

---

## 3. 代码地图

| 行号 | 内容 | 一句话 |
| --- | --- | --- |
| 1–37 | 模块 docstring | 三块 UI + 学习提示（含输入法按需开关、大立绘与回退） |
| 39–60 | import | dataclass、datetime、pygame、`platform_input`、`NPC`、颜色/尺寸/字体/`PORTRAIT_DIR` |
| 62–69 | `DIALOGUE_OPTIONS` | 4 个固定选项，第 4 个是“离开” |
| 71–74 | `MAX_INPUT_CHARS` | 自由输入草稿上限 80 字 |
| 79–92 | 立绘常量与缓存 | 默认高 310、苏遥 350、`_PORTRAIT_CACHE` |
| 95–155 | `load_portrait()` | 从 `assets/portraits/{id}.png` 加载、等比缩放、缓存 |
| 158–189 | `wrap_text()` | 按像素宽度逐字换行 |
| 192–245 | `limit_text_lines()` | 换行后限制行数，超出用省略号收尾 |
| 248–263 | `draw_panel` | 半透明圆角面板 |
| 266–286 | `draw_keycap` | 键帽 `[E]` / `[1]` / `[T]` |
| 289–309 | `DialogueState` | 展示内容 + 计时 + 3 个自由输入字段 |
| 312–828 | `DialogueBox` | 打开/关闭/等待/回复/输入/事件/按键/绘制 |
| 322 | `CHARS_PER_SECOND` | 打字机速度 40 字/秒 |
| 324–326 | `__init__` | 两个字段：`visible`、`state` |
| 332–345 | `panel_rect` | 对话框矩形：`Rect(30, H-360, W-60, 334)` |
| 347–351 | `input_rect` | 输入文字区域，同时定位候选框 |
| 353–363 | `open` | 先 `_end_input()`，招呼语直接显示完 |
| 365–368 | `close` | 先 `_end_input()`，清空状态 |
| 370–381 | `open_input` | 进入自由输入：放回输入法、定位候选框 |
| 383–391 | `_end_input` | 退出自由输入：关输入法、清草稿/拼写 |
| 393–401 | `set_pending` | 先 `_end_input()`，清正文、记回声、进入等待 |
| 403–411 | `set_reply` | 写入回复、重置打字计时 |
| 417–426 | `update` | 按时间推进 `visible_chars` |
| 428–447 | `handle_event` | 按键走 `handle_key`；输入模式下处理 `TEXTINPUT`/`TEXTEDITING` |
| 449–491 | `handle_key` | 打字机补全 / 输入模式 / T·Enter 打开 / 选项 / Esc |
| 493–504 | `_append_text` | 把已上屏文字过滤后追加，最多 80 字 |
| 506–514 | `_set_composition` | 记录拼写预览（过滤控制字符） |
| 516–545 | `_handle_input_key` | 输入模式下的 Esc / Enter / Backspace |
| 551–742 | `draw` | 大立绘/回退头像、动态文字区、回声与正文截断、提示/输入框/选项、原因 |
| 744–828 | `_draw_input_box` | 输入框：已上屏文字、拼写强调色、闪烁光标、计数提示 |
| 831–910 | `HUD` | 左上镇名、右上后端状态、底部提示、靠近 NPC 提示 |
| 913–1003 | `HistoryOverlay` | 遮罩 + 分页浏览 |
| 1006–1012 | `_format_time` | ISO 时间 → `HH:MM` |
| 1015–1025 | `_reason_label` | 原因代码 → 中文 |

---

## 4. 逐段讲解

### 4.1 第 62–74 行：4 个固定选项 + 自由输入上限

```python
# 对话选项。key 是玩家按的数字，text 会作为“玩家说的话”送进对话引擎。
# 前三项对应 game/world.py 里的 PLAYER_LINES 固定话题，第四项是“离开”。
DIALOGUE_OPTIONS = (
    ("1", "今天过得怎么样？"),
    ("2", "你最近在忙什么？"),
    ("3", "这小镇有什么新鲜事吗？"),
    ("4", "我先走了，回见。"),
)

# 自由输入框最多容纳的字符数。限制长度既方便排版，也避免一次提交过多 token。
# 80 是体验和成本的折中：中文 80 字在 18px 字体、窄文字区里约 4 行，
# 刚好能被对话框正文区的省略号截断兜住。
MAX_INPUT_CHARS = 80
```

源码在教学注解里补了两条来由：`DIALOGUE_OPTIONS` 前三项对应 `world.PLAYER_LINES` 的固定话题，第 4 项是“离开”；`MAX_INPUT_CHARS = 80` 是“排版 + token 成本”的折中，且 80 字在窄文字区里大约 4 行，正好由正文区的省略号截断兜底。

`world.py` 里另有一份固定台词的纯文本：

```python
# 固定选项对应的玩家台词。索引和 ui.DIALOGUE_OPTIONS 的前三项一一对应；
# 自由输入框提交的文字会绕过这张表，直接作为 player_text 传进 _start_reply()。
PLAYER_LINES = (
    "今天过得怎么样？",
    "你最近在忙什么？",
    "这小镇有什么新鲜事吗？",
)
```

两份固定数据的长度故意不同，索引关系是：

| 按键 | `index = key - K_1` | UI 显示 | `handle_key` 返回 | `World` 做什么 |
| --- | --- | --- | --- | --- |
| `1` | 0 | 今天过得怎么样？ | `("choice", 0)` | `_start_reply(PLAYER_LINES[0])` 送引擎 |
| `2` | 1 | 你最近在忙什么？ | `("choice", 1)` | `_start_reply(PLAYER_LINES[1])` 送引擎 |
| `3` | 2 | 这小镇有什么新鲜事吗？ | `("choice", 2)` | `_start_reply(PLAYER_LINES[2])` 送引擎 |
| `4` | 3 | 我先走了，回见。 | `("close", 0)` | 只 `dialogue_box.close()`，**不送引擎** |
| `T` / `Enter` / 小键盘 Enter | — | 第三行“自由输入文字…” | `open_input()` → 输入后 `("say", text)` | `_start_reply(text)` 送引擎 |

第 4 项不是一个“问题”，而是一个伪装成选项的“离开”按钮。它只关闭对话框，不产生网络请求、不写对话日志、不花 token。

`draw` 里还有个视觉提示：`draw_keycap(..., active=index < 3)`（第 706 行）。前三个键帽高亮，第 4 个不高亮；第三行的 `T` 键帽是 `active=True`。

自由输入不是第 5 个固定选项：玩家打开输入框、打到一半取消，不会写日志、不花 token；只有按 Enter 提交了非空文字，才会返回 `("say", text)`。

**为什么不在 UI 里直接处理第 4 项？** 因为关闭对话框是“世界状态”的变化，应该由 `World` 执行。UI 只返回 `("close", 0)`，这样以后加“关闭时保存进度”“关闭时播放音效”都只需要改 `World`。

`World` 还有一层保险（`world.py:117-122`）：

```python
elif (
    kind == "choice"
    and isinstance(payload, int)
    and 0 <= payload < len(PLAYER_LINES)
):
    self._start_reply(PLAYER_LINES[payload])
```

即使 UI 错误地对第 4 项返回了 `choice 3`，`3 < 3` 为假，也不会越界。两层检查都在，说明作者知道这个映射很脆弱——这正是下面“重构思考”要处理的问题。

> **重构思考**：固定选项的文案和玩家台词是同一个东西，却存在两个文件里，靠“前 3 个索引对齐”这种隐式约定维持。加第 4 个问题时，你必须同时改 `ui.DIALOGUE_OPTIONS`、`world.PLAYER_LINES`、`handle_key` 里的 `K_1..K_4` 范围，漏一个就出错。更稳的做法是只保留一份数据，用一个字段区分“提问”和“离开”。自由输入用 `("say", text)` 已经绕开了这份固定映射。

### 4.2 第 158–189 行：中文换行只能逐字量

```python
def wrap_text(font: pygame.font.Font, text: str, max_width: int) -> list[str]:
    """按像素宽度给中文换行。"""
    lines: list[str] = []
    for paragraph in text.split("\n"):
        current = ""
        for char in paragraph:
            candidate = current + char
            if current and font.size(candidate)[0] > max_width:
                lines.append(current)
                current = char
            else:
                current = candidate
        lines.append(current)
    return lines
```

逐行走一遍：

1. 先按硬换行 `\n` 切段，每段独立排。
2. 对每个字，把它接到当前行末尾，问字体：“这一整行有多宽？”
3. 如果**当前行非空**且超宽，就把当前行收起来，这个字另起一行。
4. 否则接受这个字。
5. 每段结束把最后一行也收起来（空段会产生一个空字符串，正好当空行）。

`font.size(text)` 只测量、不渲染，比 `render` 便宜。它返回 `(宽, 高)`，这里只取宽度。

**为什么不能用 `textwrap`？**

| `textwrap` | `wrap_text` |
| --- | --- |
| 按字符数/空格断行 | 按真实像素宽度断行 |
| 中文整句没有空格，会被当成一个“长单词” | 每个汉字都可以是断点 |
| 不知道字体、字号 | 用 `font.size` 精确测量 |
| 全角/半角混排会算错 | 宽字符自然占更宽 |

英文里 `i` 和 `W` 宽度差很多，中文里“一”和“国”也不一样。按字符数切，短行会浪费空间，长行会溢出面板。自由输入框里的 80 个汉字也不能直接画成一行，所以 `_draw_input_box` 同样用 `wrap_text`。

边界情况：

- 单个字本身就比 `max_width` 宽：`current` 是空的，条件 `current and ...` 为假，这个字仍然会被放进一行，结果略超宽。正常字号下不会发生。
- `text` 以 `\n` 结尾：`split` 会产生最后一个空串，于是多一个空行。本作的文本没有这种结尾（自由输入还会主动过滤换行）。
- 复杂度是 O(行长²)（每次 `font.size` 都重新量整行）。对话正文每行几十字，可以接受；不要拿它去排几千字的长文。

### 4.3 第 248–263 行：半透明面板的正确画法

```python
def draw_panel(target, rect, *, color=COLOR_UI_PANEL, alpha=236,
               border=COLOR_UI_BORDER, radius=8) -> None:
    """画一个半透明圆角面板。"""
    panel = pygame.Surface(rect.size, pygame.SRCALPHA)
    pygame.draw.rect(panel, (*color, alpha), panel.get_rect(), border_radius=radius)
    pygame.draw.rect(panel, (*border, 255), panel.get_rect(), width=2, border_radius=radius)
    target.blit(panel, rect.topleft)
```

三步：

1. 建一张和面板一样大的 `SRCALPHA` 离屏 Surface。初始全透明。
2. 在**它自己**的坐标系里画：填充色带 `alpha`，边框不透明（255）。圆角之外的像素保持透明。
3. 把整张图贴到 `target` 的 `rect.topleft`。

为什么不直接：

```python
pygame.draw.rect(target, (*COLOR_UI_PANEL, 236), rect)   # 错
```

因为 `target`（屏幕）通常没有 per-pixel alpha。`pygame.draw` 遇到 alpha 分量时，要么忽略它画成不透明，要么写入一个不会被混合的 alpha 值。你不会得到“透出背后地图”的效果。

**关键点**：透明度是在“离屏 Surface 的像素”上，混合发生在最后 `blit` 的那一刻。面板内部的立绘和文字是在面板画完之后、直接画到 `target` 上的（`draw` 里第 580 行起画立绘，第 613 行起画名字/住处/徽章/正文），所以文字不透明、清晰，立绘也只在自己的透明像素处露出下面的面板。

`alpha` 的使用值：对话框 236（默认）、HUD 214、底部操作提示 190、靠近 NPC 提示 226、历史面板 246、自由输入框 252。越大越不透明。

### 4.4 第 266–286 行：键帽

```python
def draw_keycap(target, x, y, label, *, size=24, active=False) -> None:
    rect = pygame.Rect(x, y, size, size)
    pygame.draw.rect(target, COLOR_UI_ACCENT if active else COLOR_UI_PANEL_LIGHT,
                     rect, border_radius=4)
    pygame.draw.rect(target, COLOR_UI_BORDER, rect, width=1, border_radius=4)
    font = load_font(14, bold=True)
    text = font.render(label, True, (30, 26, 20) if active else COLOR_UI_TEXT)
    target.blit(text, text.get_rect(center=rect.center))
```

- `active=True`：金色底 + 深色字，用于“按 E 交谈”、选项 1/2/3 和第三行的 `T`。
- `active=False`：深色底 + 浅色字，用于第 4 项“离开”。
- 文字用 `get_rect(center=rect.center)` 居中，不用手算偏移。
- 每调用一次都会 `load_font(14, True)`，但因为有缓存，实际上只是一次字典查找。

这个函数很小，却是“UI 一致性”的关键：所有按键提示长得一样，玩家不用重新学习。

### 4.5 第 289–309 行：`DialogueState` 的 11 个字段

```python
@dataclass
class DialogueState:
    npc: NPC
    text: str = ""
    player_echo: str = ""
    pending: bool = False
    reason: str = ""
    via_api: bool = False
    elapsed: float = 0.0
    visible_chars: int = 0
    # 自由输入状态：input_active 为 True 时，TEXTINPUT/TEXTEDITING 事件会写进这里。
    input_active: bool = False
    input_text: str = ""
    # 输入法还没上屏的拼音（TEXTEDITING），只用于显示，不会发送。
    composition: str = ""

    @property
    def typing(self) -> bool:
        return self.visible_chars < len(self.text)
```

| 字段 | 含义 | 谁改 |
| --- | --- | --- |
| `npc` | 正在对话的 NPC | `open` |
| `text` | NPC 当前这句话 | `open` / `set_pending` / `set_reply` |
| `player_echo` | 玩家上一句，显示在正文上方 | `set_pending` |
| `pending` | 是否在等后台线程 | `set_pending` / `set_reply` |
| `reason` | 本次回复的来源/降级原因 | `set_reply` |
| `via_api` | 是否真的调用了 DeepSeek | `set_reply` |
| `elapsed` | 这句已经展示了多少秒 | `update` / 重置 |
| `visible_chars` | 已经显示到第几个字 | `update` / `open` / 按键跳过 |
| `input_active` | 自由输入框是否打开 | `open_input` / `_end_input` |
| `input_text` | 已上屏的草稿文字（≤ 80 字） | `_append_text` / `_handle_input_key` / 清空 |
| `composition` | 输入法正在拼写的拼音，只显示不发送 | `_set_composition` / `handle_event` / 清空 |

`typing` 是一个派生属性，不存状态：`visible_chars < len(text)` 就说明还没打完。

边界：

- `text == ""` 时 `0 < 0` 为假，`typing` 是 `False`。但此时通常 `pending=True`，调用方会先判断 `pending`。
- `open` 直接把 `visible_chars` 设成 `len(greeting)`，所以招呼语永远不是“打字中”。
- 输入框打开时 `pending` 必为 `False` 且 `typing` 必为 `False`（`open_input` 第 372 行会检查），`update` 仍会跑，但 `visible_chars` 已经是 `len(text)`，不会变化。
- `DialogueState` 是可变 dataclass，`==` 会比较全部 11 个字段；本作没有拿它做相等判断。

### 4.6 第 353–411 行：六个状态切换

#### `open`（353–363 行）

```python
def open(self, npc: NPC, greeting: str) -> None:
    # 万一上一个对话框还停在输入状态，先确保输入法被关掉。
    self._end_input()
    self.visible = True
    # 招呼语直接显示完，不搞打字机：玩家刚走过来，应该马上能选话题。
    self.state = DialogueState(
        npc=npc,
        text=greeting,
        elapsed=0.0,
        visible_chars=len(greeting),
    )
```

**招呼语不打字。** 玩家按 E 的目的是“我要说话”，如果还要等 1 秒看 NPC 慢慢说完“你来啦”，会很烦。直接把 `visible_chars` 拉满，选项立刻可用。先调 `_end_input()` 是防御：正常流程上一个对话关闭时已经关过输入法，但如果以后有人绕过 `close()` 直接重新 `open()`，也不会把输入法留在开着状态（此时 `self.state` 还是旧的，`_end_input()` 能正确调用 `disable_ime()`）。

#### `close`（365–368 行）

```python
def close(self) -> None:
    self._end_input()
    self.visible = False
    self.state = None
```

`_end_input()` 在 `state = None` 之前调用，保证先 `disable_ime()`，再把 `input_active` 等清空。`state` 置 `None` 很重要：后台线程可能还在跑，等它回来时 `World._drain_replies` 会看到 `state is None` 并丢弃结果（`world.py:221-224`），不会把回复贴到一个已经关掉的框上。

#### `open_input`（370–381 行）

```python
def open_input(self) -> None:
    """进入自由输入模式：放回输入法，并把候选框定位到输入框附近。"""
    if self.state is None or self.state.pending or self.state.typing:
        return
    self.state.input_active = True
    self.state.input_text = ""
    self.state.composition = ""
    # SDL 文档建议先设置文本输入矩形，再开始文本输入；之后再补一次，
    # 兼容“开始输入后才接受位置”的平台。
    platform_input.place_ime_window(self.input_rect())
    platform_input.enable_ime()
    platform_input.place_ime_window(self.input_rect())
```

进入输入模式时把 `input_active` 设为 `True`，清空上一轮草稿和拼写。三道守卫（`state is None` / `pending` / `typing`）让你即使绕过 `handle_key` 直接调用它，也不会在等待或打字机播放中强行开输入框。`place → enable → place` 的顺序在前一篇详细讲过：先告诉 SDL 位置、再允许文本输入、再补一次位置。

#### `_end_input`（383–391 行）

```python
def _end_input(self) -> None:
    """退出自由输入模式，清空草稿，并把输入法从窗口上摘掉。"""
    if self.state is None:
        return
    if self.state.input_active:
        platform_input.disable_ime()
    self.state.input_active = False
    self.state.input_text = ""
    self.state.composition = ""
```

只有 `input_active` 为真时才调用 `disable_ime()`，所以重复调用安全，不会在普通模式下误关别的东西。`open` / `close` / `set_pending` 都调用它，于是“离开输入状态”只有这一个出口。

#### `set_pending`（393–401 行）

```python
def set_pending(self, player_text: str) -> None:
    if self.state is None:
        return
    self._end_input()
    self.state.player_echo = player_text
    self.state.text = ""
    self.state.pending = True
    self.state.elapsed = 0.0
    self.state.visible_chars = 0
```

进入等待：先确保输入框/输入法关闭（自由输入提交时 `_handle_input_key` 已经调过 `_end_input()`，这里是第二道保险），再记住玩家说了什么（回声）、清空 NPC 正文、`pending=True`。此时 `draw` 会画“正在想…”，`handle_key` 只允许 Esc。

注意它**没有清 `via_api/reason`**。上一轮的“DeepSeek/本地模板”徽章会短暂保留，但 `pending` 分支会覆盖徽章文字为“思考中…”，所以看不出来。等 `set_reply` 写入新值就彻底更新了。

#### `set_reply`（403–411 行）

```python
def set_reply(self, text: str, *, via_api: bool, reason: str) -> None:
    if self.state is None:
        return
    self.state.text = text
    self.state.pending = False
    self.state.elapsed = 0.0
    self.state.visible_chars = 0
    self.state.via_api = via_api
    self.state.reason = reason
```

收到回复：写入正文，退出等待，**把 `elapsed` 和 `visible_chars` 清零**，于是这句话从头开始打字。如果忘了重置，新回复可能一上来就显示大半句。

### 4.7 第 417–426 行：打字机按时间

```python
def update(self, dt: float) -> None:
    if self.state is None or self.state.pending:
        return
    self.state.elapsed += dt
    self.state.visible_chars = min(
        len(self.state.text),
        int(self.state.elapsed * self.CHARS_PER_SECOND),
    )
```

`CHARS_PER_SECOND = 40`（第 322 行）。一秒 40 字，60 FPS 下每帧约 0.67 个字，所以实际是“每 1~2 帧多显示一个字”。

`min(len(text), ...)` 防止超出；`int(...)` 向下取整，所以 `elapsed=0.01` 时还是 0 个字。

**`pending` 时不推进**：正文是空的，推进也没意义；而且等待时间可能好几秒，不应该算进打字进度。

`draw` 里“思考中”的三个点用的是 `pygame.time.get_ticks()`（第 672 行），不是 `elapsed`。所以即使 `update` 在 pending 时早退，点仍然会动——这是故意的。输入框里闪烁的光标也用的是 `get_ticks()`（第 818 行），不需要 `update` 做额外的事。

### 4.8 第 428–487 行：事件入口与按键协议

#### `handle_event`（428–447 行）

```python
def handle_event(self, event: pygame.event.Event) -> tuple[str, int | str] | None:
    if self.state is None:
        return None
    if event.type == pygame.KEYDOWN:
        return self.handle_key(event.key)
    if not self.state.input_active:
        return None
    if event.type == pygame.TEXTINPUT:
        self._append_text(event.text)
    elif event.type == pygame.TEXTEDITING:
        self._set_composition(event.text)
    return None
```

`World.handle_event` 在对话框可见时把**所有事件**送进来，这里负责筛选：

1. 没有状态（已关闭）→ 忽略；
2. `KEYDOWN` → 一律转给 `handle_key(event.key)`（无论是否在输入模式）；
3. 非 `KEYDOWN` 且不在输入模式 → 忽略（`TEXTINPUT` 不会泄漏到正常游玩）；
4. 输入模式下 `TEXTINPUT` → `_append_text`；`TEXTEDITING` → `_set_composition`；
5. 其他事件（鼠标、窗口焦点等）→ `None`。

为什么保留 `handle_key` 作为独立方法？因为测试和教程里可以直接传 `pygame.K_*` 键值，不需要构造完整事件；`handle_event` 只是把 pygame 事件翻译成按键或文字操作。

#### `handle_key`（449–487 行）

```python
def handle_key(self, key: int) -> tuple[str, int | str] | None:
    if self.state is None:
        return None
    if self.state.input_active:
        return self._handle_input_key(key)

    # 等待网络时不允许选项，但允许 Esc 关闭（线程会在后台结束）。
    if self.state.pending:
        if key == pygame.K_ESCAPE:
            return ("close", 0)
        return None

    # 打字过程中按选项键或输入键：先把整句显示完，避免玩家没看清就操作。
    if self.state.typing and key in (
        pygame.K_1, pygame.K_2, pygame.K_3, pygame.K_4,
        pygame.K_t, pygame.K_RETURN, pygame.K_KP_ENTER,
    ):
        self.state.visible_chars = len(self.state.text)
        return None

    if key == pygame.K_ESCAPE:
        return ("close", 0)

    if key in (pygame.K_t, pygame.K_RETURN, pygame.K_KP_ENTER):
        self.open_input()
        return None

    if key in (pygame.K_1, pygame.K_2, pygame.K_3, pygame.K_4):
        index = key - pygame.K_1
        if index == 3:
            return ("close", 0)
        return ("choice", index)
    return None
```

优先级从高到低：

1. **没打开** → 不管。
2. **输入模式** → 全部交给 `_handle_input_key`（见 4.9），这里不会处理选项/打开输入框。
3. **等待中** → 只认 Esc 返回 `("close", 0)`；数字键、T、Enter 都被吞掉，防止连点发多个请求或打开输入框。
4. **打字中 + 选项/输入键** → 把整句显示完，返回 `None`。**第一次按只是“跳过动画”，不会选中也不会打开输入框。** 玩家需要再按一次才生效。这是有意的防误触。
5. **Esc** → 关闭（打字中也能直接关）。
6. **T / Enter / 小键盘 Enter** → `open_input()`，返回 `None`；输入框打开后等待 `TEXTINPUT` 和下一次 Enter。
7. **数字键** → `index = key - pygame.K_1`。`K_1` 的键值是 49，`K_4` 是 52，所以 `index` 是 0..3。`index == 3` → `("close", 0)`；否则 `("choice", index)`。

`pygame.K_1` 是主键盘上排的数字，不是小键盘。小键盘的 `K_KP1` 不在判断里——但小键盘 **Enter**（`K_KP_ENTER`）是支持的（打开输入框和提交都认）。这是本作输入细节的不对称之处，读代码时要注意。

`World.handle_event` 收到元组后（`world.py:110-126`）：

```python
action = self.dialogue_box.handle_event(event)
if action is None:
    return None
kind, payload = action
if kind == "close":
    self.dialogue_box.close()
elif kind == "choice" and isinstance(payload, int) and 0 <= payload < len(PLAYER_LINES):
    self._start_reply(PLAYER_LINES[payload])
elif kind == "say" and isinstance(payload, str):
    self._start_reply(payload)
```

三种动作都由 `World` 执行副作用，UI 仍然只表达意图。

### 4.9 第 493–545 行：输入模式下的编辑与提交

#### `_append_text`（493–504 行）

```python
def _append_text(self, text: str) -> None:
    if self.state is None or not self.state.input_active:
        return
    # 一旦有文字上屏，说明本轮拼音输入结束，清掉拼写提示。
    self.state.composition = ""
    for char in text:
        if not char.isprintable() or char in "\r\n\t":
            continue
        if len(self.state.input_text) >= MAX_INPUT_CHARS:
            break
        self.state.input_text += char
```

- 只在输入模式下生效（`input_active` 为假时直接返回，防御乱序事件）。
- 有文字上屏就清 `composition`：拼音阶段结束，预览不再显示。
- 过滤不可打印字符和 `\r\n\t`：多行粘贴/换行输入不会把输入框撑乱。
- 逐字追加，达到 `MAX_INPUT_CHARS`（80）就 `break`，不会先拼出超长字符串再截断，也不会把超长草稿送给 DeepSeek 浪费 token。
- 注意：`TEXTINPUT` 一次可能带多个字符（例如粘贴或输入法一次上屏一个词组），这里会逐个处理，到 80 个停止。

#### `_set_composition`（506–514 行）

```python
def _set_composition(self, text: str) -> None:
    if self.state is None or not self.state.input_active:
        return
    self.state.composition = "".join(
        char
        for char in text
        if char.isprintable() and char not in "\r\n\t"
    )
```

只保存拼写预览，同样过滤控制字符。它不修改 `input_text`，也不计入 80 字上限；绘制时会以强调色接在已上屏文字后面。

#### `_handle_input_key`（516–545 行）

```python
def _handle_input_key(self, key: int) -> tuple[str, int | str] | None:
    state = self.state
    if state is None:
        return None

    if key == pygame.K_ESCAPE:
        if state.composition:
            state.composition = ""      # 先取消拼音
        else:
            self._end_input()           # 再按一次才退出输入框
        return None

    if key in (pygame.K_RETURN, pygame.K_KP_ENTER):
        if state.composition:
            return None                 # Enter 可能是在选候选词，交给输入法
        text = state.input_text.strip()
        if not text:
            return None                 # 空/纯空白不发送
        self._end_input()
        return ("say", text)

    if key == pygame.K_BACKSPACE:
        if state.composition:
            return None                 # 拼写中 Backspace 归输入法
        state.input_text = state.input_text[:-1]
    return None
```

输入模式只认三个键：**Esc、Enter（含小键盘）、Backspace**。其他按键（包括数字 `1`–`4`、`T`、普通字母）在输入模式下什么都不做：普通字符会由输入法通过 `TEXTINPUT` 送上来，游戏不能把它们当选项或移动键。

三层优先级要记清楚：

| 状态 | 按 Backspace | 按 Enter | 按 Esc |
| --- | --- | --- | --- |
| `composition` 非空（正在拼写） | 忽略，交给输入法改拼音 | 忽略，交给输入法选词/上屏 | 清空 `composition`，仍留在输入框 |
| `composition` 为空，草稿非空 | 删除最后一个已上屏字符 | strip 后非空 → `_end_input()` + 返回 `("say", text)` | `_end_input()`，回到固定选项 |
| `composition` 为空，草稿空/纯空白 | 无事发生 | 返回 `None`，仍留在输入框 | `_end_input()`，回到固定选项 |
| 已退出输入框（普通模式） | 无事发生 | 打开输入框 | 返回 `("close", 0)` 关闭对话 |

这保证玩家不会想取消拼音却把对话关了，也不会把还没选词的半成品 `hello` + 拼写中的 `ni` 发送出去。

### 4.10 第 551–742 行：对话框的布局

`draw()` 的 docstring 先用教学注解总结了从底到顶的五步绘制顺序：半透明面板 → 立绘/回退头像 → 标题区（名字、住处、来源徽章、原因提示）→ 玩家回声与正文/等待动画 → 底部选项或输入框；并点明两个基准变量——`content_left`（文字区左边界，随立绘右缘移动）和 `option_top`（选项区上沿，立绘底边和正文底边都从它往上留 6px）。

先看骨架（640 高的窗口，960 宽）。左侧是大立绘，正文、名字和住处都从立绘右缘之后开始：

```
panel_rect() = (30, 280, 900, 334)         # y = 640 - 360, bottom = 614
                ┌ 立绘 (PNG, 底边 = option_top - 6 = 496)
                │ 陈海生约 388×310，顶边 186，探出面板上沿 94px
┌───────────────┴──────────────────────────────────────────┐ y=280
│              陈海生                        [DeepSeek]     │
│              码头 · 陈海生的地盘             本次真实调用了… │
│   (立绘)      你：玩家上一句（金色，最多 2 行）             │
│   覆盖左侧    正文（18px，逐字出现，按剩余高度截断）        │
│   文字区右移  ……                                          │
│ [1] 今天过得怎么样？          [3] 这小镇有什么新鲜事吗？  │
│ [2] 你最近在忙什么？          [4] 我先走了，回见。        │
│ [T] 自由输入文字，想聊什么都可以（Enter 也可以）          │
└──────────────────────────────────────────────────────────┘ y=614
```

**面板**（332–345、575–578 行）：

```python
@staticmethod
def panel_rect() -> pygame.Rect:
    """对话框在屏幕上的矩形。比旧版高 34px，给自由输入多留一行。"""
    return pygame.Rect(30, SCREEN_HEIGHT - 360, SCREEN_WIDTH - 60, 334)
```

旧版是 `Rect(30, 314, 900, 300)`；现在底部仍然停在 y=614（给底部留 26 像素），但顶部上移 34 像素、高度加到 334，用来容纳第三行“自由输入”入口。`panel_rect()` 做成静态方法，是为了让绘制和 `input_rect()` 共用同一份布局计算，不再在多个地方写死坐标。

`option_top = panel_rect.bottom - 112`（577 行）是所有底部区域的基准线：960×640 下等于 502。它同时给立绘定了底边：**`portrait_rect.bottom = option_top - 6`**，也就是 496。

**立绘与回退头像**（580–611 行）：

```python
portrait = load_portrait(state.npc.character_id)
if portrait is not None:
    portrait_rect = portrait.get_rect()
    portrait_rect.left = panel_rect.x + 14
    portrait_rect.bottom = option_top - 6
    target.blit(portrait, portrait_rect.topleft)
    content_left = portrait_rect.right + 24
else:
    portrait_rect = pygame.Rect(panel_rect.x + 18, panel_rect.y + 18, 86, 86)
    ...
    fallback = state.npc.frames["down"][0].subsurface((0, 0, 32, 40))
    fallback = pygame.transform.scale(fallback, (64, 80))
    target.blit(fallback, (portrait_rect.x + 11, portrait_rect.y + 3))
    content_left = panel_rect.x + 120
```

- **命中立绘**：`load_portrait(character_id)`（95–155 行）从 `settings.PORTRAIT_DIR`（即 `assets/portraits/`）读 `{character_id}.png`，按 `PORTRAIT_HEIGHTS`（默认 310，`su_yao` 为 350）等比缩放，结果缓存在 `_PORTRAIT_CACHE`。绘制时只定 `left = panel.x + 14` 与 `bottom = option_top - 6`，不裁切透明边：横构图胸像（陈海生、林小满、阿木）宽约 380–400px，顶边会自然探出对话框上沿，看起来像从面板后面冒出来；苏遥是竖构图（约 246×350），同样从选项区上方站起，但不会遮住太多横向空间。
- **缺图/坏图回退**：`load_portrait()` 返回 `None`（并把 `None` 也缓存住），代码走原来的 86×86 像素头像分支：`frames["down"][0]` 是 32×48 的站立帧，`subsurface((0, 0, 32, 40))` 只取上半部分——**切掉脚**，再放大到 64×80 放进框里（左右各 11、上 3、下 3）。

两种分支都会产出一个 `content_left`：立绘分支是 `portrait_rect.right + 24`（陈海生约 456，苏遥约 314），回退分支是 `panel.x + 120 = 150`。后面的名字、住处、回声、正文全部用它做左边界，所以布局不会和立绘重叠。

**名字 / 住处 / 徽章**（613–640 行）：

- 名字 24px 粗体，位于立绘右侧（`content_left, panel.y + 16`）。
- 住处 15px 灰色：`f"{home_name} · {name}的地盘"`，在名字下面（`panel.y + 46`）。
- 徽章右对齐：`DeepSeek`（绿）/ `本地模板`（灰）/ `思考中…`（金）。

徽章的 `topleft` 用 `panel_rect.right - badge_rect.width - 22` 算，所以文字多长都能贴右边。

**正文**（642–685 行）：

```python
body_font = load_font(18)
body_top = panel_rect.y + 78
body_left = content_left
body_width = panel_rect.right - 24 - body_left
# 立绘底部与选项区之间留 6px；正文绝对不能越过这条线。
body_bottom = option_top - 6
```

正文从 `content_left` 开始，右边留 24px；在陈海生旁边 `body_width` 约 450px，在回退头像旁边是 750px。行高 23。

玩家回声用 15px 金色，最多两行，每行 20px，说完加 4 像素空隙：

```python
if state.player_echo:
    echo = f"你：{state.player_echo}"
    echo_lines = limit_text_lines(small_font, echo, body_width, 2)
    for line in echo_lines:
        target.blit(small_font.render(line, True, COLOR_UI_ACCENT), (body_left, body_top))
        body_top += 20
    body_top += 4
```

即使玩家自由输入了 80 个字，回声也只占两行，正文不会被挤没。

等待时画“（某某正在想…）”，点的数量按 `get_ticks()/350 % 3` 在 1~3 之间循环（672 行）。每秒换约 2.86 次。

正常时：

```python
max_body_lines = max(1, (body_bottom - body_top) // 23)
shown = state.text[: state.visible_chars]
for line in limit_text_lines(body_font, shown, body_width, max_body_lines):
    target.blit(body_font.render(line, True, COLOR_UI_TEXT), (body_left, body_top))
    body_top += 23
```

**只对已经显示的前缀做换行**，所以文字是一个字一个字“长”出来的。因为 `wrap_text` 是贪心的，前缀变长不会让前面的断行位置回退，视觉稳定。

`max_body_lines` 用**当前剩余高度**除以行高算出：没有回声时最多 `(496-358)//23 = 6` 行（陈海生旁约 450px 宽，每行约 25 个汉字，6 行足够放下 100 字回复）；两行回声后剩 `(496-402)//23 = 4` 行。`limit_text_lines()` 在超出行数时保留前 `max_lines` 行，并把最后一行删到加上 `…` 也不超过 `body_width`，所以长回复/中途打字时都不会压住 `option_top` 以下的选项区或立绘。

**选项 / 提示 / 输入框**（687–722 行）：

```python
option_font = load_font(16)
option_top = panel_rect.bottom - 112
if state.pending:
    hint = small_font.render("等对方说完，或按 Esc 先离开。", True, COLOR_UI_MUTED)
    target.blit(hint, (panel_rect.x + 22, option_top))
elif state.typing:
    hint = small_font.render("按数字键或 T 跳过打字，按 Esc 离开。", True, COLOR_UI_MUTED)
    target.blit(hint, (panel_rect.x + 22, option_top))
elif state.input_active:
    self._draw_input_box(target, panel_rect, state)
else:
    for index, (key_label, text) in enumerate(DIALOGUE_OPTIONS):
        col = index % 2
        row = index // 2
        x = panel_rect.x + 22 + col * (panel_rect.width // 2 - 10)
        y = option_top + row * 31
        draw_keycap(target, x, y, key_label, active=index < 3)
        target.blit(option_font.render(text, True, COLOR_UI_TEXT), (x + 32, y + 2))
    free_x = panel_rect.x + 22
    free_y = option_top + 62
    draw_keycap(target, free_x, free_y, "T", active=True)
    target.blit(
        option_font.render("自由输入文字，想聊什么都可以（Enter 也可以）", True, COLOR_UI_TEXT),
        (free_x + 32, free_y + 2),
    )
```

底部区域有四种互斥状态，按优先级判断：

1. `pending` → 只显示“等对方说完，或按 Esc 先离开。”；
2. `typing`（打字机未完成）→ 显示“按数字键或 T 跳过打字，按 Esc 离开。”；
3. `input_active` → 调用 `_draw_input_box` 画自由输入框（见 4.11）；
4. 普通模式 → 两列两行固定选项 + 第三行 `[T] 自由输入文字…`。

两列两行：`index % 2` 决定左右，`index // 2` 决定上下。列间距是 `900//2 - 10 = 440`。所以 1/2 在左列，3/4 在右列。第三行 `free_y = option_top + 62`，与第二行（+31）同样间隔 31 像素；`T` 键帽高亮，后面是完整提示“自由输入文字，想聊什么都可以（Enter 也可以）”。

**标题区右侧原因**（724–742 行）：只在有 `reason` 且不在等待时显示。位置按 `panel_rect.right - reason_surface.get_width() - 22` 动态右对齐，y 是 `panel_rect.y + 46`——与住处同一行、靠右，但不再写死 `- 330`，所以长时间冷却或较长的“已强制离线”文案也不会被截断，更不会和左边可变的住处文字撞上。映射：

| `reason` | 显示 |
| --- | --- |
| `api` | 本次真实调用了 DeepSeek（绿色） |
| `min-interval` | 冷却中，本次用本地模板 |
| `no-api-key` | 没有 API Key，本次用本地模板 |
| `offline-forced` | 已强制离线，本次用本地模板 |
| 其他（如 `api-error:...`） | API 请求失败，已自动降级为本地模板 |

`min-interval` 只在显式设置了冷却间隔（例如 `DEEPSEEK_MIN_INTERVAL_SECONDS=600`）时才会出现；默认间隔为 0，有 Key 时每句话都是 `api`。这是给学习/排查用的：玩家能一眼看出这次到底花没花钱、为什么走了本地模板。

### 4.11 第 744–828 行：自由输入框 `_draw_input_box`

```python
def _draw_input_box(self, target, panel_rect, state) -> None:
    box = pygame.Rect(
        panel_rect.x + 22,
        panel_rect.bottom - 116,
        panel_rect.width - 44,
        104,
    )
    draw_panel(
        target, box,
        color=COLOR_UI_PANEL_LIGHT, alpha=252,
        border=COLOR_UI_ACCENT, radius=6,
    )
    ...
```

输入框画在面板底部（960×640 下是 `Rect(52, 498, 856, 104)`），金色边框表示“现在可以打字”。内部从左到右、从上到下：

- `text_font = load_font(18)`，`hint_font = load_font(14)`；
- `text_left = box.x + 12`、`text_width = box.width - 24`、`text_top = box.y + 10`；
- `committed = state.input_text`，`composition = state.composition`，`combined = committed + composition`。

**空草稿**时画灰色占位符 `"输入想说的话…"`，光标放在占位符开头。

**非空时**，把 `combined` 交给 `wrap_text(text_font, combined, text_width)`：

```python
all_lines = wrap_text(text_font, combined, text_width)
# 最多显示最后两行：80 个汉字约两行，光标永远在最后一行末尾。
start_line = max(0, len(all_lines) - 2)
lines = all_lines[start_line:]
char_offset = sum(len(line) for line in all_lines[:start_line])
committed_len = len(committed)
```

只画最后两行：80 个汉字在这个字号/宽度下约两行，超过时把前面的行滚出去，保证光标永远可见。如果某一行跨过“已上屏文字 / 拼写预览”的边界（`line_end > committed_len`），就把它拆成前缀 `prefix` 和后缀 `suffix`：前缀用普通文字色，后缀（正在拼写的拼音）用 `COLOR_UI_ACCENT` 强调色。`cut = max(0, committed_len - char_offset)` 处理这一行完全落在拼写部分、或者完全落在已上屏部分的情况，防止负数切片。每画完一行用 `text_font.size(line)[0]` 算出这一行实际像素宽度，记作 `last_x`，行高 23。

**光标**：`if (pygame.time.get_ticks() // 500) % 2 == 0:` 时在 `(caret_x, caret_y)` 画一个 2×20 的金色小矩形。500ms 闪烁一次，空输入时光标在占位符头，非空时在最后一行文字末尾右边 2 像素。

**底部提示**（`hint_font`，位于 `box.bottom - 24`）：

```python
hint = (
    f"Enter 发送 · Esc 取消 · Backspace 删除 · "
    f"{len(committed)}/{MAX_INPUT_CHARS}"
)
```

实时显示已上屏字数 / 80；`composition` 不计入计数，因为它还没上屏。

> **布局边界**：`_draw_input_box` 里两行文字的行高是 23，两行占 46 像素，从 `box.y + 10` 开始到 `box.y + 56`；底部提示在 `box.bottom - 24`（约 `box.y + 80`），中间留了余量，正常不会重叠。如果以后把 `MAX_INPUT_CHARS` 调大、又把可见行数改多，要重新核对 `box` 高度和提示位置。

### 4.12 第 831–910 行：HUD 的三块 + 靠近提示

```python
title_rect = pygame.Rect(18, 16, 250, 66)                    # 左上
status_rect = pygame.Rect(SCREEN_WIDTH - 300, 16, 282, 66)   # 右上
hint_rect = pygame.Rect(18, SCREEN_HEIGHT - 44, 540, 30)     # 左下
```

- **左上**：镇名“渔夫小镇”（26px 粗体）+ 当前地点（15px 金色）。地点由 `World._location_name()` 根据玩家坐标算出来（`world.py:328-362`）。
- **右上**：`engine.status_text`（在线/离线）+ `最近：{_reason_label(engine.last_reason)}`。状态颜色由 `engine.api_enabled` 决定。
- **左下**：操作提示（`"WASD / 方向键 移动     E / 空格 交谈     H 对话记录     Esc 退出"`，`alpha=190`）。只在对话框关闭时画（`if not dialogue_visible`），否则会被对话框盖住/显得拥挤。
- **靠近 NPC**：底部中间浮一个“按 E 和 某某 交谈”的面板，宽度按文字宽度算（`+90` 给键帽和边距），自动居中，`alpha=226`。同样只在对话框关闭时出现。

HUD 的 `__init__`（834–838 行）预加载四个字体（26 粗体/14/16/15）；`draw` 不接收 `dt`，也不保存游戏状态。它的 `draw` 是一组纯查询 + 绘制：给什么画什么。

### 4.13 第 913–1003 行：历史记录的遮罩与分页

```python
if not self.visible:
    return

veil = pygame.Surface((SCREEN_WIDTH, SCREEN_HEIGHT), pygame.SRCALPHA)
veil.fill((6, 10, 18, 190))
target.blit(veil, (0, 0))
```

先铺一层深色半透明遮罩，把游戏画面压暗，突出面板。**这也是“必须先建 SRCALPHA Surface”的另一个例子**：`fill` 到带 alpha 的 Surface 上，再 `blit`，才能混合。

面板是 `Rect(90, 60, SCREEN_WIDTH - 180, SCREEN_HEIGHT - 120)`，即 `Rect(90, 60, 780, 520)`，四周各留 60/90。`__init__`（918–923 行）预加载 24 粗体、14、17 三个字体并设 `offset=0`；`toggle`（925–927 行）翻转可见并回到 `offset=0`。

分页核心（968–973 行）：

```python
PAGE_SIZE = 5
...
end = max(0, len(events) - self.offset)
start = max(0, end - self.PAGE_SIZE)
visible = events[start:end]
self.offset = min(self.offset, max(0, len(events) - 1))
```

`events` 是 `engine.recent(40)` 的副本，按时间从旧到新。`offset` 的语义是“从最新一条往回跳过多少条”：

| `len=20, offset` | `end` | `start` | 显示 |
| --- | --- | --- | --- |
| 0 | 20 | 15 | 第 16–20 条（最新一页） |
| 1 | 19 | 14 | 第 15–19 条 |
| 5 | 15 | 10 | 第 11–15 条 |
| 15 | 5 | 0 | 第 1–5 条（最旧一页） |

所以 `offset` 越大，看的内容越旧。`end` 是“这一页的右端点（不含）”，`start` 往左数 5 条。

**越界保护**：`max(0, ...)` 防止 `offset > len` 时出现负索引；算完后再把 `offset` 钳到 `len-1`，防止一直按 ↓ 无限增大。

但顺序有个小问题：钳制发生在 `end/start` 计算**之后**。如果 `offset` 因为同一帧内连按多次 ↓（或外部代码直接赋值）而大于 `len(events)`，这一帧会算出 `end=0, start=0`，画出空列表和“显示 1-0 / 共 N 条”，下一帧才恢复。正常手速很难触发，但按键事件在 `World` 里是逐帧批处理的，理论上按得够快就能撞上。

**条目绘制**（975–994 行）：

```python
y = panel.y + 66
for event in visible:
    speaker = event.get("speaker", "?")
    color = COLOR_UI_ACCENT if speaker == "你" else COLOR_UI_TEXT
    stamp = _format_time(event.get("time", ""))
    header = f"{speaker}  {stamp}"
    ...
    for line in wrap_text(self.body_font, event.get("text", ""), panel.width - 60)[:3]:
        ...
        y += 22
    y += 8
```

- 说话人“你”用金色，NPC 用普通文字色。
- 每条正文最多显示 3 行（`[:3]`），超出的截断，避免一条长回复把整页挤爆。自由输入的 80 字长句也会在这里被截到 3 行，但完整文本保存在日志里。
- 每条之后加 8 像素空隙。

> **布局边界**：`PAGE_SIZE=5`、每条最多 3 行时，5 条大约需要 `5 × (22 + 3×22 + 8) = 480` 像素；而面板从 `y=126` 到 footer 之前只有约 `550-126=424` 像素。如果 5 条回复都很长，最后一条会压到下方的“显示 x-y / 共 N 条”上。这是分页常数和行数上限没有联动的结果。

### 4.14 第 1006–1025 行：两个小翻译器

```python
def _format_time(value: str) -> str:
    """把 ISO UTC 时间转成 HH:MM，方便阅读。失败就原样返回。"""
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.strftime("%H:%M")
    except ValueError:
        return value[:5] if value else "--:--"
```

- `Z` 是 UTC 的 ISO 写法，`fromisoformat` 在旧版本 Python 里不认，先替换成 `+00:00`。
- `strftime("%H:%M")` **不会转换时区**。带 `+00:00` 的时间会按 UTC 显示，不是本地时间。本作的日志时间就是 UTC，所以显示的是 UTC 的时:分。
- 解析失败（空串、格式不对）时返回前 5 个字符或 `--:--`。注意只捕获 `ValueError`；如果传入 `None` 会抛 `TypeError`，但调用处用了 `event.get("time", "")`，正常不会。

```python
def _reason_label(reason: str) -> str:
    if reason.startswith("api-error"):
        return "API 失败，已降级"
    return {
        "idle": "还没有对话",
        "api": "刚刚真实调用",
        "min-interval": "冷却中，本地模板",
        "no-api-key": "没有 Key，本地模板",
        "offline-forced": "强制离线",
    }.get(reason, reason)
```

`api-error: timeout` 这类带后缀的原因用 `startswith` 统一处理；未知原因原样显示。`engine.last_reason` 初始是 `"idle"`（`dialogue_engine.py:139`），所以刚进游戏右上角显示“最近：还没有对话”。

### 4.15 八个常见坑

> **常见坑 1：每帧 `load_font` 却以为它很便宜。**
> 本作有 `_FONT_CACHE`（`settings.py:112`），所以 `load_font(18)` 只是查字典。如果你绕过 `load_font`，直接 `pygame.font.Font("C:/Windows/Fonts/msyh.ttc", 18)`，每帧都会重新解析字体文件，60 FPS 下会明显卡顿。**缓存不是可选项，是这类 UI 的生命线。**

> **常见坑 2：把带 alpha 的颜色直接画到主屏。**
> `pygame.draw.rect(screen, (24, 30, 44, 180), rect)` 不会得到半透明面板。必须先 `Surface(..., SRCALPHA)`，画完再 `blit`。`draw_panel` 和 `HistoryOverlay` 的 `veil` 都是这个套路。

> **常见坑 3：长文本直接 `render`，不换行。**
> `font.render(long_text)` 会返回一张很宽的 Surface，超出面板也不会自动折行，直接盖到屏幕外。所有正文都必须先过 `wrap_text`，并且用 `max_width` 限制在面板内。对话框里还要用 `limit_text_lines()` 再限行：回声最多 2 行，正文按选项区上方的剩余高度算行数，超出加 `…`，否则 80 字回声 + 100 字回复在窄文字区里会压住选项。本作的历史记录还额外用 `[:3]` 限制行数；输入框也只显示最后两行。

> **常见坑 4：把 `offset` 的方向理解反。**
> `offset=0` 是**最新**一页，不是第一页。按 ↓ 让 `offset += 1`，看到的是更旧的内容。第一次读代码很容易以为 `offset` 是“从开头跳过多少条”，从而写出 `end = offset + PAGE_SIZE` 这种完全相反的逻辑。

> **常见坑 5：把 `TEXTEDITING` 当成已上屏文字。**
> `composition` 里的拼音只是预览。若把它拼进 `input_text`，玩家选候选词前就会把 `ni` 发出去，或者重复显示。正确做法是只在 `TEXTINPUT` 里追加到 `input_text`；`TEXTEDITING` 只写 `composition`，由 `_draw_input_box` 用强调色画在末尾，等 `TEXTINPUT` 到达时清空。

> **常见坑 6：打开/关闭输入框时忘了开关输入法。**
> 只画一个输入框、处理 `TEXTINPUT` 还不够：输入法没 `enable_ime()` 就收不到中文，退出输入框没 `disable_ime()` 平时 `WASD` 又会被吃掉；另外 `main.py` 必须在初始化前设 `SDL_IME_SHOW_UI=1`，否则 Windows 候选框不显示。`open_input()` / `_end_input()` 是唯一该开关输入法的地方，`open` / `close` / `set_pending` 都通过 `_end_input()` 兜底。

> **常见坑 7：每帧重新加载立绘，或者假设立绘一定存在。**
> `pygame.image.load()` + `smoothscale()` 很贵，绝不能放进每帧的 `draw()` 里直接做；`load_portrait()` 用 `_PORTRAIT_CACHE` 按角色 id 缓存结果，**失败（`None`）也缓存**。另外不要把 `portrait` 当成必然存在：文件被删、改坏或换了角色 id 时 `load_portrait()` 返回 `None`，`draw()` 要退回 `frames["down"][0]` 的像素头像，否则对话框会直接报错或整块不显示。测试 `test_portrait_assets_load_and_draw_for_all_npcs` 同时覆盖了“四张立绘都能画”和“`__missing__` 返回 `None`”。

> **常见坑 8：立绘和文字各写各的坐标。**
> 横构图胸像（陈海生、林小满、阿木）比旧的 86px 头像宽得多，如果把名字/正文仍写死在 `panel.x + 120` 或 `150`，就会压在立绘脸上。正确做法是让文字区的左边界 `content_left` 由立绘实际右缘推出（`portrait_rect.right + 24`），正文宽度、回声和正文行数都从它继续算；`body_bottom = option_top - 6` 则保证文字不会伸进选项区。换立绘尺寸时，这些偏移会跟着变，不需要改 `wrap_text()`。

---

## 5. 关键函数逐个拆

### `load_portrait(character_id) -> pygame.Surface | None`

- **输入**：角色 id（`chen_haisheng` / `lin_xiaoman` / `amu` / `su_yao`）。
- **返回**：等比缩放后的透明立绘 Surface；文件不存在、图片损坏时返回 `None`。
- **副作用**：第一次会读 `assets/portraits/{id}.png`、可选用 `convert_alpha()`、`smoothscale()`，结果写入模块级 `_PORTRAIT_CACHE`；之后只查缓存。
- **边界**：高度取 `PORTRAIT_HEIGHTS.get(id, DEFAULT_PORTRAIT_HEIGHT)`（默认 310，苏遥 350），宽度按原比例四舍五入且至少 1；`convert_alpha()` 在没有显示模式时会抛 `pygame.error`，这里吞掉并退回原图，保证无头测试也能跑。
- **调用处**：`DialogueBox.draw()`。

### `wrap_text(font, text, max_width) -> list[str]`

- **参数**：任意 `pygame.font.Font`、可能含 `\n` 的字符串、像素宽度上限。
- **返回**：行列表；空段会产生空字符串（用于空行）。
- **副作用**：无。
- **边界**：单字超宽仍会放入；O(行长²)；不处理英文单词整体换行（会把单词拆开）。空字符串会返回 `[""]`，`\n` 会保留为空行。
- **调用处**：`limit_text_lines()`、自由输入框文字、历史记录正文。

### `limit_text_lines(font, text, max_width, max_lines) -> list[str]`

- **输入**：字体、文本、像素宽度上限、最多显示行数。
- **返回**：换行后的行列表，最多 `max_lines` 行；超出时只保留前 `max_lines` 行，并在最后一行末尾补 `…`。
- **副作用**：无；内部只调用 `wrap_text()` 和 `font.size()`。
- **边界**：行数没超时原样返回，不加省略号；`max_lines` 由调用方保证 ≥ 1（正文处用了 `max(1, ...)`）；补省略号时会逐字删最后一行的字直到宽度放得下，极端窄宽度下最后一行可能只剩 `"…"`。
- **调用处**：`DialogueBox.draw()` 的玩家回声（2 行）和正文（按剩余高度算出的行数）。

### `draw_panel(target, rect, *, color, alpha, border, radius)`

- **参数**：目标 Surface、面板矩形、填充色、透明度、边框色、圆角。
- **副作用**：在 `target` 的 `rect.topleft` 处贴一张离屏图。
- **边界**：`rect` 尺寸必须为正；`alpha` 取 0–255。
- **不负责**：面板内的文字/头像，调用者自己往上画。

### `draw_keycap(target, x, y, label, *, size, active)`

- **参数**：左上角、标签（`"E"` / `"1"`..`"4"` / `"T"`）、边长、是否高亮。
- **副作用**：矩形 + 边框 + 居中文字。
- **边界**：`label` 过长会超出键帽，但本作只传单字符。
- **隐藏成本**：每次调用 `load_font`（已缓存）。

### `DialogueState`

- **构造**：必须给 `npc`，其余有默认值。
- **派生属性** `typing`：`visible_chars < len(text)`。
- **输入字段**：`input_active`（开关）、`input_text`（已上屏草稿）、`composition`（拼写预览）。
- **注意**：它是 dataclass，`==` 比较所有字段；本作没有拿它做相等判断。

### `DialogueBox.panel_rect() -> pygame.Rect`

- **返回**：`Rect(30, SCREEN_HEIGHT - 360, SCREEN_WIDTH - 60, 334)`。
- **副作用**：无。
- **用途**：`draw` 画面板、`input_rect()` 算候选框位置。

### `DialogueBox.input_rect() -> pygame.Rect`

- **返回**：`Rect(panel.x + 34, panel.bottom - 106, panel.width - 68, 28)`，即输入框文字区域的屏幕坐标。
- **用途**：`open_input()` 调用 `platform_input.place_ime_window(self.input_rect())`，让候选框贴近输入框。

### `DialogueBox.open(npc, greeting)`

- **副作用**：先 `_end_input()`（关输入法、清草稿），`visible=True`，新建 `state`，`visible_chars` 拉满。
- **边界**：重复调用会丢掉旧 `state`（旧的后台回复会被丢弃）。

### `DialogueBox.close()`

- **副作用**：先 `_end_input()`，`visible=False`，`state=None`。
- **边界**：关闭后 `update/handle_key/handle_event` 都安全地什么都不做。

### `DialogueBox.open_input()`

- **副作用**：清草稿/拼写，`input_active=True`；`place_ime_window → enable_ime → place_ime_window`。
- **边界**：`state is None`、`pending`、`typing` 时直接返回，不打开输入法。
- **调用处**：`handle_key` 的 `T` / `Enter` / `K_KP_ENTER` 分支。

### `DialogueBox._end_input()`

- **副作用**：若 `input_active` 为真则 `disable_ime()`；清 `input_active/input_text/composition`。
- **边界**：`state is None` 或已不在输入模式时安全；重复调用不会多关输入法。
- **调用处**：`open`、`close`、`set_pending`、`_handle_input_key` 的 Esc/Enter 分支。

### `DialogueBox.set_pending(player_text)`

- **副作用**：先 `_end_input()`；写回声、清正文、`pending=True`、重置计时。
- **边界**：`state is None` 时直接返回（防御后台线程与关闭的竞态）。

### `DialogueBox.set_reply(text, *, via_api, reason)`

- **副作用**：写正文、`pending=False`、重置 `elapsed/visible_chars`、记录来源。
- **边界**：同上；不检查 `text` 是否为空，空回复会显示空白。

### `DialogueBox.update(dt)`

- **副作用**：累加 `elapsed`，更新 `visible_chars`。
- **边界**：`state is None` 或 `pending` 时不动；`dt` 为 0 时不动；输入模式下继续跑但通常已满。
- **不负责**：重绘、网络。

### `DialogueBox.handle_event(event) -> tuple[str, int | str] | None`

- **参数**：任意 pygame 事件。
- **返回**：`KEYDOWN` 时等同 `handle_key(event.key)`；`TEXTINPUT`/`TEXTEDITING` 在输入模式下产生副作用并返回 `None`；其余返回 `None`。
- **副作用**：输入模式下修改 `input_text` / `composition`。
- **边界**：`state is None` 时忽略一切；非输入模式下忽略文字事件。

### `DialogueBox.handle_key(key) -> tuple[str, int | str] | None`

- **参数**：`pygame.K_*` 键值。
- **返回**：`("choice", 0..2)` / `("say", 非空文本)` / `("close", 0)` / `None`。
- **副作用**：打字中按数字/T/Enter 会把 `visible_chars` 拉满；按 T/Enter 会调用 `open_input()` 改输入状态并开输入法；输入模式下会改草稿、调 `_end_input()`。
- **边界**：等待中只认 Esc；输入模式只认 Esc/Enter/Backspace；普通模式 T/Enter/KP_ENTER 打开输入框；不处理小键盘数字。

### `DialogueBox._append_text(text)` / `_set_composition(text)`

- **副作用**：前者清 `composition`、逐字过滤并追加到 `input_text`（上限 80），每当写入 `input_text` 时触发；后者只覆盖 `composition`。
- **边界**：不在输入模式时直接返回；都过滤不可打印字符与 `\r\n\t`。

### `DialogueBox._handle_input_key(key) -> tuple[str, int | str] | None`

- **返回**：非空 Enter 提交时 `("say", text)`；其他情况 `None`。
- **副作用**：Esc 先清 `composition`，再按则 `_end_input()`；Enter 提交前 `_end_input()`；Backspace 删最后一个已上屏字符。
- **边界**：`composition` 非空时 Esc/Enter/Backspace 都只作用于拼写预览，不动已上屏文字、不发送。

### `DialogueBox.draw(target)`

- **副作用**：画面板；加载并贴出大立绘（缺图时画 86×86 的回退像素头像）；按 `content_left` 画名字、住处、徽章；画最多两行的玩家回声；画思考提示或按剩余高度截断的正文；画底部区域（等待提示/打字提示/输入框/选项+T）；在标题区右侧动态右对齐原因文案。
- **边界**：`not visible` 或 `state is None` 时直接返回；立绘/回退头像都只决定 `content_left`，正文宽度 `= panel.right - 24 - content_left`，正文底边 `= option_top - 6`，所以任何长度的文字都不会压住选项。
- **注意**：坐标都是相对面板/立绘的偏移，改面板尺寸或立绘高度要一起检查（`panel_rect()`、`DEFAULT_PORTRAIT_HEIGHT`、`PORTRAIT_HEIGHTS`、`input_rect()`、`_draw_input_box` 的 `box`）。原因文案改右对齐后不再依赖固定宽度 `330`。

### `DialogueBox._draw_input_box(target, panel_rect, state)`

- **副作用**：画输入框面板、占位符或最多两行文字（拼写部分用强调色）、闪烁光标、底部提示与字数计数。
- **边界**：只在 `input_active` 时由 `draw` 调用；`combined` 为空时走占位符分支。

### `HUD.draw(target, *, engine, location, near_npc, dialogue_visible)`

- **参数**：引擎只读三个属性；`location` 字符串；最近 NPC；对话框是否打开。
- **副作用**：画四块（两个常驻面板 + 底部提示 + 靠近提示）。
- **边界**：`near_npc is None` 或对话打开时，不画底部提示和靠近提示。
- **不负责**：计算地点、找最近 NPC（都在 `World`）。

### `HistoryOverlay.toggle()`

- **副作用**：翻转 `visible`，并把 `offset` 重置为 0。
- **注意**：每次打开都回到最新一页。

### `HistoryOverlay.handle_key(key)`

- **副作用**：Esc/H 关闭；↑ 减少 `offset`（更新）；↓ 增加（更旧）。
- **边界**：↑ 有 `max(0, ...)`；↓ 不在这里钳制，靠 `draw` 里钳制。

### `HistoryOverlay.draw(target, events)`

- **参数**：事件列表（`engine.recent(40)` 的副本）。
- **副作用**：遮罩、面板、标题、条目、页码。
- **边界**：空列表显示提示并提前返回；`offset` 钳制在计算之后（见 4.13）。
- **不负责**：读日志文件、排序（引擎已经按时间给好）。

### `_format_time(value)`

- **返回**：`HH:MM`（UTC），或原始值前 5 字符，或 `--:--`。
- **边界**：只捕 `ValueError`；不转换本地时区。

### `_reason_label(reason)`

- **返回**：中文短语；未知原因原样返回。
- **边界**：`api-error` 前缀统一处理；空字符串会返回空字符串。

---

## 6. 和其他文件怎么配合

| 方向 | 文件 | 约定 |
| --- | --- | --- |
| 我依赖 | `settings.py` | 7 个 UI 颜色、`SCREEN_WIDTH/HEIGHT`、`PORTRAIT_DIR`、`load_font` |
| 我依赖 | `assets/portraits/` | `{character_id}.png` 四张透明立绘；缺图时 `load_portrait()` 返回 `None`，退回像素头像 |
| 我依赖 | `game/sprites.py` | 只 import `NPC` 做类型标注；运行时读 `npc.name/home_name/frames` |
| 我依赖 | `game/platform_input.py` | `place_ime_window(rect)`、`enable_ime()`、`disable_ime()` |
| 我被调用 | `game/world.py:77-79` | 创建三个 UI 对象 |
| 我被调用 | `game/world.py:102-126` | 历史/对话框事件；对话框分支传**所有事件**给 `handle_event`，再分发 `close` / `choice` / `say` |
| 我被调用 | `game/world.py:207-208` | 每帧 `dialogue_box.update(dt)` |
| 我被调用 | `game/world.py:285-293` | 绘制顺序：HUD → 对话框 → 历史 |
| 我读取 | `dialogue_engine.py` | `status_text / api_enabled / last_reason / recent(40)` |
| 我约定 | `world.py:38-42` | `PLAYER_LINES` 只对应固定选项前 3 项；自由输入文字直接传给 `_start_reply(player_text)` |
| 我约定 | `main.py:40` | `SDL_IME_SHOW_UI=1` 必须在 pygame 初始化前设置，候选框才显示 |

**协议契约**：

1. `handle_event` / `handle_key` 返回动作元组，不直接发请求或关窗口；副作用由 `World` 执行。
2. 第 4 个固定选项永远返回 `("close", 0)`，永远不进入 `PLAYER_LINES`。
3. 自由输入只在按 Enter 提交非空（strip 后）文字时返回 `("say", text)`；打开/取消/收字/删字都返回 `None`。发送的文字最多 80 个字符，且不包含 `composition` 里的拼音。
4. 打开输入框时调用 `enable_ime()` 并定位候选框；退出输入框、关闭对话、进入等待时都必须 `disable_ime()`。
5. `text` 为空时 `typing=False`；调用方必须先判断 `pending`。
6. 历史事件是 `dict`，至少含 `speaker`、`time`、`text` 三个键（缺失时有默认值）。

---

## 7. 怎么调试

| 想看什么 | 怎么做 |
| --- | --- |
| 对话框长什么样 | `python main.py --screenshot shot.png --dialogue`（`main.py` 的截图分支） |
| 增加输入框后的界面 | 在测试或临时脚本里 `box.open_input()` 后 `box.draw(surface)`，参考 `tests/test_input.py` 的绘制冒烟测试 |
| 打字到哪了 | 临时打印 `state.visible_chars, len(state.text), state.pending` |
| 自由输入状态 | 临时打印 `state.input_active, repr(state.input_text), repr(state.composition)` |
| 换行对不对 | 直接调 `wrap_text(load_font(18), "很长的一句话...", 750)`，打印每行和 `font.size(line)` |
| 立绘有没有加载 | 调 `load_portrait("chen_haisheng")`，看返回值是否为 `None`、`get_size()` 是否为约 388×310；四张图可参考 `assets/portraits/` |
| 文字会不会压住选项 | 用 `limit_text_lines(load_font(18), "字"*150, 450, 4)` 看返回行数 ≤ 4 且末行以 `…` 结尾 |
| 面板太透/太实 | 改 `draw_panel` 的 `alpha`，或调用处的 `alpha=190/214/226/246/252` |
| 选项索引错位 | 在 `World.handle_event` 打印 `kind, payload`，或临时打印 `_start_reply` 收到的 `player_text` |
| 历史 offset 怪 | 打印 `len(events), offset, start, end`，对照 4.13 的表 |
| 中文字体没生效 | 看 `settings._FONT_CANDIDATES` 里第一个存在的文件；Linux 上可能落到 `SysFont` |
| 候选框不出现/位置不对 | 确认 `main.py` 启动前设了 `SDL_IME_SHOW_UI=1`；在真实窗口打开输入框后看 `input_rect()` 的坐标 |

一个很有用的临时改法：把 `draw_panel` 的 `alpha` 临时设成 255，如果面板仍然不显示，问题就不在透明混合，而在坐标或绘制顺序。

---

## 8. 动手改一改

### 练习 1（简单）：调打字速度和选项文案

把 `DialogueBox.CHARS_PER_SECOND` 从 40 改成 80，回复会“唰”地出现；改成 10，会慢到想按数字或 T 跳过。

然后改第 1 个选项的文案，例如：

```python
DIALOGUE_OPTIONS = (
    ("1", "今天钓到鱼了吗？"),
    ...
)
```

**注意**：只改 UI 文案不会改送进引擎的台词，因为引擎读的是 `world.PLAYER_LINES[0]`。要两边一起改，还得保证第 4 项仍然是 `("4", "我先走了，回见。")`，否则“离开”会变成一次真实请求。这个练习的目的就是让你亲手碰到这个耦合。自由输入第三行的提示文案在 `draw` 的 `free_y` 分支里，改它不影响逻辑。

### 练习 2（中等）：给历史记录加 PageUp / PageDown

现在一次只滚 1 条。加按页滚动，需要知道总条数。可以在 `draw` 里把总数记下来：

```python
class HistoryOverlay:
    def __init__(self):
        ...
        self._total = 0

    def handle_key(self, key: int) -> None:
        ...
        elif key == pygame.K_PAGEUP:
            self.offset = min(self._total - 1, self.offset + self.PAGE_SIZE)
        elif key == pygame.K_PAGEDOWN:
            self.offset = max(0, self.offset - self.PAGE_SIZE)

    def draw(self, target, events):
        ...
        self._total = len(events)
        self.offset = min(self.offset, max(0, len(events) - 1))
        ...
```

先想清楚 PageUp 应该是“更旧”还是“更新”（按现在的 offset 语义，`+PAGE_SIZE` 是更旧）。再在标题右侧的提示里加上“PgUp/PgDn 翻页”。

### 练习 3（进阶）：统一固定选项数据源

把“显示文案”和“送进引擎的台词”合并成一份数据，用 `None` 表示“只关闭”：

```python
# ui.py
DIALOGUE_OPTIONS = (
    ("1", "今天过得怎么样？", "今天过得怎么样？"),
    ("2", "你最近在忙什么？", "你最近在忙什么？"),
    ("3", "这小镇有什么新鲜事吗？", "这小镇有什么新鲜事吗？"),
    ("4", "我先走了，回见。", None),
)

def option_line(index: int) -> str | None:
    return DIALOGUE_OPTIONS[index][2]
```

`handle_key` 不再硬编码 3：

```python
index = key - pygame.K_1
if 0 <= index < len(DIALOGUE_OPTIONS):
    if DIALOGUE_OPTIONS[index][2] is None:
        return ("close", 0)
    return ("choice", index)
return None
```

`World.handle_event` 的 `choice` 分支改成 `text = option_line(payload); if text is not None: self._start_reply(text)`，并删掉 `PLAYER_LINES`（或让它由 `ui` 派生）。自由输入的 `say` 分支不变。最后检查：

- `draw` 里 `active=index < 3` 要改成 `active=option_line(index) is not None`；
- 测试里有没有直接 import `PLAYER_LINES`；
- 加第 5 个问题时，`handle_key` 的键范围是否还写死 `K_4`，以及键盘映射是否和 `handle_key` 的类型标注（`payload` 可能是 `int` 或 `str`）一致。

这个改动会同时碰 `ui.py`、`world.py`，是理解“UI 与业务边界”的好练习。

### 练习 4（中等）：给自由输入加上“上次输入”历史

现在每次 `open_input()` 都会清空 `input_text`。试着在 `DialogueBox` 上保存最近 3 条成功提交的自由文本（在 `_handle_input_key` 返回 `("say", text)` 之前记录），输入模式下按 `↑` 取出上一条，按 `↓` 取更新的。注意：

- 输入模式目前只认 Esc/Enter/Backspace，`↑`/`↓` 要新增分支；这两个键通常不是输入法上屏键，但有些输入法用它们翻候选页——要在真实中文输入法下确认事件是否到达游戏；
- 取历史时同样要清空 `composition` 并限制总长度不超过 `MAX_INPUT_CHARS`；
- 写测试时用 `TEXTINPUT` 准备草稿，不要直接改 `state.input_text`。

---

## 9. 自测题

**Q1.** 为什么 `wrap_text` 不能直接用 `textwrap.wrap(text, width=30)`？

<details>
<summary>答案</summary>

`textwrap` 按字符数/空格断行，不知道字体和像素宽度。中文没有空格，整句会被当成一个长单词；全角/半角字符宽度不同，按固定字符数切会溢出或浪费空间。`wrap_text` 用 `font.size` 逐字测量真实宽度。

</details>

**Q2.** 对话框有 4 个固定选项，按 4 之后发生了什么？`PLAYER_LINES` 会越界吗？按 T 呢？

<details>
<summary>答案</summary>

`handle_key` 算出 `index=3`，直接返回 `("close", 0)`，不返回 `choice`。`World` 收到 `close` 只调用 `dialogue_box.close()`，不会访问 `PLAYER_LINES`。即使错误地返回 `choice 3`，`World` 的 `isinstance(payload, int) and 0 <= payload < len(PLAYER_LINES)`（3 < 3 为假）也会拦住。按 T/Enter 不返回动作，而是调用 `open_input()` 打开自由输入框；之后输入文字并按 Enter，返回的是 `("say", text)`，`World` 直接把 `text` 传给 `_start_reply(player_text)`，不经过 `PLAYER_LINES`。

</details>

**Q3.** 为什么半透明面板要先建 `SRCALPHA` Surface？直接在主屏上画带 alpha 的矩形会怎样？

<details>
<summary>答案</summary>

主屏幕通常没有 per-pixel alpha，`pygame.draw` 的 alpha 分量不会被正确混合，结果是实色块或颜色异常。离屏 `SRCALPHA` Surface 的每个像素带 alpha，最后 `blit` 时才和背后的地图混合，得到真正的半透明。

</details>

**Q4.** `elapsed=0.10`、`CHARS_PER_SECOND=40` 时显示几个字？为什么不是 4 个？

<details>
<summary>答案</summary>

`int(0.10 * 40) = int(4.0) = 4`，正好 4 个。如果是 `elapsed=0.099`，`int(3.96)=3`。向下取整保证“时间没到就不提前显示”。打字机按时间算，所以 30/144 FPS 都是每秒 40 字。

</details>

**Q5.** 历史记录 `len(events)=12`、`offset=3`，显示哪几条？再按一次 ↓ 呢？

<details>
<summary>答案</summary>

`end = 12-3 = 9`，`start = 9-5 = 4`，显示索引 4..8（第 5–9 条，从 0 开始数）。再按 ↓，`offset=4`，`end=8, start=3`，显示第 4–8 条，内容更旧。`offset` 越大越接近历史开头。

</details>

**Q6.** 为什么要有 `handle_event` 而不直接用 `handle_key`？`TEXTINPUT` 进入时，`DialogueBox` 靠什么判断要不要收下它？

<details>
<summary>答案</summary>

`handle_key` 只接受键值，处理不了 `TEXTINPUT` / `TEXTEDITING` 这两类带 `event.text` 的事件，所以要有 `handle_event` 做事件类型分发：`KEYDOWN` 转给 `handle_key`，其余事件只有在 `state.input_active` 为真时才看 `TEXTINPUT` / `TEXTEDITING`。非输入模式下 `TEXTINPUT` 被直接忽略，普通字母键也不会影响选项或移动。`World.handle_event` 在对话框打开时把全部事件都交给 `handle_event`，因此两处配合才能收全文字事件。

</details>

**Q7.** 为什么 `open_input()` 要清空 `input_text` 和 `composition`？哪些地方会调用 `_end_input()`？为什么 `disable_ime()` 要放在 `_end_input()` 里而不是每个调用方各写一遍？

<details>
<summary>答案</summary>

每次打开新的输入框应该是空草稿；否则上一次取消或发送剩下的文字/拼音会残留。`_end_input()` 被 `open`、`close`、`set_pending` 以及输入模式下的 Esc/Enter 提交分支调用：覆盖“重新打开对话、关闭对话、进入等待、取消输入、提交发送”所有离开输入状态的路径。把 `disable_ime()` 集中在这里，并以 `if self.state.input_active` 作为守卫，能保证输入法只关一次且不会在非输入状态误关；如果散落在调用方，漏一个就会出现“框关了但 WASD 仍被输入法吃掉”的 bug。

</details>

**Q8.** 输入框打开时按 Esc 为什么不会直接关闭对话？请说出完整的按键序列。

<details>
<summary>答案</summary>

输入模式下 `handle_key` 一开头就把键转给 `_handle_input_key`：如果 `composition` 非空，第一次 Esc 只清空拼写预览；如果 `composition` 为空，Esc 调用 `_end_input()` 退出输入框并摘掉输入法，返回 `None`，对话框仍然可见，且此时才回到普通模式。再按一次 Esc 才会走到普通模式的 `K_ESCAPE` 分支，返回 `("close", 0)` 让 `World` 关闭对话。所以最多需要“清拼写 → 退输入框 → 关对话”三次 Esc，绝不会一次 Esc 同时取消输入和关对话。

</details>

**Q9.** 对话框面板高度从 300 改成 334 后，为什么底部位置没有变？`option_top` 为什么用 `panel_rect.bottom - 112` 而不是写死数字？

<details>
<summary>答案</summary>

`panel_rect()` 新公式的顶部是 `SCREEN_HEIGHT - 360`，高度 334，所以 bottom 仍然是 `SCREEN_HEIGHT - 26`（640 窗口下 614），与旧版 `314 + 300 = 614` 相同；多出来的 34 像素全部用在面板上方，给第三行自由输入入口留空间。`option_top = panel_rect.bottom - 112` 以及第三行 `option_top + 62` 都相对面板底边计算，便于和其他相对偏移一起调整；立绘的底边也挂在 `option_top - 6` 上，所以选项区一动，立绘和正文底边会跟着动。不过 `_draw_input_box` 里的 `panel.bottom - 116`、`input_rect()` 的 `panel.bottom - 106` 仍是散落的魔数，如果以后改布局要一起检查。

</details>

**Q10.** 把 `assets/portraits/chen_haisheng.png` 临时改名后打开对话框会怎样？为什么 `load_portrait()` 要把 `None` 也写进缓存？如果陈海生的回复有 150 字、玩家上一句有 80 字，正文最多显示几行？

<details>
<summary>答案</summary>

对话框不会崩：`load_portrait("chen_haisheng")` 返回 `None`，`draw()` 走回退分支，在左上角画 86×86 的像素头像，`content_left` 回到 `panel.x + 120 = 150`。第一次失败后把 `None` 也存进 `_PORTRAIT_CACHE`，之后每帧查缓存直接得到 `None`，不必每帧都去 `stat()`/`load()` 一个不存在的文件。文字方面，陈海生立绘约 388×310：`content_left = 30 + 14 + 388 + 24 = 456`，`body_width = 930 - 24 - 456 = 450`；`body_top` 从 358 开始，80 字回声经 `limit_text_lines(..., 2)` 最多占两行（40px）再留 4px，正文从 402 开始，`body_bottom = 496`，`max_body_lines = (496 - 402) // 23 = 4`，所以 150 字正文最多画 4 行，超出的部分以 `…` 结束，不会碰到 y=502 的选项区。

</details>

---

## 10. 一页速查

```text
UI = 手写三块：HUD / DialogueBox / HistoryOverlay

中文换行：
  wrap_text(font, text, max_width)
  按 \n 分段 → 逐字累加 → font.size 超宽就收行
  不能用 textwrap（按字符数，不知道像素宽度）
  limit_text_lines(font, text, max_width, max_lines)：只留前 max_lines 行，末行补 …

半透明：
  Surface(size, SRCALPHA) → draw → blit
  直接往主屏画 alpha 不生效

选项与输入映射：
  按键 1/2/3 → ("choice", 0/1/2) → _start_reply(PLAYER_LINES[0/1/2])
  按键 4   → ("close", 0)        → 只关闭，不送引擎
  T / Enter / 小键盘 Enter → open_input()
  输入中 Enter（非空、无拼写）→ ("say", text) → _start_reply(text)
  输入中 Esc → 清拼写 → 退输入框 → 再按 Esc 才关对话
  打字机中按选项/T/Enter → 先显示完整句，返回 None（要再按一次）
  等待中 → 只认 Esc（关闭）；其他键被吞

自由输入框（DialogueState 字段）：
  input_active  bool     是否打开
  input_text    str      已上屏草稿，最多 MAX_INPUT_CHARS=80 字
  composition   str      拼写预览（TEXTEDITING），只显示不发送

输入法接线（DialogueBox 内）：
  open_input → place_ime_window → enable_ime → place_ime_window
  _end_input → 若 input_active 则 disable_ime，清三个输入字段
  handle_event: KEYDOWN→handle_key；输入模式下 TEXTINPUT→_append_text、TEXTEDITING→_set_composition
  _append_text: 清 composition，跳过不可打印/换行，到 80 字 break
  _handle_input_key: Esc(先清拼写) / Enter|KP_ENTER(strip 后非空才发) / Backspace(无拼写才删)
  main.py 初始化前设 SDL_IME_SHOW_UI=1，候选框才显示

DialogueState 全字段：
  npc / text / player_echo / pending / reason / via_api / elapsed / visible_chars
  / input_active / input_text / composition
  typing = visible_chars < len(text)

状态切换：
  open         _end_input() + 招呼语直接显示完（visible_chars = len）
  close        _end_input() + visible=False, state=None
  set_pending  _end_input() + 清正文、pending=True、记回声
  set_reply    pending=False、elapsed=0、从头打字
  update       40 字/秒，pending 时不推进

对话框布局（960×640）：
  panel_rect() = (30, 280, 900, 334)，bottom=614
  input_rect() = (64, 508, 832, 28)（候选框定位）
  option_top = bottom-112 = 502
  立绘（从 assets/portraits/{id}.png 懒加载并缓存）：
    默认高 310（陈海生约 388×310，林小满约 401×310，阿木约 380×310），苏遥 350（约 246×350）
    left = panel.x+14 = 44，bottom = option_top-6 = 496，顶部自然探出面板上沿
    content_left = portrait_rect.right + 24；缺图/坏图回退 86×86 像素头像，content_left = 150
  名字/住处/徽章起点 = content_left；徽章右对齐 panel.right - width - 22
  正文（18px，行高 23）：x = content_left，宽 = panel.right - 24 - content_left
    body_top = panel.y + 78 = 358，body_bottom = option_top - 6 = 496
    回声（15px 金色）最多 2 行（行高 20，后留 4px）
    正文最多 max(1,(body_bottom-body_top)//23) 行，用 limit_text_lines 超出补 …
  两列：1/2 在 y=502，3/4 在 y=533；第三行 T 在 y=564
  输入框 box = (52, 498, 856, 104)，最多显示最后两行文字 + 拼写强调色
  光标：get_ticks()//500 % 2 闪烁，2×20 金色
  底部提示：Enter 发送 · Esc 取消 · Backspace 删除 · n/80
  原因右对齐：panel.right - reason宽 - 22，y = panel.y + 46
    min-interval 文案：冷却中，本次用本地模板
  draw 底部优先级：pending 提示 > typing 提示 > 输入框 > 选项+T 入口

历史：
  PAGE_SIZE=5，offset=从末尾往回跳几条
  offset=0 最新；↓ 更旧；↑ 更新
  veil (6,10,18,190) 压暗全屏
  每条最多 3 行（[:3]）

HUD：
  左上镇名+地点，右上后端状态+最近原因
  底部操作提示（对话时隐藏，alpha=190），靠近 NPC 的 E 提示（alpha=226）

记住：
  字体走 load_font（有缓存）
  长文本必须 wrap_text
  offset 从末尾数，不是从开头
  composition 不进 input_text；只有 TEXTINPUT 才上屏
  T/Enter 打开输入框；输入框打开时数字键不再选选项
```

上一篇：[`10-game-sprites.md`](10-game-sprites.md)——角色怎么移动、碰撞和绘制。
下一篇：[`12-game-world.md`](12-game-world.md)——把所有东西组装成一帧画面。
