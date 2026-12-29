# `tests/test_input.py`：给输入法开关和自由输入框做一次"体检"

> 文件位置：`tests/test_input.py` · 284 行 · 难度：★★☆☆☆
>
> 前置阅读：[`13-game-platform_input.md`](13-game-platform_input.md)（`_text_input_active`、`detach_ime`、`enable_ime`、`disable_ime`）和 [`11-game-ui.md`](11-game-ui.md)（`DialogueBox` 的输入框状态）。如果还没读，至少先记住：`platform_input` 只有一个布尔状态，`True` 表示"输入框打开，允许打字"。
>
> 读完后你应该能回答：
> - 为什么这里不测试 Win32 API 是否真的生效？
> - `InputSwitchTests` 的四个用例分别防的是哪两种"相反的问题"？
> - `DialogueInputTests` 为什么不用真实窗口也能测出输入框的收字、提交、取消和长度限制？
> - 为什么 `tearDown` 必须调用 `disable_ime()`？
> - `TEXTEDITING` 拼写期间，为什么 `Backspace` / `Enter` 不能直接删字或发送？
> - 没有真实素材/显示器时，怎么验证四位居民的大立绘都能加载并画出来？缺图为什么不会让对话框崩？
> - `limit_text_lines()` 的省略号截断是怎么测的？它和 `wrap_text()` 的测试边界有什么不同？

---

## 0. 一句话定位

**这个文件有两组测试：前 4 个只检查 `platform_input` 的开关状态机（启动时关、打开输入框时开、输入中不许被焦点事件关掉、关闭时能关回去）；后 10 个用 dummy 驱动下的 `DialogueBox` / `World` 检查自由输入框的文字收集、拼写/退格/取消、80 字上限、四位居民立绘的加载与绘制、长文本省略号截断和事件路由。**

删掉它会怎样？游戏照样跑。但如果有人改了 `detach_ime()` 的守卫条件，玩家会遭遇两种完全相反、又都很难复现的 bug：平时 `WASD` 被输入法吃掉，或者想打字却打不出中文；如果输入框事件处理写错，则会出现"按下 Enter 没发出去""拼音还没选词就把半成品发送了""关闭输入框后输入法没摘掉"等问题。

---

## 1. 它在整个游戏里的位置

```
tests/test_input.py
  │
  ├─ 模块导入前：SDL_VIDEODRIVER=dummy
  ├─ import pygame
  ├─ from game import platform_input        ← 导入模块，不是导入变量
  ├─ from game.sprites import NPC
  ├─ from game.ui import DialogueBox, MAX_INPUT_CHARS
  ├─ from settings import SCREEN_HEIGHT, SCREEN_WIDTH
  │
  ├─ class InputSwitchTests（4 个用例：输入法开关状态机）
  │    ├─ setUpClass() → pygame.init() + set_mode((64, 64))
  │    ├─ tearDown() → platform_input.disable_ime()
  │    └─ test_*
  │         ├─ prepare_input() ──► disable_ime() ──► _text_input_active = False
  │         ├─ enable_ime() / disable_ime() ──► True / False
  │         ├─ detach_ime() ──► 若 active 为 True，直接 return False
  │         └─ place_ime_window(Rect) ──► 不抛异常即可
  │
  └─ class DialogueInputTests（10 个用例：自由输入框 + 立绘/截断）
       ├─ setUp()   → disable_ime() + 新建 DialogueBox 并 open(npc, greeting)
       ├─ tearDown()→ box.close() + disable_ime()
       ├─ 小工具    → _open_input() / _text(text) / _key(key)
       └─ test_*
            ├─ T 打开输入框、TEXTINPUT 累积文字、Enter 返回 ("say", text) 并关闭输入法
            ├─ Enter 也能打开输入框
            ├─ TEXTEDITING 拼写期间 Backspace/Enter 不误操作；Esc 先退出输入框
            ├─ 换行/空白过滤、80 字上限、空白不发送
            ├─ 超长输入截断后提交
            ├─ 打字机未完成时按 T 先补全，再按一次才打开输入框
            ├─ 长文本 + composition 时 draw() 不崩
            ├─ 四位居民立绘都能加载并画进对话框；缺图返回 None
            ├─ limit_text_lines() 超行截断并以省略号收尾
            └─ 真实 World 把 TEXTINPUT+Enter 路由到 _start_reply()
```

前一组被测对象是 `game/platform_input.py` 里的一个模块级布尔变量和几个函数；后一组被测对象是 `DialogueBox` 的事件状态机，以及 `World.handle_event` 的事件转发。两组都不需要真实 Windows 窗口。

---

## 2. 读之前必须懂的 5 个概念

### 2.1 状态机：只有两个状态

`platform_input` 的核心状态可以画成：

```text
                 enable_ime()
   [普通游玩] ───────────────────► [输入模式]
   active=False                    active=True
        ▲                              │
        │        disable_ime()         │
        └──────────────────────────────┘
```

在"输入模式"里，`detach_ime()` 必须是空操作；否则窗口一失焦再回来，输入法被摘掉，中文就打不出来了。

测试就是沿着这两条边来回走，检查每次转换后的状态。

### 2.2 模块级全局变量与测试隔离

`_text_input_active` 是模块级变量，整个进程只有一份。测试方法共享同一个 Python 进程，所以：

- 上一个测试如果把它设成 `True` 却没复位，下一个测试就会看到脏状态；
- 测试顺序一变，结果可能就变。

`tearDown` 里的 `disable_ime()` 就是"每个测试结束后把房间恢复原样"。

### 2.3 为什么导入模块而不是导入变量

测试里写的是：

```python
from game import platform_input

platform_input._text_input_active
```

而不是：

```python
from game.platform_input import _text_input_active
```

因为 `enable_ime()` / `disable_ime()` 里用的是 `global _text_input_active`，它们会**重新绑定模块里的名字**。如果你在导入时把布尔值复制到测试模块的局部名字，之后无论怎么开关，你手里的值永远是导入那一刻的旧值。**读全局状态要通过模块属性读。**

### 2.4 dummy 驱动与"能测到哪一层"

dummy 驱动能创建 display surface，能让 `pygame.key.start_text_input()` / `stop_text_input()` 正常调用，但**没有真实窗口句柄**。

所以：

- 能测：状态标志有没有正确翻转；
- 不能测：Windows 输入法是不是真的从窗口上摘下来了、候选框出现在哪。

这不是偷懒，而是**测试层次的取舍**。CI 上没有真实窗口，强行测 Win32 只会得到一堆环境相关的失败。

### 2.5 `tearDown` 与 `try/finally`

`unittest` 在**每个测试方法结束后**都会调用 `tearDown`，包括断言失败之后（只要 `setUp` 成功）。它适合做"全局复位"。

`try/finally` 则是测试方法内部的局部保护：无论中间的断言成功还是失败，`finally` 都会执行。两者不是替代关系：

- `tearDown` 保证测试类之间干净；
- `try/finally` 保证当前测试内部，失败时也不会把状态留给后面的代码。

---

## 3. 代码地图

