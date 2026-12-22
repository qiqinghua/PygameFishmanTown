# `game/ui.py`：没有控件库，就自己画 HUD、对话框和历史记录

> 文件位置：`game/ui.py` · 532 行 · 难度：★★★☆☆
>
> 前置阅读：[`02-settings.md`](02-settings.md)（颜色、字体、`load_font`）、[`10-game-sprites.md`](10-game-sprites.md)（`npc.frames` 从哪来）。
>
> 读完后你应该能回答：
> - 中文没有空格，`wrap_text` 凭什么知道该在哪换行？
> - 为什么半透明面板不能直接 `pygame.draw.rect(screen, (r,g,b,180))`？
> - 对话框有 4 个选项，为什么对话引擎只收到 3 句玩家台词？第 4 个去哪了？
> - 打字机为什么按时间推进而不是每帧加一个字？历史记录的 `offset` 到底从哪头数？

---

## 0. 一句话定位

**`ui.py` 用最原始的 `font.render` + `blit` + `draw.rect` 手写三块界面：常驻 HUD、底部对话框（含打字机和选项）、按 H 打开的对话记录。**

pygame 没有按钮、文本框、布局系统。这个文件就是"没有控件库时，一个界面要怎么写"的完整样本。它不产生对话内容，也不决定玩家选了哪句之后发生什么——那些在 `world.py` 和 `dialogue_engine.py`。

删掉它会怎样？游戏还能跑，但屏幕上没有任何文字和面板；`world.py` 的 `HUD()`、`DialogueBox()`、`HistoryOverlay()` 三行直接报 `ImportError`。

---

## 1. 它在整个游戏里的位置

```
                         dialogue_engine.py
                    greeting() / say() / recent(40)
                    status_text / api_enabled / last_reason
                              │
World.handle_event            │              World.draw
  world.py:96                 │                world.py:240
  ├─ history.handle_key ──────┼──► HistoryOverlay.draw(screen, events)
  └─ dialogue_box.handle_key ─┼──► DialogueBox.draw(screen)
       │                      │         └─ state.npc.frames["down"][0]
       │ ("choice", i)        │
       ▼                      │
  world._start_reply(i)       │
  PLAYER_LINES[i] ────────────┘
                              │
                              └──► HUD.draw(screen, engine=..., ...)
```

三条调用链要分开记：

1. **键盘**：`World.handle_event` 把按键交给 `HistoryOverlay` 或 `DialogueBox`，拿回一个元组，再由 `World` 决定关框还是发请求。
2. **每帧更新**：只有 `DialogueBox.update(dt)`，负责打字机计时。
3. **绘制**：`HUD → DialogueBox → HistoryOverlay`，后画的盖住先画的。历史记录最上层，所以它能压暗整个屏幕。

UI 不直接调用对话引擎，只通过 `World` 传进来的 `engine` 读三个属性，通过 `state` 拿 NPC。这条边界让 UI 可以在没有网络、没有引擎的情况下单独构造测试。

---

## 2. 读之前必须懂的 6 个概念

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

不是"每帧加一个字"，而是记录"已经显示了多少字"：`visible_chars = int(elapsed * 每秒字数)`。这样 30 FPS 和 144 FPS 的阅读速度一致。

### 2.6 元组协议

`DialogueBox.handle_key` 不直接关窗口、不发请求，只返回：

- `("choice", 0..2)`：玩家选了第 1/2/3 个话题；
- `("close", 0)`：玩家要走；
- `None`：这次按键没有产生动作。

**UI 只表达意图，`World` 执行副作用。** 这是这个文件最好的一处设计。

---

## 3. 代码地图

| 行号 | 内容 | 一句话 |
| --- | --- | --- |
| 1–15 | 模块 docstring | 三块 UI + 三条学习提示 |
| 17–36 | import | dataclass、datetime、`NPC`、颜色/尺寸/字体 |
| 38–44 | `DIALOGUE_OPTIONS` | 4 个选项，第 4 个是"离开" |
| 47–66 | `wrap_text` | 按像素宽度逐字换行 |
| 69–84 | `draw_panel` | 半透明圆角面板 |
| 87–107 | `draw_keycap` | 键帽 `[E]` / `[1]` |
| 110–125 | `DialogueState` | 对话框当前内容 + `typing` |
| 128–335 | `DialogueBox` | 打开/关闭/等待/回复/按键/绘制 |
| 139–141 | `__init__` | 两个字段：`visible`、`state` |
| 147–155 | `open` | 招呼语直接显示完 |
| 157–159 | `close` | 清空状态 |
| 161–168 | `set_pending` | 清正文、记玩家回声、进入等待 |
| 170–178 | `set_reply` | 写入回复、重置打字计时 |
| 184–193 | `update` | 按时间推进 `visible_chars` |
| 195–221 | `handle_key` | 返回 `choice` / `close` / `None` |
| 227–335 | `draw` | 面板、头像、名字、正文、选项、原因 |
| 338–417 | `HUD` | 左上镇名、右上后端状态、底部提示 |
| 420–510 | `HistoryOverlay` | 遮罩 + 分页浏览 |
| 513–519 | `_format_time` | ISO 时间 → `HH:MM` |
| 522–532 | `_reason_label` | 原因代码 → 中文 |

---

## 4. 逐段讲解

### 4.1 第 38–44 行：4 个选项，3 句台词

```python
DIALOGUE_OPTIONS = (
    ("1", "今天过得怎么样？"),
    ("2", "你最近在忙什么？"),
    ("3", "这小镇有什么新鲜事吗？"),
    ("4", "我先走了，回见。"),
)
```

`world.py` 里另有一份：

```python
PLAYER_LINES = (
    "今天过得怎么样？",
    "你最近在忙什么？",
    "这小镇有什么新鲜事吗？",
)
```

两份数据的长度故意不同，索引关系是：

| 按键 | `index = key - K_1` | UI 显示 | `handle_key` 返回 | `World` 做什么 |
| --- | --- | --- | --- | --- |
| `1` | 0 | 今天过得怎么样？ | `("choice", 0)` | `PLAYER_LINES[0]` 送引擎 |
| `2` | 1 | 你最近在忙什么？ | `("choice", 1)` | `PLAYER_LINES[1]` 送引擎 |
| `3` | 2 | 这小镇有什么新鲜事吗？ | `("choice", 2)` | `PLAYER_LINES[2]` 送引擎 |
| `4` | 3 | 我先走了，回见。 | `("close", 0)` | 只 `dialogue_box.close()`，**不送引擎** |

第 4 项不是一个"问题"，而是一个伪装成选项的"离开"按钮。它只关闭对话框，不产生网络请求、不写对话日志、不花 token。

`draw` 里还有个视觉提示：`draw_keycap(..., active=index < 3)`（第 313 行）。前三个键帽高亮，第 4 个不高亮。

**为什么不在 UI 里直接处理第 4 项？** 因为关闭对话框是"世界状态"的变化，应该由 `World` 执行。UI 只返回 `("close", 0)`，这样以后加"关闭时保存进度""关闭时播放音效"都只需要改 `World`。

`World` 还有一层保险（`world.py:117`）：

```python
elif kind == "choice" and 0 <= index < len(PLAYER_LINES):
```

即使 UI 错误地对第 4 项返回了 `choice 3`，`3 < 3` 为假，也不会越界。两层检查都在，说明作者知道这个映射很脆弱——这正是下面"重构思考"要处理的问题。

> **重构思考**：选项文案和玩家台词是同一个东西，却存在两个文件里，靠"前 3 个索引对齐"这种隐式约定维持。加第 4 个问题时，你必须同时改 `ui.DIALOGUE_OPTIONS`、`world.PLAYER_LINES`、`handle_key` 里的 `K_1..K_4` 范围，漏一个就出错。更稳的做法是只保留一份数据，用一个字段区分"提问"和"离开"。

### 4.2 第 47–66 行：中文换行只能逐字量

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
2. 对每个字，把它接到当前行末尾，问字体："这一整行有多宽？"
3. 如果**当前行非空**且超宽，就把当前行收起来，这个字另起一行。
4. 否则接受这个字。
5. 每段结束把最后一行也收起来（空段会产生一个空字符串，正好当空行）。

`font.size(text)` 只测量、不渲染，比 `render` 便宜。它返回 `(宽, 高)`，这里只取宽度。

**为什么不能用 `textwrap`？**

| `textwrap` | `wrap_text` |
| --- | --- |
| 按字符数/空格断行 | 按真实像素宽度断行 |
| 中文整句没有空格，会被当成一个"长单词" | 每个汉字都可以是断点 |
| 不知道字体、字号 | 用 `font.size` 精确测量 |
| 全角/半角混排会算错 | 宽字符自然占更宽 |

英文里 `i` 和 `W` 宽度差很多，中文里"一"和"国"也不一样。按字符数切，短行会浪费空间，长行会溢出面板。

边界情况：

- 单个字本身就比 `max_width` 宽：`current` 是空的，条件 `current and ...` 为假，这个字仍然会被放进一行，结果略超宽。正常字号下不会发生。
- `text` 以 `\n` 结尾：`split` 会产生最后一个空串，于是多一个空行。本作的文本没有这种结尾。
- 复杂度是 O(行长²)（每次 `font.size` 都重新量整行）。对话正文每行几十字，可以接受；不要拿它去排几千字的长文。