| 行号 | 内容 | 一句话 |
| --- | --- | --- |
| 1–29 | 模块 docstring | 不测 Win32；列出三类契约（状态机、自由输入、立绘/截断）、两种相反 bug，以及 dummy 驱动教学注解 |
| 31–43 | 导入与环境变量 | dummy 驱动必须在 `import pygame` 之前设；导入 `DialogueBox` 等 |
| 46–81 | `InputSwitchTests` | 4 个输入法开关状态机用例 |
| 48–51 | `setUpClass` | 初始化 pygame，创建 64×64 display surface |
| 53–55 | `tearDown` | 每个测试后 `disable_ime()` 复位 |
| 57–59 | `test_prepare_input_disables_text_input` | 启动后必须处于"关闭输入法"状态 |
| 61–67 | `test_enable_then_disable` | 开 → 关，两次状态都要对 |
| 69–77 | `test_focus_event_does_not_detach_while_typing` | 输入中 `detach_ime()` 必须 no-op |
| 79–81 | `test_place_ime_window_accepts_rect` | 传 `Rect` 不抛异常 |
| 84–281 | `DialogueInputTests` | 10 个自由输入框/立绘/截断用例 |
| 87–91 | `setUpClass` | 若还没有 display surface 就补建一个 |
| 93–97 | `setUp` | 关闭输入法 + 新建 `DialogueBox` 并打开招呼 |
| 99–101 | `tearDown` | 关闭对话框 + 关闭输入法 |
| 103–112 | `_open_input` / `_text` / `_key` | 三个事件小工具：按 T、发 `TEXTINPUT`、发 `KEYDOWN` |
| 114–126 | `test_t_opens_input_and_enter_submits` | 打开输入框 → 输入文字 → Enter 提交 → 输入法关闭 |
| 128–132 | `test_enter_also_opens_input` | Enter 也能打开输入框 |
| 134–163 | `test_composition_backspace_and_escape_cancel` | 拼写/退格/Esc 取消与两级退出 |
| 165–177 | `test_input_length_newlines_and_empty_submit` | 空白不发送、过滤换行、80 字上限 |
| 179–184 | `test_input_truncates_at_limit_and_submits` | 截断到 80 字后提交 |
| 186–195 | `test_typing_animation_completes_before_opening_input` | 打字机未完成时先补全 |
| 197–202 | `test_draw_input_box_with_composition_and_long_text` | 长文本 + 拼写绘制冒烟 |
| 204–249 | `test_portrait_assets_load_and_draw_for_all_npcs` | 四位居民立绘存在、够高、能画进对话框；缺图 id 返回 `None` |
| 251–263 | `test_limit_text_lines_truncates_with_ellipsis` | 80 字回声限 2 行并以 `…` 结尾 |
| 265–280 | `test_world_routes_free_text_to_reply_handler` | World 事件接线：把自由文本路由到 `_start_reply` |
| 283–284 | `unittest.main()` | 允许直接运行 |

---

## 4. 逐段讲解

### 4.1 第 1–29 行：先说"不测什么"，比说"测什么"更重要

```python
"""输入法开关与对话框自由输入测试。

这里不测试 Windows API 有没有真的生效（那需要真实窗口，CI 上跑不了），
只测试下面三类契约：

1. 输入法开关的状态机是对的：
   - 游戏启动后处于"关闭输入法"状态；
   - 打开输入框时 enable_ime() 会把状态切成"允许输入"；
   - 这期间窗口重新获得焦点，不应该又把输入法摘掉；
   - 关闭输入框后 disable_ime() 恢复"关闭输入法"。
2. 对话框在 dummy 驱动下能正确收集文字、处理拼写/退格/取消和长度限制，
   并把提交的文字经 World.handle_event 路由到回复逻辑。
3. 四位居民的大立绘素材真实存在、能被 load_portrait() 加载并画进对话框；
   缺图时返回 None（触发像素头像回退），且 limit_text_lines() 会按行数截断
   并用省略号收尾。

状态机错了，玩家就会遇到两种相反的问题：
  * 平时按 WASD 被输入法吃掉（该关的时候没关）；
  * 想打字却打不出来（该开的时候没开）。

教学注解：为什么一开始就设 SDL_VIDEODRIVER=dummy？
------------------------------------------------
测试机可能没有显示器（CI / 远程终端）。在 import pygame 之前把视频驱动设为
dummy，pygame 就会用"内存里的假屏幕"初始化：字体、Surface、convert_alpha()
都能工作，但不会弹窗口。注意这个环境变量必须在 import pygame 之前设置；
另外 `load_portrait()` 里的 `convert_alpha()` 要求已经有一个 display surface，
所以两个测试类的 `setUpClass` 都会确保创建好 64x64 的显示 Surface：
第一个类总是创建，第二个类只在 `get_surface()` 为 None 时补建。
"""
```

这段 docstring 做了四件事：

1. **划清边界**：不测 Win32，只测 dummy 驱动下能测到的状态机、对话框和立绘/截断逻辑；
2. **列出三组契约**：第 1 条对应 `InputSwitchTests` 的四个测试，第 2 条对应 `DialogueInputTests` 中自由输入与事件路由的八个测试，第 3 条对应新增的立绘加载和省略号截断两个测试；
3. **说明业务后果**：两种相反的输入法 bug；
4. **补充 dummy 驱动的教学注解**：解释为什么 `SDL_VIDEODRIVER=dummy` 必须抢在 `import pygame` 之前设置，以及为什么两个测试类的 `setUpClass` 都要确保有 display surface（`convert_alpha()` 需要它）。

最后一点尤其值得学。测试文件开头写"如果这里坏了，玩家会遇到什么"，比写"这是 InputSwitchTests 类"有用得多。

### 4.2 第 31–43 行：dummy 驱动与模块导入

```python
from __future__ import annotations

import os
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame

from game import platform_input
from game.sprites import NPC
from game.ui import DialogueBox, MAX_INPUT_CHARS
from settings import SCREEN_HEIGHT, SCREEN_WIDTH
```

和地图测试一样，`SDL_VIDEODRIVER` 必须在 `import pygame` 之前设。这里用 `setdefault`，尊重开发者自己指定的驱动。

`from game import platform_input` 导入的是模块对象，所以后面可以：

```python
platform_input._text_input_active
platform_input.prepare_input()
```

如果写成 `from game.platform_input import prepare_input`，函数本身也能用，但读全局状态就没那么直观了。**测全局状态时，持有模块比持有函数名更稳。**

### 4.3 第 46–51 行：为什么测试也要 `set_mode`

```python
class InputSwitchTests(unittest.TestCase):
    # setUpClass 每个测试类执行一次；显示 Surface 必须先于输入法辅助函数创建。
    @classmethod
    def setUpClass(cls) -> None:
        pygame.init()
        pygame.display.set_mode((64, 64))
```

源码第 47 行的教学注释点出了关键顺序：显示 Surface 必须先于输入法辅助函数创建。

`pygame.key.start_text_input()` / `stop_text_input()` 属于 SDL 的键盘/文本输入子系统。没有初始化视频子系统时，它们可能报错或行为未定义。`set_mode` 创建一个最小 display surface，让这些调用有合法的上下文。

后面 `DialogueInputTests` 还要调用 `load_portrait()`，里面的 `convert_alpha()` 要求已经存在 display surface；所以它的 `setUpClass` 会先检查 `pygame.display.get_surface() is None`，只有为 `None` 时才补建一个 64×64 的显示 Surface（`tests/test_input.py:87-91`），保证单独运行这个测试类时也不会报错。两处都不需要真实窗口——dummy 驱动提供的是内存里的假屏幕。

### 4.4 第 53–55 行：`tearDown` 是全局复位的保险

```python
def tearDown(self) -> None:
    # 每个测试结束后都回到"关闭输入法"，避免影响其他测试。
    platform_input.disable_ime()
```

为什么必须复位？

- `_text_input_active` 是模块级变量，测试之间共享；
- 如果某个测试把状态设成 `True`，然后断言失败、没走到最后的 `disable_ime()`，下一个测试就会在"输入模式"下开始；
- 下一个测试可能因此看到 `detach_ime()` 返回 `False`，或者 `enable_ime()` 的行为不符合预期。

`tearDown` 在断言失败后仍会执行（只要 `setUp` 没失败），所以它是最可靠的复位点。