### 4.3 第 69–84 行：半透明面板的正确画法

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

因为 `target`（屏幕）通常没有 per-pixel alpha。`pygame.draw` 遇到 alpha 分量时，要么忽略它画成不透明，要么写入一个不会被混合的 alpha 值。你不会得到"透出背后地图"的效果。

**关键点**：透明度是在"离屏 Surface 的像素"上，混合发生在最后 `blit` 的那一刻。面板内部的文字是在面板画完之后、直接画到 `target` 上的（第 247 行起），所以文字不透明、清晰。

`alpha` 的四个使用值：对话框 236（默认）、HUD 214、交互提示 226、历史面板 246。越大越不透明。

### 4.4 第 87–107 行：键帽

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

- `active=True`：金色底 + 深色字，用于"按 E 交谈"和选项 1/2/3。
- `active=False`：深色底 + 浅色字，用于第 4 项"离开"。
- 文字用 `get_rect(center=rect.center)` 居中，不用手算偏移。
- 每调用一次都会 `load_font(14, True)`，但因为有缓存，实际上只是一次字典查找。

这个函数很小，却是"UI 一致性"的关键：所有按键提示长得一样，玩家不用重新学习。

### 4.5 第 110–125 行：`DialogueState` 的 8 个字段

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

`typing` 是一个派生属性，不存状态：`visible_chars < len(text)` 就说明还没打完。

边界：

- `text == ""` 时 `0 < 0` 为假，`typing` 是 `False`。但此时通常 `pending=True`，调用方会先判断 `pending`。
- `open` 直接把 `visible_chars` 设成 `len(greeting)`，所以招呼语永远不是"打字中"。

### 4.6 第 147–178 行：四个状态切换

```python
def open(self, npc: NPC, greeting: str) -> None:
    self.visible = True
    # 招呼语直接显示完，不搞打字机：玩家刚走过来，应该马上能选话题。
    self.state = DialogueState(
        npc=npc,
        text=greeting,
        elapsed=0.0,
        visible_chars=len(greeting),
    )
```

**招呼语不打字。** 玩家按 E 的目的是"我要说话"，如果还要等 1 秒看 NPC 慢慢说完"你来啦"，会很烦。直接把 `visible_chars` 拉满，选项立刻可用。

```python
def close(self) -> None:
    self.visible = False
    self.state = None
```

`state` 置 `None` 很重要。后台线程可能还在跑，等它回来时 `World._drain_replies` 会看到 `state is None` 并丢弃结果（`world.py:208-211`），不会把回复贴到一个已经关掉的框上。

```python
def set_pending(self, player_text: str) -> None:
    if self.state is None:
        return
    self.state.player_echo = player_text
    self.state.text = ""
    self.state.pending = True
    self.state.elapsed = 0.0
    self.state.visible_chars = 0
```

进入等待：记住玩家说了什么（回声），清空 NPC 正文，`pending=True`。此时 `draw` 会画"正在想…"，`handle_key` 只允许 Esc。

注意它**没有清 `via_api/reason`**。上一轮的"DeepSeek/本地模板"徽章会短暂保留，但 `pending` 分支会覆盖徽章文字为"思考中…"，所以看不出来。等 `set_reply` 写入新值就彻底更新了。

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

### 4.7 第 184–193 行：打字机按时间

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

`CHARS_PER_SECOND = 40`（第 137 行）。一秒 40 字，60 FPS 下每帧约 0.67 个字，所以实际是"每 1~2 帧多显示一个字"。

`min(len(text), ...)` 防止超出；`int(...)` 向下取整，所以 `elapsed=0.01` 时还是 0 个字。

**`pending` 时不推进**：正文是空的，推进也没意义；而且等待时间可能好几秒，不应该算进打字进度。

`draw` 里"思考中"的三个点用的是 `pygame.time.get_ticks()`（第 288 行），不是 `elapsed`。所以即使 `update` 在 pending 时早退，点仍然会动——这是故意的。

### 4.8 第 195–221 行：按键协议

```python
def handle_key(self, key: int) -> tuple[str, int] | None:
    """返回 ("choice", 序号) 或 ("close", 0)。没有动作时返回 None。"""
    if self.state is None:
        return None

    # 等待网络时不允许选项，但允许 Esc 关闭（线程会在后台结束）。
    if self.state.pending:
        if key == pygame.K_ESCAPE:
            return ("close", 0)
        return None

    # 打字过程中按数字：先把整句显示完，避免玩家没看清就选。
    if self.state.typing and key in (
        pygame.K_1, pygame.K_2, pygame.K_3, pygame.K_4
    ):
        self.state.visible_chars = len(self.state.text)
        return None

    if key == pygame.K_ESCAPE:
        return ("close", 0)

    if key in (pygame.K_1, pygame.K_2, pygame.K_3, pygame.K_4):
        index = key - pygame.K_1
        if index == 3:
            return ("close", 0)
        return ("choice", index)
    return None
```

优先级从高到低：

1. **没打开** → 不管。
2. **等待中** → 只认 Esc；数字键被吞掉，防止连点发多个请求。
3. **打字中 + 数字键** → 把整句显示完，返回 `None`。**第一次按只是"跳过动画"，不会选中。** 玩家需要再按一次才真正选择。这是有意的防误触。
4. **Esc** → 关闭（打字中也能直接关）。
5. **数字键** → `index = key - pygame.K_1`。`K_1` 的键值是 49，`K_4` 是 52，所以 `index` 是 0..3。
6. `index == 3` → `("close", 0)`；否则 `("choice", index)`。

`pygame.K_1` 是主键盘上排的数字，不是小键盘。小键盘的 `K_KP1` 不在判断里——这是本作没处理的输入细节。

`World.handle_event` 收到元组后：

```python
if kind == "close":
    self.dialogue_box.close()
elif kind == "choice" and 0 <= index < len(PLAYER_LINES):
    self._start_reply(index)
```

### 4.9 第 227–335 行：对话框的布局

先看骨架（640 高的窗口）：

```
panel_rect = (30, 314, 900, 300)          # y = 640-326
┌──────────────────────────────────────────────────────────┐ y=314
│ ┌──────┐  名字 (24px)                    [DeepSeek]      │
│ │ 头像 │  住处 · 某某的地盘                              │
│ │86×86 │                                                │
│ └──────┘  玩家回声（金色，15px）                          │
│           正文（18px，逐字出现）                          │
│                                                          │
│ [1] 今天过得怎么样？          [3] 这小镇有什么新鲜事吗？  │
│ [2] 你最近在忙什么？          [4] 我先走了，回见。        │
└──────────────────────────────────────────────────────────┘ y=614
```

**面板**（232–233 行）：左右各留 30，底部留 26，高度 300。为什么是 `SCREEN_HEIGHT - 326` 而不是 `- 300`？因为要给底部留 26 像素空隙。

**头像**（236–242 行）：

```python
portrait_rect = pygame.Rect(panel_rect.x + 18, panel_rect.y + 18, 86, 86)
...
portrait = state.npc.frames["down"][0].subsurface((0, 0, 32, 40))
portrait = pygame.transform.scale(portrait, (64, 80))
target.blit(portrait, (portrait_rect.x + 11, portrait_rect.y + 3))
```

`frames["down"][0]` 是 32×48 的站立帧。`subsurface((0, 0, 32, 40))` 只取上半部分 40 像素——**切掉脚**，因为头像框里只需要头肩。然后放大 2 倍到 64×80，放进 86×86 的框里（左右各 11、上 3、下 3）。

为什么用 40 而不是 48？48 全放进去会把鞋也带上，头会显得很小。40 大约切到腰。

**名字 / 住处 / 徽章**（245–266 行）：

- 名字 24px 粗体，位于头像右侧。
- 住处 15px 灰色：`f"{home_name} · {name}的地盘"`。
- 徽章右对齐：`DeepSeek`（绿）/ `本地模板`（灰）/ `思考中…`（金）。

徽章的 `topleft` 用 `panel_rect.right - badge_rect.width - 22` 算，所以文字多长都能贴右边。

**正文**（269–295 行）：

```python
body_font = load_font(18)
body_top = panel_rect.y + 78
body_left = panel_rect.x + 120
body_width = panel_rect.width - 150
```

正文从 `x = 30+120 = 150` 开始，避开头像；宽度 750，右边留 120。行高 23。

玩家回声用 15px 金色，行高 20，说完加 4 像素空隙：

```python
if state.player_echo:
    echo = f"你：{state.player_echo}"
    ...
```

等待时画"（某某正在想…）"，点的数量按 `get_ticks()/350 % 3` 在 1~3 之间循环（282 行）。每秒换约 2.86 次。

正常时：

```python
shown = state.text[: state.visible_chars]
for line in wrap_text(body_font, shown, body_width):
    target.blit(body_font.render(line, True, COLOR_UI_TEXT), (body_left, body_top))
    body_top += 23
```

**只对已经显示的前缀做换行**，所以文字是一个字一个字"长"出来的。因为 `wrap_text` 是贪心的，前缀变长不会让前面的断行位置回退，视觉稳定。

**选项**（297–317 行）：

```python
option_top = panel_rect.bottom - 82
...
for index, (key_label, text) in enumerate(DIALOGUE_OPTIONS):
    col = index % 2
    row = index // 2
    x = panel_rect.x + 22 + col * (panel_rect.width // 2 - 10)
    y = option_top + row * 31
    draw_keycap(target, x, y, key_label, active=index < 3)
    target.blit(option_font.render(text, True, COLOR_UI_TEXT), (x + 32, y + 2))
```