注意 `disable_ime()` 在 dummy 驱动下会：

1. 把 `_text_input_active` 设为 `False`；
2. 调 `stop_text_input()`；
3. 调 `detach_ime()`，因为没有真实 HWND，返回 `False`。

返回值被忽略，因为这里只关心状态复位。

### 4.5 第 57–59 行：启动后必须是"关闭输入法"

```python
def test_prepare_input_disables_text_input(self) -> None:
    platform_input.prepare_input()
    self.assertFalse(platform_input._text_input_active)
```

`prepare_input()` 就是 `disable_ime()`，所以断言 `False`。

这个测试防的是：**启动时忘了关文本输入，玩家一按 `WASD` 就被输入法吃掉。**

但要诚实地说，它有一个弱点：测试开始时 `_text_input_active` 本来就是 `False`（默认值 + `tearDown` 复位），所以即使 `prepare_input()` 什么都不做，这个测试也会通过。它只能抓住"`prepare_input()` 反而把状态设成 `True`"这种极端错误。

更有意义的写法是先 `enable_ime()`，确认 `True`，再 `prepare_input()`，确认 `False`。这样才真正验证了"关"的动作。后面的练习 1 会让你改。

### 4.6 第 61–67 行：开和关两个方向都要测

```python
def test_enable_then_disable(self) -> None:
    platform_input.disable_ime()
    platform_input.enable_ime()
    self.assertTrue(platform_input._text_input_active)

    platform_input.disable_ime()
    self.assertFalse(platform_input._text_input_active)
```

开头先 `disable_ime()`，是为了**不依赖上一个测试留下的状态**。这叫"测试自己准备前提"，比依赖执行顺序稳。

然后走一个完整来回：

```text
disable → False
enable  → True
disable → False
```

它防的回归：

- `enable_ime()` 忘了设 `True`：后面窗口失焦时 `detach_ime()` 会把输入法摘掉，玩家打不了中文；
- `disable_ime()` 忘了设 `False`：`detach_ime()` 会一直 no-op，平时 `WASD` 又被吃。

**两个方向都要断言，只测一边会漏掉另一半。**

### 4.7 第 69–77 行：输入中，焦点事件不许摘输入法

```python
def test_focus_event_does_not_detach_while_typing(self) -> None:
    platform_input.enable_ime()
    try:
        # 正在输入时，焦点事件里调 detach_ime() 必须什么都不做，
        # 否则输入法被摘掉，玩家就打不出中文了。
        self.assertFalse(platform_input.detach_ime())
        self.assertTrue(platform_input._text_input_active)
    finally:
        platform_input.disable_ime()
```

这是全篇最重要的用例。它模拟的是这个场景：

1. 玩家打开输入框，`enable_ime()`，状态 `True`；
2. 玩家 Alt+Tab 切出去查了个东西，再切回来；
3. `main.py` 收到 `WINDOWFOCUSGAINED`，无脑调用 `detach_ime()`；
4. 如果 `detach_ime()` 不检查 `_text_input_active`，输入法就被摘了；
5. 玩家回到输入框，发现中文打不出来。

断言有两层：

- `assertFalse(detach_ime())`：输入中调用必须返回 `False`（表示"没执行 Win32 摘除"）；
- `assertTrue(_text_input_active)`：状态不能被这次调用改掉。

`try/finally` 保证即使第一个断言失败，也会执行 `disable_ime()`，不让脏状态泄漏给后续断言或测试。

### 4.8 第 79–81 行：`place_ime_window` 只做冒烟测试

```python
def test_place_ime_window_accepts_rect(self) -> None:
    # 只是保证不会抛异常；dummy 驱动下候选框位置没有实际意义。
    platform_input.place_ime_window(pygame.Rect(10, 10, 200, 30))
```

`place_ime_window` 内部：

```python
try:
    pygame.key.set_text_input_rect(rect)
except Exception:
    pass
```

它把所有异常都吞掉了，所以这个测试**几乎不可能失败**：即使 `set_text_input_rect` 报错，也会被 `except` 吃掉。它真正验证的只有"函数存在、能接受一个 `Rect`、不会把异常漏出来"。

这是一个合理的冒烟测试，但不要高估它。想真正验证"矩形被传给了 SDL"，需要 mock：

```python
from unittest import mock

with mock.patch("pygame.key.set_text_input_rect") as set_rect:
    rect = pygame.Rect(10, 10, 200, 30)
    platform_input.place_ime_window(rect)
    set_rect.assert_called_once_with(rect)
```

后面的练习会让你写。

### 4.9 这些测试**没有**证明什么

| 没证明的事 | 需要怎么验证 |
| --- | --- |
| Windows 输入法真的从窗口上摘下来了 | 在真实 Windows 上跑游戏，用中文输入法按 `WASD` |
| `stop_text_input()` 真的阻止了候选框 | 真实窗口 + 真实输入法，观察候选框 |
| 候选框出现在输入框附近 | 真实输入框 + 真实输入法，肉眼确认；`SDL_IME_SHOW_UI=1` 也要先生效 |
| 真实输入法会把 `TEXTEDITING` / `TEXTINPUT` 按什么顺序发过来 | 真实 Windows 输入法手工打字、选词、按 Esc/回车 |
| 非 Windows 平台不崩 | 在 Mac/Linux 上跑，或至少跑这个测试文件 |

这不是测试的缺陷，而是**测试边界的诚实声明**。单元测试负责状态机和事件接线，手工验收负责平台行为。

### 4.10 第 84–112 行：`DialogueInputTests` 的夹具与小工具

```python
class DialogueInputTests(unittest.TestCase):
    """对话框自由输入：打开输入法、收集文字、提交和取消。"""

    @classmethod
    def setUpClass(cls) -> None:
        if pygame.display.get_surface() is None:
            pygame.init()
            pygame.display.set_mode((64, 64))

    def setUp(self) -> None:
        platform_input.disable_ime()
        self.box = DialogueBox()
        self.npc = NPC("chen", "陈海生", 0, 0, home_name="海生船屋")
        self.box.open(self.npc, "你好。")

    def tearDown(self) -> None:
        self.box.close()
        platform_input.disable_ime()

    def _open_input(self) -> None:
        self.box.handle_event(pygame.event.Event(pygame.KEYDOWN, {"key": pygame.K_t}))
        ...

    def _text(self, text: str) -> None:
        self.box.handle_event(pygame.event.Event(pygame.TEXTINPUT, {"text": text}))

    def _key(self, key: int):
        return self.box.handle_event(pygame.event.Event(pygame.KEYDOWN, {"key": key}))
```

几个细节：

- `setUpClass` 先检查 `get_surface()`，因为同一个文件里 `InputSwitchTests` 可能已经创建过 64×64 窗口；测试只要求有显示 Surface，不关心大小。
- `setUp` 每个测试都新建一个 `DialogueBox`，用最小 `NPC`（只需要 `frames["down"][0]` 等绘制字段）打开一句招呼。招呼语会直接显示完，所以测试一上来就处于"可变输入/可选话题"状态。
- `tearDown` 既关对话框又关输入法；即使某个测试失败，也不会把 `_text_input_active` 留成 `True`。
- `_open_input` 发送真实的 `KEYDOWN K_t`，而不是直接改 `state.input_active`，这样也在测 `handle_event → handle_key → open_input` 这条链。`_text` 发 `TEXTINPUT`，`_key` 发 `KEYDOWN` 并返回动作元组。

### 4.11 第 114–132 行：`T` / `Enter` 打开输入框，`Enter` 提交