两列两行：`index % 2` 决定左右，`index // 2` 决定上下。列间距是 `900//2 - 10 = 440`。所以 1/2 在左列，3/4 在右列。

选项只在"不在等待、也不在打字"时出现；否则显示一行提示（300–305 行）。

**底部原因**（319–335 行）：只在有 `reason` 且不在等待时显示，位置在面板右侧 `panel.right - 330`。映射：

| `reason` | 显示 |
| --- | --- |
| `api` | 本次真实调用了 DeepSeek（绿色） |
| `min-interval` | 10 分钟冷却中，本次用本地模板 |
| `no-api-key` | 没有 API Key，本次用本地模板 |
| `offline-forced` | 已强制离线，本次用本地模板 |
| 其他（如 `api-error:...`） | API 请求失败，已自动降级为本地模板 |

这是给学习/排查用的：玩家能一眼看出这次到底花没花钱。

### 4.10 第 338–417 行：HUD 的三块

```python
title_rect = pygame.Rect(18, 16, 250, 66)          # 左上
status_rect = pygame.Rect(SCREEN_WIDTH - 300, 16, 282, 66)  # 右上
hint_rect = pygame.Rect(18, SCREEN_HEIGHT - 44, 540, 30)    # 左下
```

- **左上**：镇名"渔夫小镇"（26px 粗体）+ 当前地点（15px 金色）。地点由 `World._location_name()` 根据玩家坐标算出来（`world.py:315`）。
- **右上**：`engine.status_text`（在线/离线）+ `最近：{_reason_label(engine.last_reason)}`。状态颜色由 `engine.api_enabled` 决定。
- **左下**：操作提示。只在对话框关闭时画（`if not dialogue_visible`），否则会被对话框盖住/显得拥挤。
- **靠近 NPC**：底部中间浮一个"按 E 和 某某 交谈"的面板，宽度按文字宽度算（`+90` 给键帽和边距），自动居中。同样只在对话框关闭时出现。

HUD 不接收 `dt`，也不保存游戏状态。它的 `draw` 是一组纯查询 + 绘制：给什么画什么。

### 4.11 第 420–510 行：历史记录的遮罩与分页

```python
if not self.visible:
    return

veil = pygame.Surface((SCREEN_WIDTH, SCREEN_HEIGHT), pygame.SRCALPHA)
veil.fill((6, 10, 18, 190))
target.blit(veil, (0, 0))
```

先铺一层深色半透明遮罩，把游戏画面压暗，突出面板。**这也是"必须先建 SRCALPHA Surface"的另一个例子**：`fill` 到带 alpha 的 Surface 上，再 `blit`，才能混合。

面板是 `Rect(90, 60, 780, 520)`，四周各留 60/90。

分页核心：

```python
PAGE_SIZE = 5
...
# offset 是从末尾往回数多少条；负数保护一下。
end = max(0, len(events) - self.offset)
start = max(0, end - self.PAGE_SIZE)
visible = events[start:end]
self.offset = min(self.offset, max(0, len(events) - 1))
```

`events` 是 `engine.recent(40)` 的副本，按时间从旧到新。`offset` 的语义是"从最新一条往回跳过多少条"：

| `len=20, offset` | `end` | `start` | 显示 |
| --- | --- | --- | --- |
| 0 | 20 | 15 | 第 16–20 条（最新一页） |
| 1 | 19 | 14 | 第 15–19 条 |
| 5 | 15 | 10 | 第 11–15 条 |
| 15 | 5 | 0 | 第 1–5 条（最旧一页） |

所以 `offset` 越大，看的内容越旧。`end` 是"这一页的右端点（不含）"，`start` 往左数 5 条。

**越界保护**：`max(0, ...)` 防止 `offset > len` 时出现负索引；算完后再把 `offset` 钳到 `len-1`，防止一直按 ↓ 无限增大。

但顺序有个小问题：钳制发生在 `end/start` 计算**之后**。如果 `offset` 因为同一帧内连按多次 ↓（或外部代码直接赋值）而大于 `len(events)`，这一帧会算出 `end=0, start=0`，画出空列表和"显示 1-0 / 共 N 条"，下一帧才恢复。正常手速很难触发，但按键事件在 `World` 里是逐帧批处理的，理论上按得够快就能撞上。

**条目绘制**（482–501 行）：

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

- 说话人"你"用金色，NPC 用普通文字色。
- 每条正文最多显示 3 行（`[:3]`），超出的截断，避免一条长回复把整页挤爆。
- 每条之后加 8 像素空隙。