```python
def test_t_opens_input_and_enter_submits(self) -> None:
    self._open_input()
    self.assertTrue(platform_input._text_input_active)

    self._text("今")
    self._text("天钓到了什么？")
    self.assertEqual(self.box.state.input_text, "今天钓到了什么？")

    action = self._key(pygame.K_RETURN)
    self.assertEqual(action, ("say", "今天钓到了什么？"))
    self.assertFalse(self.box.state.input_active)
    self.assertFalse(platform_input._text_input_active)

def test_enter_also_opens_input(self) -> None:
    self.box.handle_event(
        pygame.event.Event(pygame.KEYDOWN, {"key": pygame.K_RETURN})
    )
    self.assertTrue(self.box.state.input_active)
```

`test_t_opens_input_and_enter_submits` 同时验证三件事：`T` 打开输入框后 `enable_ime()` 生效；多次 `TEXTINPUT` 会拼成草稿；`Enter` 返回 `("say", text)` 并且 `_end_input()` 调用了 `disable_ime()`。`test_enter_also_opens_input` 补测另一个入口键：普通 `Enter` 也能打开输入框。

注意 `K_t` 和 `K_RETURN` 在输入框打开后的行为不同：`K_t` 是字母键，在输入模式下不应该再被当成"打开输入框"或任何选项；`K_RETURN` 在 `composition` 为空时才提交。

### 4.12 第 134–163 行：拼写、退格、Esc 的三层优先级

```python
def test_composition_backspace_and_escape_cancel(self) -> None:
    self._open_input()
    self._text("hello")
    self.box.handle_event(
        pygame.event.Event(pygame.TEXTEDITING, {"text": "ni", "start": 0, "length": 2})
    )
    self.assertEqual(self.box.state.composition, "ni")

    # 拼写中：Backspace/Enter 交给输入法，不删已上屏文字，也不发送。
    self.assertIsNone(self._key(pygame.K_BACKSPACE))
    self.assertEqual(self.box.state.input_text, "hello")
    self.assertIsNone(self._key(pygame.K_RETURN))
    self.assertTrue(self.box.state.input_active)

    # 上屏后：拼写提示清空。
    self._text("你")
    self.assertEqual(self.box.state.input_text, "hello你")
    self.assertEqual(self.box.state.composition, "")

    # 拼写为空时 Backspace 删除最后一个已上屏字符。
    self._key(pygame.K_BACKSPACE)
    self.assertEqual(self.box.state.input_text, "hello")

    # 第一次 Esc 退出输入框但不关闭对话框；输入法被摘掉。
    self.assertIsNone(self._key(pygame.K_ESCAPE))
    self.assertFalse(self.box.state.input_active)
    self.assertTrue(self.box.visible)
    self.assertFalse(platform_input._text_input_active)

    # 第二次 Esc（普通模式）才关闭对话。
    self.assertEqual(self._key(pygame.K_ESCAPE), ("close", 0))
```

这个用例模拟中文输入法的真实顺序：先输入一些已上屏文字 → 输入法报告正在拼写的拼音 `TEXTEDITING`（`composition="ni"`）→ 用户可能按 `Backspace` 改拼音或按 `Enter` 选候选词。这时候**不能**让游戏把拼音删了或把半成品发出去，所以 `_handle_input_key` 在 `composition` 非空时直接忽略 `Backspace` / `Enter`。等 `TEXTINPUT("你")` 到来，说明已经上屏，`_append_text` 清空 `composition`，之后再按 `Backspace` 才删已上屏的字。

`Esc` 的优先级更有层次：拼写中第一次 `Esc` 清 `composition`；拼写为空后 `Esc` 退出输入框（`_end_input()`，输入法摘掉、草稿清空）但对话框还在；退出输入框后再按 `Esc` 才是普通模式的 `("close", 0)`。这保证玩家不会想取消拼音却把整个对话关了。

### 4.13 第 165–184 行：空白、换行和 80 字上限

```python
def test_input_length_newlines_and_empty_submit(self) -> None:
    self._open_input()
    self.assertIsNone(self._key(pygame.K_RETURN))   # 空内容不发送
    self._text("   ")
    self.assertIsNone(self._key(pygame.K_RETURN))   # 只有空白也不发送
    self.assertTrue(self.box.state.input_active)

    self._text("第一行\n第二行")
    self.assertEqual(self.box.state.input_text, "   第一行第二行")

    self._text("字" * (MAX_INPUT_CHARS + 10))
    self.assertEqual(len(self.box.state.input_text), MAX_INPUT_CHARS)

def test_input_truncates_at_limit_and_submits(self) -> None:
    self._open_input()
    self._text("字" * (MAX_INPUT_CHARS + 10))
    expected = "字" * MAX_INPUT_CHARS
    self.assertEqual(self.box.state.input_text, expected)
    self.assertEqual(self._key(pygame.K_RETURN), ("say", expected))
```

- 空草稿 / 纯空格：`Enter` 返回 `None`，输入框保持打开，避免发出空问题。
- `_append_text` 跳过 `\r\n\t` 和其他不可打印字符，所以 `"第一行\n第二行"` 变成一行拼接。
- 上限用 `MAX_INPUT_CHARS = 80` 控制：`_append_text` 逐字符追加，达到 80 就 `break`，不是先拼完再截断。这样既不会画出超长的一行，也不会把超长文本送给 DeepSeek 浪费 token。
- 第二个用例确认截断后的内容还能正常 `Enter` 提交。

### 4.14 第 186–202 行：打字机与绘制冒烟

```python
def test_typing_animation_completes_before_opening_input(self) -> None:
    self.box.set_reply("这是一句比较长的回复。", via_api=False, reason="offline-forced")
    self.assertTrue(self.box.state.typing)
    self.assertIsNone(self._key(pygame.K_t))
    self.assertFalse(self.box.state.input_active)
    self.assertFalse(self.box.state.typing)
    self.assertIsNone(self._key(pygame.K_t))
    self.assertTrue(self.box.state.input_active)

def test_draw_input_box_with_composition_and_long_text(self) -> None:
    self._open_input()
    self._text("字" * 60)
    self.box.handle_event(pygame.event.Event(pygame.TEXTEDITING, {"text": "pinyin"}))
    surface = pygame.Surface((SCREEN_WIDTH, SCREEN_HEIGHT))
    self.box.draw(surface)
```

第一个测试对应 `handle_key` 里的规则：打字机还没显示完时按 `T` / `Enter` / 数字，先把整句显示完并返回 `None`，**再按一次**才打开输入框或选择话题，防止玩家没看清就操作。第二个测试用一块与窗口同尺寸的普通 Surface 画出"60 个已上屏汉字 + 正在拼写的 pinyin"，主要防 `_draw_input_box` 的换行、多行截断和强调色分支出现异常（比如少数字符时 `cut` 为负、`suffix_x` 未定义等）。

### 4.15 第 204–263 行：立绘加载与省略号截断

```python
def test_portrait_assets_load_and_draw_for_all_npcs(self) -> None:
    from data import load_characters
    from game.ui import load_portrait

    characters = load_characters()
    surface = pygame.Surface((SCREEN_WIDTH, SCREEN_HEIGHT))
    for character in characters:
        with self.subTest(character=character.id):
            portrait = load_portrait(character.id)
            self.assertIsNotNone(portrait)
            self.assertGreater(portrait.get_height(), 200)
            npc = NPC(character.id, character.identity.name, 0, 0, home_name="测试地点")
            self.box.open(npc, "你好。")
            self.box.draw(surface)
            self.box.close()
    self.assertIsNone(load_portrait("__missing__"))

def test_limit_text_lines_truncates_with_ellipsis(self) -> None:
    from game.ui import limit_text_lines
    from settings import load_font

    lines = limit_text_lines(load_font(15), "字" * 80, 460, 2)
    self.assertEqual(len(lines), 2)
    self.assertTrue(lines[-1].endswith("…"))
```