> **布局边界**：`PAGE_SIZE=5`、每条最多 3 行时，5 条大约需要 `5 × (22 + 3×22 + 8) = 480` 像素；而面板从 `y=126` 到 footer 之前只有约 `550-126=424` 像素。如果 5 条回复都很长，最后一条会压到下方的"显示 x-y / 共 N 条"上。这是分页常数和行数上限没有联动的结果。

### 4.12 第 513–532 行：两个小翻译器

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

`api-error: timeout` 这类带后缀的原因用 `startswith` 统一处理；未知原因原样显示。`engine.last_reason` 初始是 `"idle"`（`dialogue_engine.py:124`），所以刚进游戏右上角显示"最近：还没有对话"。

### 4.13 四个常见坑

> **常见坑 1：每帧 `load_font` 却以为它很便宜。**
> 本作有 `_FONT_CACHE`（`settings.py:112`），所以 `load_font(18)` 只是查字典。如果你绕过 `load_font`，直接 `pygame.font.Font("C:/Windows/Fonts/msyh.ttc", 18)`，每帧都会重新解析字体文件，60 FPS 下会明显卡顿。**缓存不是可选项，是这类 UI 的生命线。**

> **常见坑 2：把带 alpha 的颜色直接画到主屏。**
> `pygame.draw.rect(screen, (24, 30, 44, 180), rect)` 不会得到半透明面板。必须先 `Surface(..., SRCALPHA)`，画完再 `blit`。`draw_panel` 和 `HistoryOverlay` 的 `veil` 都是这个套路。

> **常见坑 3：长文本直接 `render`，不换行。**
> `font.render(long_text)` 会返回一张很宽的 Surface，超出面板也不会自动折行，直接盖到屏幕外。所有正文都必须先过 `wrap_text`，并且用 `max_width` 限制在面板内。本作的历史记录还额外用 `[:3]` 限制行数。

> **常见坑 4：把 `offset` 的方向理解反。**
> `offset=0` 是**最新**一页，不是第一页。按 ↓ 让 `offset += 1`，看到的是更旧的内容。第一次读代码很容易以为 `offset` 是"从开头跳过多少条"，从而写出 `end = offset + PAGE_SIZE` 这种完全相反的逻辑。

---

## 5. 关键函数逐个拆

### `wrap_text(font, text, max_width) -> list[str]`

- **参数**：任意 `pygame.font.Font`、可能含 `\n` 的字符串、像素宽度上限。
- **返回**：行列表；空段会产生空字符串（用于空行）。
- **副作用**：无。
- **边界**：单字超宽仍会放入；O(行长²)；不处理英文单词整体换行（会把单词拆开）。
- **调用处**：对话框正文/回声、历史记录正文。

### `draw_panel(target, rect, *, color, alpha, border, radius)`

- **参数**：目标 Surface、面板矩形、填充色、透明度、边框色、圆角。
- **副作用**：在 `target` 的 `rect.topleft` 处贴一张离屏图。
- **边界**：`rect` 尺寸必须为正；`alpha` 取 0–255。
- **不负责**：面板内的文字/头像，调用者自己往上画。

### `draw_keycap(target, x, y, label, *, size, active)`

- **参数**：左上角、标签（通常是 `"E"` 或 `"1"`）、边长、是否高亮。
- **副作用**：矩形 + 边框 + 居中文字。
- **边界**：`label` 过长会超出键帽，但本作只传单字符。
- **隐藏成本**：每次调用 `load_font`（已缓存）。

### `DialogueState`

- **构造**：必须给 `npc`，其余有默认值。
- **派生属性** `typing`：`visible_chars < len(text)`。
- **注意**：它是 dataclass，`==` 比较所有字段；本作没有拿它做相等判断。

### `DialogueBox.open(npc, greeting)`

- **副作用**：`visible=True`，新建 `state`，`visible_chars` 拉满。
- **边界**：重复调用会丢掉旧 `state`（旧的后台回复会被丢弃）。

### `DialogueBox.close()`

- **副作用**：`visible=False`，`state=None`。
- **边界**：关闭后 `update/handle_key` 都安全地什么都不做。

### `DialogueBox.set_pending(player_text)`

- **副作用**：写回声、清正文、`pending=True`、重置计时。
- **边界**：`state is None` 时直接返回（防御后台线程与关闭的竞态）。

### `DialogueBox.set_reply(text, *, via_api, reason)`

- **副作用**：写正文、`pending=False`、重置 `elapsed/visible_chars`、记录来源。
- **边界**：同上；不检查 `text` 是否为空，空回复会显示空白。

### `DialogueBox.update(dt)`

- **副作用**：累加 `elapsed`，更新 `visible_chars`。
- **边界**：`state is None` 或 `pending` 时不动；`dt` 为 0 时不动。
- **不负责**：重绘、网络。

### `DialogueBox.handle_key(key) -> tuple[str, int] | None`

- **参数**：`pygame.K_*` 键值。
- **返回**：`("choice", 0..2)` / `("close", 0)` / `None`。
- **副作用**：打字中按数字会把 `visible_chars` 拉满。
- **边界**：等待中只认 Esc；不处理小键盘；不处理字母键。

### `DialogueBox.draw(target)`

- **副作用**：画面板、头像、名字、住处、徽章、回声、正文/思考、选项/提示、原因。
- **边界**：`not visible` 或 `state is None` 时直接返回。
- **注意**：所有坐标都是硬编码相对面板的偏移，改面板尺寸要一起改。

### `HUD.draw(target, *, engine, location, near_npc, dialogue_visible)`

- **参数**：引擎只读三个属性；`location` 字符串；最近 NPC；对话框是否打开。
- **副作用**：画四块（两个常驻面板 + 底部提示 + 靠近提示）。
- **边界**：`near_npc is None` 或对话打开时，不画提示。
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
- **边界**：空列表显示提示并提前返回；`offset` 钳制在计算之后（见 4.11）。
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
| 我依赖 | `settings.py` | 6 个 UI 颜色、`SCREEN_WIDTH/HEIGHT`、`load_font` |
| 我依赖 | `game/sprites.py` | 只 import `NPC` 做类型标注；运行时读 `npc.name/home_name/frames` |
| 我被调用 | `game/world.py:76-78` | 创建三个 UI 对象 |
| 我被调用 | `game/world.py:105-119` | 键盘事件 |
| 我被调用 | `game/world.py:194-195` | 每帧 `dialogue_box.update(dt)` |
| 我被调用 | `game/world.py:272-280` | 绘制顺序：HUD → 对话框 → 历史 |
| 我读取 | `dialogue_engine.py` | `status_text / api_enabled / last_reason / recent(40)` |
| 我约定 | `world.py:37-41` | `PLAYER_LINES` 与选项前 3 项一一对应 |

**协议契约**：

1. `handle_key` 返回元组，不产生副作用；副作用由 `World` 执行。
2. 第 4 个选项永远返回 `close`，永远不进入 `PLAYER_LINES`。
3. `text` 为空时 `typing=False`；调用方必须先判断 `pending`。
4. 历史事件是 `dict`，至少含 `speaker`、`time`、`text` 三个键（缺失时有默认值）。

---

## 7. 怎么调试

| 想看什么 | 怎么做 |
| --- | --- |
| 对话框长什么样 | `python main.py --screenshot shot.png --dialogue`（`main.py` 的截图分支） |
| 打字到哪了 | 临时打印 `state.visible_chars, len(state.text), state.pending` |
| 换行对不对 | 直接调 `wrap_text(load_font(18), "很长的一句话...", 750)`，打印每行和 `font.size(line)` |
| 面板太透/太实 | 改 `draw_panel` 的 `alpha`，或调用处的 `alpha=214/226/246` |
| 选项索引错位 | 在 `World._start_reply` 打印 `option_index` 和 `PLAYER_LINES[option_index]` |
| 历史 offset 怪 | 打印 `len(events), offset, start, end`，对照 4.11 的表 |
| 中文字体没生效 | 看 `settings._FONT_CANDIDATES` 里第一个存在的文件；Linux 上可能落到 `SysFont` |

一个很有用的临时改法：把 `draw_panel` 的 `alpha` 临时设成 255，如果面板仍然不显示，问题就不在透明混合，而在坐标或绘制顺序。

---

## 8. 动手改一改

### 练习 1（简单）：调打字速度和选项文案

把 `DialogueBox.CHARS_PER_SECOND` 从 40 改成 80，回复会"唰"地出现；改成 10，会慢到想按数字跳过。

然后改第 1 个选项的文案，例如：

```python
DIALOGUE_OPTIONS = (
    ("1", "今天钓到鱼了吗？"),
    ...
)
```

**注意**：只改 UI 文案不会改送进引擎的台词，因为引擎读的是 `world.PLAYER_LINES[0]`。要两边一起改，还得保证第 4 项仍然是 `("4", "我先走了，回见。")`，否则"离开"会变成一次真实请求。这个练习的目的就是让你亲手碰到这个耦合。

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

先想清楚 PageUp 应该是"更旧"还是"更新"（按现在的 offset 语义，`+PAGE_SIZE` 是更旧）。再在标题右侧的提示里加上"PgUp/PgDn 翻页"。

### 练习 3（进阶）：统一选项数据源

把"显示文案"和"送进引擎的台词"合并成一份数据，用 `None` 表示"只关闭"：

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

`World._start_reply` 改成从 `option_line(index)` 取台词，并删掉 `PLAYER_LINES`（或让它由 `ui` 派生）。最后检查：