第一个用例做三件事：

1. **素材契约**：对 `load_characters()` 返回的四位居民逐个调用 `load_portrait(character.id)`，断言不是 `None` 且高度 > 200（默认 310、苏遥 350），防止有人删了 PNG、改错角色 id 或把图缩得太小；
2. **绘制冒烟**：用真实 `character.id` 构造 `NPC`，打开招呼并调用 `box.draw(surface)`，确认立绘分支不会在 `convert_alpha()`（依赖 `setUpClass` 建好的 dummy display surface）或 `smoothscale()` 处抛异常；`with self.subTest(character=...)` 让失败时能看出是哪位居民；
3. **回退契约**：`load_portrait("__missing__")` 必须返回 `None`，保证 `draw()` 会走 86×86 像素头像分支。

注意它**没有**断言 `box.draw()` 的像素，也不检查立绘位置是否美观；只保证“四张图在、尺寸合理、能画，缺图信号正确”。

第二个用例专门测 `limit_text_lines()`：80 个 15px 的“字”在 460px 宽里远超两行，断言结果恰好保留 2 行且末行以 `…` 结尾。它不测具体每行有多少字（那由字体度量决定），只锁“行数上限 + 省略号收尾”这两个契约。

### 4.16 第 265–280 行：`World` 事件接线

```python
def test_world_routes_free_text_to_reply_handler(self) -> None:
    from game.world import World

    world = World()
    world.dialogue_box.open(world.npcs[0], "你好。")
    captured: list[str] = []
    world._start_reply = lambda text: captured.append(text)

    world.handle_event(pygame.event.Event(pygame.KEYDOWN, {"key": pygame.K_RETURN}))
    world.handle_event(pygame.event.Event(pygame.TEXTINPUT, {"text": "自由聊天"}))
    world.handle_event(pygame.event.Event(pygame.KEYDOWN, {"key": pygame.K_RETURN}))

    self.assertEqual(captured, ["自由聊天"])
    self.assertFalse(platform_input._text_input_active)
    self.assertFalse(world.dialogue_box.state.input_active)
```

这是整组测试里唯一碰 `World` 的用例，也是最重要的"接线测试"：

- 用真实 `World()`（dummy 驱动下可以构造）验证对话框打开后，`World.handle_event` 真的把 `KEYDOWN` / `TEXTINPUT` 都转发给了 `DialogueBox`，而不是只转发 `TEXTINPUT` 或只转发 `KEYDOWN`；
- 把 `_start_reply` 临时替换成记录 lambda，就能在不启动后台线程、不调用引擎的情况下断言收到的 `player_text` 是 `"自由聊天"`；
- 最后确认提交后输入法开关和 `input_active` 都复位了。

严格来说这不算纯粹的输入法单元测试，但它守住了"`DialogueBox` 返回 `("say", text)` 后，`World` 真的把它送进 `_start_reply`"这条跨文件协议——这也是上一轮实现自由输入时最容易漏掉的接线。

### 4.17 八个常见坑

**坑 1：测试顺序依赖。**

如果某个测试 `enable_ime()` 后没有复位，下一个测试可能一开始就是 `True`。当前代码靠 `tearDown` + 测试内部的 `disable_ime()` 双重保证；`DialogueInputTests` 的 `setUp` / `tearDown` 也会各关一次并关闭对话框。你新加测试时，也要遵守这个约定：**谁打开，谁负责关；关不掉就交给 `tearDown`。**

**坑 2：在 dummy 驱动下断言 `detach_ime()` 返回 `True`。**

dummy 没有真实窗口句柄，`_get_hwnd()` 返回 `None`，`detach_ime()` 必然返回 `False`；在 Mac/Linux 上更是第一个条件就返回。测试应该断言**状态**，而不是“Win32 调用成功”。断言 `True` 会让测试只能在特定 Windows 环境下通过。

**坑 3：忘了 `try/finally` 或 `tearDown`。**

`unittest` 的 `tearDown` 通常会在断言失败后执行，所以不是世界末日；但测试内部的 `try/finally` 能让“清理”和“被测试的代码”靠得更近，也方便你单独调用这个测试方法。尤其是这个用例：`enable_ime()` 之后如果第一个断言就失败，没有 `finally` 的话，后面的 `assertTrue` 不会执行，状态会一直留到 `tearDown`。有 `finally`，语义更清楚。

**坑 4：直接改 `_text_input_active` 来“准备状态”。**

比如：

```python
platform_input._text_input_active = True   # 不要这样
```

这样绕过了 `enable_ime()`，也就绕过了 `start_text_input()`。测试看起来在测状态机，实际上测的是一个跟生产行为不一致的假状态。**准备状态也要走公开函数。**

**坑 5：在 `DialogueInputTests` 里忘了先有 display surface。**

`DialogueBox` 构造时加载字体并 `convert_alpha()`，没有显示 Surface 会直接报 `pygame.error`。`setUpClass` 里的 `if pygame.display.get_surface() is None` 就是为了在单独跑这个类时补建一个 64×64 的 Surface；单独跑 `tests.test_input.DialogueInputTests` 时它就会派上用场。

**坑 6：用 `TEXTEDITING` 测试提交。**

`TEXTEDITING` 只是输入法“正在拼写”的预览，不是上屏文字；测试里必须先发 `TEXTINPUT` 再断言 `input_text`，只有在测“拼写期间按 Backspace/Enter 不生效”时才发 `TEXTEDITING`。

**坑 7：在无显示模式或没有素材目录时调用 `load_portrait()`。**

`load_portrait()` 里 `convert_alpha()` 在没有显示 Surface 时会抛 `pygame.error`，代码会吞掉异常并退回原图；但如果没有先 `pygame.init()`/`set_mode()`，`pygame.image.load()` 和字体初始化本身也可能报错。`DialogueInputTests.setUpClass` 保证有 display surface；`test_portrait_assets_load_and_draw_for_all_npcs` 又断言四张素材真实存在——如果仓库没带 `assets/portraits/`，这个测试会直接红，提醒你素材和代码要一起交付。

**坑 8：只测 `draw()` 不崩，不测布局契约。**

绘制冒烟只能证明“没抛异常”，证明不了文字没压住选项、立绘缺图时回退了。这就是为什么还要有 `test_limit_text_lines_truncates_with_ellipsis`（锁行数与省略号）和 `self.assertIsNone(load_portrait("__missing__"))`（锁回退信号）。至于“像素上是否重叠”，仍然要靠 `main.py --screenshot ... --dialogue` 或目视检查；单元测试只守可廉价断言的契约。

---

## 5. 十四个用例逐个拆：各自在防什么

### 5.1 `InputSwitchTests`（状态机）

| 用例 | 防的回归 | 怎么构造 | 断言含义 | 局限 |
| --- | --- | --- | --- | --- |
| `test_prepare_input_disables_text_input` | 启动时没有关闭文本输入，`WASD` 被输入法截走 | 直接调 `prepare_input()`，读状态 | `_text_input_active is False` | 初始值本来就是 `False`，即使函数是空操作也会通过；应先 `enable_ime()` 再测 |
| `test_enable_then_disable` | `enable_ime()` 没把状态设真（打不了中文）；`disable_ime()` 没把状态设假（`WASD` 被吃） | 先 `disable` 清场，再 `enable`，断言真；再 `disable`，断言假 | 两个方向的状态转换都正确 | 只测标志，不测 SDL 的 `start/stop_text_input` 是否真的被调用 |
| `test_focus_event_does_not_detach_while_typing` | 输入框打开时，`WINDOWFOCUSGAINED` 把输入法摘掉，玩家打不出中文 | `enable_ime()`，再调 `detach_ime()` | `detach_ime()` 返回 `False`，且状态仍为 `True` | 没有真的触发 `WINDOWFOCUSGAINED` 事件，只是直接调函数；但事件处理最终也是调这个函数，够了 |
| `test_place_ime_window_accepts_rect` | 函数签名/参数类型改坏，调用时抛异常（虽然生产代码会吞掉） | 传一个 `pygame.Rect`，不接返回值 | 没有异常逃出来 | 因为生产代码吞异常，这个测试几乎恒过；要验证参数传递需要 mock |