- `draw` 里 `active=index < 3` 要改成 `active=option_line(index) is not None`；
- 测试里有没有直接 import `PLAYER_LINES`；
- 加第 5 个问题时，`handle_key` 的键范围是否还写死 `K_4`。

这个改动会同时碰 `ui.py`、`world.py`，是理解"UI 与业务边界"的好练习。

---

## 9. 自测题

**Q1.** 为什么 `wrap_text` 不能直接用 `textwrap.wrap(text, width=30)`？

<details>
<summary>答案</summary>

`textwrap` 按字符数/空格断行，不知道字体和像素宽度。中文没有空格，整句会被当成一个长单词；全角/半角字符宽度不同，按固定字符数切会溢出或浪费空间。`wrap_text` 用 `font.size` 逐字测量真实宽度。

</details>

**Q2.** 对话框有 4 个选项，按 4 之后发生了什么？`PLAYER_LINES` 会越界吗？

<details>
<summary>答案</summary>

`handle_key` 算出 `index=3`，直接返回 `("close", 0)`，不返回 `choice`。`World` 收到 `close` 只调用 `dialogue_box.close()`，不会访问 `PLAYER_LINES`。即使错误地返回 `choice 3`，`World` 的 `0 <= index < len(PLAYER_LINES)`（3 < 3 为假）也会拦住。

</details>

**Q3.** 为什么半透明面板要先建 `SRCALPHA` Surface？直接在主屏上画带 alpha 的矩形会怎样？

<details>
<summary>答案</summary>

主屏幕通常没有 per-pixel alpha，`pygame.draw` 的 alpha 分量不会被正确混合，结果是实色块或颜色异常。离屏 `SRCALPHA` Surface 的每个像素带 alpha，最后 `blit` 时才和背后的地图混合，得到真正的半透明。

</details>

**Q4.** `elapsed=0.10`、`CHARS_PER_SECOND=40` 时显示几个字？为什么不是 4 个？

<details>
<summary>答案</summary>

`int(0.10 * 40) = int(4.0) = 4`，正好 4 个。如果是 `elapsed=0.099`，`int(3.96)=3`。向下取整保证"时间没到就不提前显示"。打字机按时间算，所以 30/144 FPS 都是每秒 40 字。

</details>

**Q5.** 历史记录 `len(events)=12`、`offset=3`，显示哪几条？再按一次 ↓ 呢？

<details>
<summary>答案</summary>

`end = 12-3 = 9`，`start = 9-5 = 4`，显示索引 4..8（第 5–9 条，从 0 开始数）。再按 ↓，`offset=4`，`end=8, start=3`，显示第 4–8 条，内容更旧。`offset` 越大越接近历史开头。

</details>

---

## 10. 一页速查

```text
UI = 手写三块：HUD / DialogueBox / HistoryOverlay

中文换行：
  wrap_text(font, text, max_width)
  按 \n 分段 → 逐字累加 → font.size 超宽就收行
  不能用 textwrap（按字符数，不知道像素宽度）

半透明：
  Surface(size, SRCALPHA) → draw → blit
  直接往主屏画 alpha 不生效

选项映射：
  按键 1/2/3 → ("choice", 0/1/2) → PLAYER_LINES[0/1/2]
  按键 4   → ("close", 0)        → 只关闭，不送引擎
  打字中按数字 → 先显示完整句，返回 None（要再按一次）

DialogueState：
  npc / text / player_echo / pending / reason / via_api / elapsed / visible_chars
  typing = visible_chars < len(text)

状态切换：
  open        招呼语直接显示完（visible_chars = len）
  set_pending 清正文、pending=True、记回声
  set_reply   pending=False、elapsed=0、从头打字
  update      40 字/秒，pending 时不推进

对话框布局（960×640）：
  panel (30, 314, 900, 300)
  头像 86×86，正文 x=150 宽 750，行高 23
  选项两列：1/2 左，3/4 右；第 4 个不高亮
  原因在右下：api / min-interval / no-api-key / offline-forced

历史：
  PAGE_SIZE=5，offset=从末尾往回跳几条
  offset=0 最新；↓ 更旧；↑ 更新
  veil (6,10,18,190) 压暗全屏

HUD：
  左上镇名+地点，右上后端状态+最近原因
  底部操作提示（对话时隐藏），靠近 NPC 的 E 提示

记住：
  字体走 load_font（有缓存）
  长文本必须 wrap_text
  offset 从末尾数，不是从开头
```

上一篇：[`10-game-sprites.md`](10-game-sprites.md)——角色怎么移动、碰撞和绘制。
下一篇：[`12-game-world.md`](12-game-world.md)——把所有东西组装成一帧画面。