### 5.2 `DialogueInputTests`（自由输入框）

| 用例（行号） | 防的回归 | 怎么构造 | 断言含义 |
| --- | --- | --- | --- |
| `test_t_opens_input_and_enter_submits`（102–114） | `T` 打不开输入框、输入法没开、草稿拼不起来、Enter 不提交或提交后输入法没关 | `T` → 两次 `TEXTINPUT` → `Enter` | `_text_input_active` 为真 → 草稿等于拼接结果 → 动作是 `("say", 文本)` → 输入法与 `input_active` 都是 `False` |
| `test_enter_also_opens_input`（116–120） | 只有 `T` 能打开，`Enter` 入口失效 | 普通模式发 `KEYDOWN K_RETURN` | `input_active` 为真 |
| `test_composition_backspace_and_escape_cancel`（122–151） | 拼写中 Enter/Backspace 误发送或误删；Esc 一次就关掉整个对话；退出输入框后输入法没摘 | `TEXTINPUT("hello")` → `TEXTEDITING("ni")` → Backspace/Enter → 上屏 → Backspace → Esc → Esc | 拼写中不删不发；上屏清空 `composition`；无拼写时 Backspace 删一字；第一次 Esc 只退输入框且摘输入法；第二次 Esc 返回 `("close", 0)` |
| `test_input_length_newlines_and_empty_submit`（153–165） | 空消息/纯空格被发出去；换行把输入框撑坏；超过 80 字仍被追加 | 空 Enter、空格 Enter、带 `\n` 的文本、`MAX_INPUT_CHARS + 10` 个字 | 空内容不返回动作且仍在输入模式；换行被过滤；长度被截到 `MAX_INPUT_CHARS` |
| `test_input_truncates_at_limit_and_submits`（167–172） | 截断后的内容无法发送，或发送的不是截断后的内容 | 超长 `TEXTINPUT` 后按 Enter | 草稿等于 80 个字，动作是 `("say", 同样的 80 字)` |
| `test_typing_animation_completes_before_opening_input`（174–183） | 打字机没完就按 `T` 直接打开输入框；补全后还停在打字状态 | `set_reply` 长句 → 按 `T` → 再按 `T` | 第一次按 `T` 只把 `typing` 变 `False`；第二次才 `input_active=True` |
| `test_draw_input_box_with_composition_and_long_text`（185–190） | `_draw_input_box` 在长文本 + 拼写提示时抛异常 | 输入 60 个字 + `TEXTEDITING("pinyin")`，调用 `box.draw(surface)` | 不抛异常（冒烟） |
| `test_portrait_assets_load_and_draw_for_all_npcs`（192–214） | 某位居民的立绘缺失/损坏/尺寸过小；带立绘绘制时 `convert_alpha()`/`smoothscale()` 异常；缺图时没有返回 `None` 信号 | 遍历 `load_characters()` 的四位居民调用 `load_portrait()`，用真实 id 构造 `NPC` 并 `draw()`，最后查 `load_portrait("__missing__")` | 四张立绘都非 `None` 且高 > 200；绘制不抛异常；缺失 id 返回 `None` |
| `test_limit_text_lines_truncates_with_ellipsis`（216–223） | 长回声/长回复不再限行，文字压住选项区；省略号分支失效 | `limit_text_lines(load_font(15), "字" * 80, 460, 2)` | 结果恰好 2 行，末行以 `…` 结尾 |
| `test_world_routes_free_text_to_reply_handler`（225–240） | `World.handle_event` 只转发 `KEYDOWN` 或漏掉 `TEXTINPUT`，导致自由输入到不了 `_start_reply` | 真实 `World` 打开对话框，替换 `_start_reply` 为记录 lambda，依次发 `KEYDOWN(Enter)` / `TEXTINPUT` / `KEYDOWN(Enter)` | 收到 `["自由聊天"]`，且输入法开关和 `input_active` 已复位 |

最后几个用例的“局限”也值得写清楚：绘制测试只保证不崩，不检查像素；立绘测试依赖仓库自带 `assets/portraits/` 四张 PNG，不测美术质量；截断测试只锁行数和省略号，不锁每行断在哪；`World` 接线测试替换了 `_start_reply`，所以不验证线程/引擎/API，只验证事件路由和协议；`TEXTINPUT` 在 dummy 下是手工构造的，真实输入法的发送顺序要在 Windows 上手工验证。

---

## 6. 和其他文件的配合

| 方向 | 文件 | 约定 |
| --- | --- | --- |
| 我依赖 | `game/platform_input.py` | `_text_input_active`、`prepare_input`、`enable_ime`、`disable_ime`、`detach_ime`、`place_ime_window` |
| 我依赖 | `game/ui.py` | `DialogueBox`：`open/close/handle_event/handle_key/draw/state`；`MAX_INPUT_CHARS = 80`；`load_portrait()`、`limit_text_lines()` |
| 我依赖 | `game/sprites.py` | 最小 `NPC("chen", "陈海生", 0, 0, home_name="海生船屋")` 作为对话框对象；立绘用例用四位居民的真实 id 构造 `NPC` |
| 我依赖 | `settings.py` | `SCREEN_WIDTH` / `SCREEN_HEIGHT` 用于绘制 Surface；`load_font` 用于截断用例 |
| 我依赖 | `data.py` | `load_characters()` 提供四位居民 id，立绘用例据此逐个检查 `assets/portraits/{id}.png` |
| 我依赖 | `assets/portraits/` | 四张透明 PNG 立绘（陈海生、林小满、阿木、苏遥），缺图时该用例会失败 |
| 我依赖 | `game/world.py` | 最后一个用例用真实 `World()` 验证事件路由（只在方法内部延迟导入） |
| 我依赖 | pygame | `init`、`set_mode`、`Rect`、`event.Event`、`Surface`、`KEYDOWN`/`TEXTINPUT`/`TEXTEDITING` |
| 我模拟的调用方 | `main.py` | 启动时 `prepare_input()`；焦点事件里 `detach_ime()`；事件循环把全部事件交给 `world.handle_event` |
| 我模拟的调用方 | `DialogueBox` | 打开输入框时 `place_ime_window` + `enable_ime`；退出时 `disable_ime` |
| 我不碰 | 地图、对话引擎、真实网络/API | 都不需要 |

和生产代码的对应关系：

```text
main.py:93          prepare_input()           → test_prepare_input_disables_text_input
main.py:127-128     WINDOWFOCUSGAINED/detach  → test_focus_event_does_not_detach_while_typing
ui.py DialogueBox   open_input/_end_input     → test_t_opens_input_and_enter_submits / test_enter_also_opens_input
ui.py handle_event  TEXTINPUT/TEXTEDITING     → test_composition_backspace_and_escape_cancel
ui.py _append_text  strip/过滤/80 字上限       → test_input_length_newlines_and_empty_submit / test_input_truncates_at_limit_and_submits
ui.py handle_key    打字机先补全               → test_typing_animation_completes_before_opening_input
ui.py _draw_input_box 长文本+拼写              → test_draw_input_box_with_composition_and_long_text
ui.py load_portrait / DialogueBox.draw 立绘   → test_portrait_assets_load_and_draw_for_all_npcs
ui.py limit_text_lines 限行与省略号           → test_limit_text_lines_truncates_with_ellipsis
world.py handle_event 对话框事件路由           → test_world_routes_free_text_to_reply_handler
```

---

## 7. 怎么跑 / 怎么调试

在仓库根目录：

```powershell
cd C:\Users\qqh\PygameFishmanTown

# 只跑这个测试文件
.\.venv\Scripts\python -m unittest tests.test_input -v

# 只跑输入法开关这一组
.\.venv\Scripts\python -m unittest tests.test_input.InputSwitchTests -v

# 只跑自由输入框这一组
.\.venv\Scripts\python -m unittest tests.test_input.DialogueInputTests -v

# 只跑“输入中不许摘”这个用例
.\.venv\Scripts\python -m unittest tests.test_input.InputSwitchTests.test_focus_event_does_not_detach_while_typing -v

# 全部测试
.\.venv\Scripts\python -m unittest discover -s tests -v
```

输出里会看到 pygame 的欢迎语和版本号，这是正常的（测试文件没有设 `PYGAME_HIDE_SUPPORT_PROMPT`）。

`unittest` 默认按类定义顺序、再按方法名字母序执行，当前顺序是：

```text
InputSwitchTests:
  test_enable_then_disable
  test_focus_event_does_not_detach_while_typing
  test_place_ime_window_accepts_rect
  test_prepare_input_disables_text_input
DialogueInputTests:
  test_composition_backspace_and_escape_cancel
  test_draw_input_box_with_composition_and_long_text
  test_enter_also_opens_input
  test_input_length_newlines_and_empty_submit
  test_input_truncates_at_limit_and_submits
  test_limit_text_lines_truncates_with_ellipsis
  test_portrait_assets_load_and_draw_for_all_npcs
  test_t_opens_input_and_enter_submits
  test_typing_animation_completes_before_opening_input
  test_world_routes_free_text_to_reply_handler
```

每个方法结束后都会跑 `tearDown`。你可以临时注释掉 `tearDown`，观察后面测试是否仍然通过——大概率仍然通过，因为测试内部大多自己收尾了；但这不是你该依赖的，一旦某个断言在收尾前失败，脏状态就会泄漏。

真正的平台验证只能手工做：

1. 在 Windows 上启动 `python main.py`（不要加 `--offline` 也可以，离线模板同样能验证输入）；
2. 确保中文输入法是激活状态，在游戏里按 `WASD`、`E`、`H`，确认角色能走、能对话，输入法不会吃掉按键；
3. Alt+Tab 切走再切回，再按一遍，确认焦点恢复后仍能走路；
4. 走到 NPC 前按 `E` 打开对话，按 `T`（或 `Enter`），确认输入框出现、系统拼音候选框出现在输入框附近；
5. 打几个中文并选词，按 `Enter` 发送，确认 NPC 的回复引用了你输入的内容；
6. 再按 `T` 打开输入框，按 `Esc` 取消输入，确认回到选项且能继续按 `1/2/3`；再按 `Esc` 关闭对话，确认 `WASD` 立刻恢复移动。

---

## 8. 动手改一改

### 练习 1（简单）：让 `prepare_input` 的测试真的有意义

现在它一开始就是 `False`，测不出“关”的动作。改成：

```python
def test_prepare_input_disables_text_input(self) -> None:
    platform_input.enable_ime()
    self.assertTrue(platform_input._text_input_active)

    platform_input.prepare_input()
    self.assertFalse(platform_input._text_input_active)
```

跑一遍。然后把 `prepare_input()` 临时改成 `return False`（不调用 `disable_ime`），确认新测试会失败，而旧测试不会。**亲手看到“弱测试”和“强测试”的区别。**

### 练习 2（中等）：用 mock 验证 SDL 层真的被调用

状态对了，不代表 `stop_text_input()` 被调了。用 `unittest.mock` 盯住它：

```python
from unittest import mock

def test_disable_calls_stop_text_input(self) -> None:
    with mock.patch("pygame.key.stop_text_input") as stop:
        platform_input.disable_ime()
        stop.assert_called_once_with()
```

再写一个 `enable` 的版本，盯 `start_text_input`。还可以再盯 `DialogueBox.open_input()` 是否调用了 `place_ime_window` 两次。思考：为什么这两个测试不需要真实窗口？因为 mock 替换了真实函数，我们只验证“有没有调用”，不验证“调用后系统发生了什么”。

### 练习 3（进阶）：把开关包成上下文管理器

现在每个调用方（`DialogueBox`）都要自己记得 `enable_ime()` / `disable_ime()`，一旦中间抛异常就可能漏关。在 `platform_input.py` 里加：

```python
from contextlib import contextmanager

@contextmanager
def typing_mode():
    enable_ime()
    try:
        yield
    finally:
        disable_ime()
```

然后写测试：

```python
def test_typing_mode_restores_on_exception(self) -> None:
    with self.assertRaises(RuntimeError):
        with platform_input.typing_mode():
            self.assertTrue(platform_input._text_input_active)
            raise RuntimeError("输入框里出错了")
    self.assertFalse(platform_input._text_input_active)
```

这个练习把“状态机”和“异常安全”连了起来：**输入框可能因为任何原因提前关闭，`finally` 保证输入法一定被还回去。**

### 练习 4（中等）：给自由输入补一个控制字符测试

`_append_text` 会跳过 `not char.isprintable()` 或 `\r\n\t` 的字符。参照 `test_input_length_newlines_and_empty_submit` 的写法，发一个包含 `"\x00"`、`"\t"`、`"a"` 的 `TEXTINPUT`，断言 `input_text` 只剩 `"a"`；再发一个组合字符 `TEXTEDITING("ni")`，断言 `handle_event` 对未知事件类型（例如 `pygame.MOUSEBUTTONDOWN`）不会误删草稿或退出输入模式。

### 改完之后：一个重构方向

现在测试直接读 `_text_input_active`，这是私有变量；改个名字，测试就全红。可以加一个只读访问器：

```python
def text_input_active() -> bool:
    return _text_input_active
```

测试改成 `platform_input.text_input_active()`。这不仅是“封装”，还让测试的意图更清楚：它测的是“当前是否处于输入模式”，而不是“某个下划线变量等于什么”。

更彻底的做法是把状态机抽成一个类：

```python
class InputMode:
    def __init__(self, backend): ...
    def enable(self) -> bool: ...
    def disable(self) -> bool: ...
    def detach_if_idle(self) -> bool: ...
```

`backend` 负责真正的 SDL/Win32 调用，测试注入一个假的 backend，就能同时断言“状态变了”和“该调的 API 调了”。这比直接操作模块全局变量更接近真实结构，也更容易扩展到多个窗口。

---

## 9. 自测题

**Q1.** 为什么这个文件不测试 Windows API 是否真的生效？

<details>
<summary>答案</summary>

因为那需要真实窗口和真实输入法，CI/无显示器环境跑不了，而且结果会随输入法实现、系统版本变化。这里只测“开关状态机”和 dummy 下可测的对话框事件逻辑，平台行为留给手工验收。测试边界的诚实声明比假装覆盖一切更有价值。

</details>

**Q2.** 为什么 `tearDown` 里要调用 `disable_ime()`？

<details>
<summary>答案</summary>

`_text_input_active` 是模块级全局变量，测试共享同一个进程。如果某个测试把它设成 `True` 后失败、没复位，下一个测试就会在脏状态下开始，导致顺序依赖。`tearDown` 在每个测试后复位，保证隔离。`DialogueInputTests.tearDown` 还会 `self.box.close()`，保证对话框状态也还原。

</details>

**Q3.** 在 dummy 驱动下，为什么 `detach_ime()` 返回 `False`？测试为什么不该断言它返回 `True`？

<details>
<summary>答案</summary>

dummy 驱动没有真实窗口句柄，`_get_hwnd()` 返回 `None`，`detach_ime()` 在拿句柄那一步就返回 `False`；非 Windows 平台更是直接返回。断言 `True` 会让测试只能在特定 Windows 环境通过。应该断言 `_text_input_active` 的状态。

</details>

**Q4.** 如果删掉 `detach_ime()` 里的 `_text_input_active` 判断，会发生什么？

<details>
<summary>答案</summary>

输入框打开时，窗口重新获得焦点会触发 `WINDOWFOCUSGAINED` → `detach_ime()`，输入法被摘掉，玩家打不出中文。`test_focus_event_does_not_detach_while_typing` 会失败（`detach_ime()` 返回 `False` 的断言不成立）。

</details>

**Q5.** 为什么 `test_enable_then_disable` 开头要先 `disable_ime()`？

<details>
<summary>答案</summary>

为了让测试不依赖上一个测试留下的状态。先显式把状态设成 `False`，再开始“开 → 关”的验证，测试单独跑和整组跑结果一致。这是“测试自己准备前提”的原则。

</details>

**Q6.** `DialogueInputTests` 的 `setUpClass` 为什么要先判断 `pygame.display.get_surface() is None`？

<details>
<summary>答案</summary>

`DialogueBox` 构造时会加载字体并调用 `convert_alpha()`，这要求已经有显示 Surface。单独运行 `DialogueInputTests` 时，前面的 `InputSwitchTests` 还没建过 display surface，所以这里要补建一个 64×64 的窗口；如果整份文件一起跑，`InputSwitchTests` 已经建过了，就复用现有的。这样两条运行方式都能工作。

</details>

**Q7.** 为什么 `TEXTEDITING` 拼写期间，`Backspace` 和 `Enter` 都不能作用到 `input_text` 上？

<details>
<summary>答案</summary>

`TEXTEDITING` 是输入法正在拼写、还没有上屏的拼音，玩家可能用 Backspace 修改拼音、用 Enter 选择候选词。这些键首先由输入法处理；如果游戏同时把 `input_text` 的最后一个字删掉，或者把还没选词的半成品发出去，就会出错。所以 `_handle_input_key` 在 `composition` 非空时直接忽略 Backspace/Enter；Esc 也先清空拼写，再按一次才退出输入框。等输入法发来 `TEXTINPUT`，才说明文字已经上屏，此时 `_append_text` 清空 `composition` 并追加文字。

</details>

**Q8.** `test_world_routes_free_text_to_reply_handler` 把 `world._start_reply` 换成了 lambda，这样测试证明了什么、没证明什么？

<details>
<summary>答案</summary>

证明了：对话框打开后，`World.handle_event` 把普通 `KEYDOWN`（Enter 打开输入框、Enter 提交）和 `TEXTINPUT` 都转发给了 `DialogueBox`，并且收到动作 `("say", text)` 后把 `text` 送进了 `_start_reply`；提交后输入法和输入状态都已复位。没证明：`_start_reply` 真的启动线程、调用引擎、显示回复——那是 `world.py` 和 `dialogue_engine.py` 测试/示例程序的职责。用替身隔离掉“下游”，正是接线测试的常用手法。

</details>

**Q9.** 为什么 `test_input_length_newlines_and_empty_submit` 中 `MAX_INPUT_CHARS + 10` 个字发进去，长度刚好是 `MAX_INPUT_CHARS`，而不是 `MAX_INPUT_CHARS + 10`？

<details>
<summary>答案</summary>

`_append_text` 在追加每个字符前检查 `len(self.state.input_text) >= MAX_INPUT_CHARS`，达到上限就 `break`，所以后续字符根本不会被加入。测试先发了一段 `TEXTINPUT` 长字符串（pygame 允许一个事件带多个字符），游戏逐字处理，到第 80 个就停。80 是 `game/ui.py` 里的常量，测试从那里导入而不是写死数字，所以以后改上限测试会跟着变。

</details>

**Q10.** `test_portrait_assets_load_and_draw_for_all_npcs` 和 `test_limit_text_lines_truncates_with_ellipsis` 各自证明了什么、没证明什么？为什么立绘测试要用 `self.subTest(character=...)`？

<details>
<summary>答案</summary>

立绘测试证明了四件事：四位居民的 `assets/portraits/{id}.png` 存在、`load_portrait()` 能把它们缩放到高度 > 200 的 Surface、用真实 id 的 `NPC` 走完 `open → draw → close` 不抛异常、缺失 id（`"__missing__"`）返回 `None` 以触发像素头像回退。它没证明：立绘画在屏幕上的位置是否好看、像素有没有压住文字、透明通道是否处理得完美——这些要靠截图目视。`subTest` 让四位居民各自独立执行：某一位缺图时测试报告会指出具体 id，而不是只报“循环里某处失败”。截断测试只证明 `limit_text_lines()` 在给定宽度和行数上限下保留 2 行且末行是 `…`，不证明每行精确断在哪个字（那由字体度量决定），也不测 `draw()` 是否真的用了它——但 `test_draw_input_box...` 和 `--dialogue` 截图可以补上绘制层的冒烟。

</details>

---

## 10. 一页速查

```text
tests/test_input.py 的职责：
  InputSwitchTests：只测输入法开关状态机，不测 Win32 是否真的生效
  DialogueInputTests：测 DialogueBox 自由输入框的收字/拼写/提交/取消/上限/绘制，以及 World 事件路由

两个状态：
  _text_input_active = False   普通游玩，detach 允许
  _text_input_active = True    输入框打开，detach 必须 no-op

InputSwitchTests 四个用例：
  prepare_input()        → False
  enable → disable       → True → False
  enable + detach_ime()  → detach 返回 False，状态仍 True
  place_ime_window(Rect) → 不抛异常

DialogueInputTests 十个用例：
  T 打开 + TEXTINPUT + Enter → ("say", text)，输入法关闭
  Enter 也能打开
  拼写中 Backspace/Enter 不生效；Esc 先清拼写/退输入框，再一次才关对话
  空/空白不发送；换行过滤；80 字上限
  截断后的内容可提交
  打字机未完按 T 先补全，再按一次才打开
  60 字 + composition 绘制不崩
  四居民立绘都能 load_portrait + draw；__missing__ 返回 None（走像素头像回退）
  limit_text_lines(80 字, 460px, 2 行) → 2 行且末行以 … 结尾
  World 把 TEXTINPUT + Enter 路由到 _start_reply（依赖 assets/portraits/ 四张 PNG）

常量：
  MAX_INPUT_CHARS = 80（从 game/ui.py 导入，不要写死 80）

环境：
  SDL_VIDEODRIVER=dummy 必须在 import pygame 前
  pygame.init() + set_mode(64,64) 让字体 convert_alpha 和文本输入 API 可用

隔离：
  tearDown → disable_ime()  每个测试后复位全局标志
  DialogueInputTests.tearDown → box.close() + disable_ime()

跑：
  .\.venv\Scripts\python -m unittest tests.test_input -v
  .\.venv\Scripts\python -m unittest tests.test_input.DialogueInputTests -v

坑：
  - 测试顺序依赖（全局标志）
  - dummy 下断言 detach 返回 True
  - 忘记 try/finally / tearDown
  - 直接改 _text_input_active 准备状态
  - 没建 display surface 就构造 DialogueBox
  - 用 TEXTEDITING 当上屏文字测试
```

---

上一篇：[`15-tests-test_dialogue.md`](15-tests-test_dialogue.md) · 下一篇：[`17-package-init.md`](17-package-init.md)——两个只有一行的 `__init__.py` 到底在干什么。
