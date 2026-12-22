# `tests/test_input.py`：给输入法开关做一次"状态机体检"

> 文件位置：`tests/test_input.py` · 67 行 · 难度：★★☆☆☆
>
> 前置阅读：[`13-game-platform_input.md`](13-game-platform_input.md)（`_text_input_active`、`detach_ime`、`enable_ime`、`disable_ime`）。如果还没读，至少先记住：这个模块只有一个布尔状态，`True` 表示"输入框打开，允许打字"。
>
> 读完后你应该能回答：
> - 为什么这里不测试 Win32 API 是否真的生效？
> - 四个用例分别防的是哪两种"相反的问题"？
> - 为什么 `tearDown` 必须调用 `disable_ime()`？
> - 在 dummy 驱动下，为什么不能断言 `detach_ime()` 返回 `True`？

---

## 0. 一句话定位

**这 4 个测试不碰真实窗口，只检查 `platform_input` 的开关状态机：启动时关、打开输入框时开、输入中不许被焦点事件关掉、关闭时能关回去。**

删掉它会怎样？游戏照样跑。但如果有人改了 `detach_ime()` 的守卫条件，玩家会遭遇两种完全相反、又都很难复现的 bug：平时 `WASD` 被输入法吃掉，或者想打字却打不出中文。

---

## 1. 它在整个游戏里的位置

```
tests/test_input.py
  │
  ├─ 模块导入前：SDL_VIDEODRIVER=dummy
  ├─ import pygame
  ├─ from game import platform_input        ← 导入模块，不是导入变量
  │
  ├─ setUpClass()
  │    ├─ pygame.init()
  │    └─ pygame.display.set_mode((64, 64))  ← start/stop_text_input 需要视频子系统
  │
  ├─ tearDown()
  │    └─ platform_input.disable_ime()       ← 每个测试后复位全局状态
  │
  └─ test_*
       ├─ prepare_input() ──► disable_ime() ──► _text_input_active = False
       ├─ enable_ime()    ──► _text_input_active = True
       ├─ disable_ime()   ──► _text_input_active = False
       ├─ detach_ime()    ──► 若 active 为 True，直接 return False
       └─ place_ime_window(Rect) ──► 不抛异常即可
```

被测对象只有 `game/platform_input.py` 里的一个模块级布尔变量和几个函数。没有地图、没有角色、没有 World。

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
| 1–14 | 模块 docstring | 明确说"不测 Win32，只测状态机"，并列出两种相反 bug |
| 16–25 | 导入与环境变量 | dummy 驱动必须在 `import pygame` 之前设 |
| 28–33 | 类 + `setUpClass` | 初始化 pygame，创建 64×64 display surface |
| 35–37 | `tearDown` | 每个测试后 `disable_ime()` 复位 |
| 39–41 | `test_prepare_input_disables_text_input` | 启动后必须处于"关闭输入法"状态 |
| 43–49 | `test_enable_then_disable` | 开 → 关，两次状态都要对 |
| 51–59 | `test_focus_event_does_not_detach_while_typing` | 输入中 `detach_ime()` 必须 no-op |
| 61–63 | `test_place_ime_window_accepts_rect` | 传 `Rect` 不抛异常 |
| 66–67 | `unittest.main()` | 允许直接运行 |

---

## 4. 逐段讲解

### 4.1 第 1–14 行：先说"不测什么"，比说"测什么"更重要

```python
"""输入法开关测试。

这里不测试 Windows API 有没有真的生效（那需要真实窗口，CI 上跑不了），
只测试"开关的状态机"是对的：

- 游戏启动后处于"关闭输入法"状态；
- 打开输入框时 enable_ime() 会把状态切成"允许输入"；
- 这期间窗口重新获得焦点，不应该又把输入法摘掉；
- 关闭输入框后 disable_ime() 恢复"关闭输入法"。

状态机错了，玩家就会遇到两种相反的问题：
  * 平时按 WASD 被输入法吃掉（该关的时候没关）；
  * 想打字却打不出来（该开的时候没开）。
"""
```

这段 docstring 做了三件事：

1. **划清边界**：不测 Win32，只测状态机；
2. **列出四条契约**，正好对应四个测试；
3. **说明业务后果**：两种相反的 bug。

最后一点尤其值得学。测试文件开头写"如果这里坏了，玩家会遇到什么"，比写"这是 InputSwitchTests 类"有用得多。

### 4.2 第 16–25 行：dummy 驱动与模块导入

```python
from __future__ import annotations

import os
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame

from game import platform_input
```

和地图测试一样，`SDL_VIDEODRIVER` 必须在 `import pygame` 之前设。这里用 `setdefault`，尊重开发者自己指定的驱动。

`from game import platform_input` 导入的是模块对象，所以后面可以：

```python
platform_input._text_input_active
platform_input.prepare_input()
```

如果写成 `from game.platform_input import prepare_input`，函数本身也能用，但读全局状态就没那么直观了。**测全局状态时，持有模块比持有函数名更稳。**

### 4.3 第 28–33 行：为什么测试也要 `set_mode`

```python
class InputSwitchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        pygame.init()
        pygame.display.set_mode((64, 64))
```

`pygame.key.start_text_input()` / `stop_text_input()` 属于 SDL 的键盘/文本输入子系统。没有初始化视频子系统时，它们可能报错或行为未定义。`set_mode` 创建一个最小 display surface，让这些调用有合法的上下文。

这里没有 `.convert()`，所以 64×64 只是"够用"，没有地图测试那种"必须有 display surface"的硬性原因，但同样不能省。

### 4.4 第 35–37 行：`tearDown` 是全局复位的保险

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

### 4.5 第 39–41 行：启动后必须是"关闭输入法"

```python
def test_prepare_input_disables_text_input(self) -> None:
    platform_input.prepare_input()
    self.assertFalse(platform_input._text_input_active)
```

`prepare_input()` 就是 `disable_ime()`，所以断言 `False`。

这个测试防的是：**启动时忘了关文本输入，玩家一按 `WASD` 就被输入法吃掉。**

但要诚实地说，它有一个弱点：测试开始时 `_text_input_active` 本来就是 `False`（默认值 + `tearDown` 复位），所以即使 `prepare_input()` 什么都不做，这个测试也会通过。它只能抓住"`prepare_input()` 反而把状态设成 `True`"这种极端错误。

更有意义的写法是先 `enable_ime()`，确认 `True`，再 `prepare_input()`，确认 `False`。这样才真正验证了"关"的动作。后面的练习 1 会让你改。

### 4.6 第 43–49 行：开和关两个方向都要测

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

### 4.7 第 51–59 行：输入中，焦点事件不许摘输入法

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

### 4.8 第 61–63 行：`place_ime_window` 只做冒烟测试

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

### 4.9 这四个测试**没有**证明什么

| 没证明的事 | 需要怎么验证 |
| --- | --- |
| Windows 输入法真的从窗口上摘下来了 | 在真实 Windows 上跑游戏，用中文输入法按 `WASD` |
| `stop_text_input()` 真的阻止了候选框 | 真实窗口 + 真实输入法，观察候选框 |
| 候选框出现在输入框附近 | 真实输入框 + 真实输入法，肉眼确认 |
| 非 Windows 平台不崩 | 在 Mac/Linux 上跑，或至少跑这个测试文件 |

这不是测试的缺陷，而是**测试边界的诚实声明**。单元测试负责状态机，手工验收负责平台行为。

### 4.10 四个常见坑

**坑 1：测试顺序依赖。**

如果某个测试 `enable_ime()` 后没有复位，下一个测试可能一开始就是 `True`。当前代码靠 `tearDown` + 测试内部的 `disable_ime()` 双重保证。你新加测试时，也要遵守这个约定：**谁打开，谁负责关；关不掉就交给 `tearDown`。**

**坑 2：在 dummy 驱动下断言 `detach_ime()` 返回 `True`。**

dummy 没有真实窗口句柄，`_get_hwnd()` 返回 `None`，`detach_ime()` 必然返回 `False`；在 Mac/Linux 上更是第一个条件就返回。测试应该断言**状态**，而不是"Win32 调用成功"。断言 `True` 会让测试只能在特定 Windows 环境下通过。

**坑 3：忘了 `try/finally`。**

`unittest` 的 `tearDown` 通常会在断言失败后执行，所以不是世界末日；但测试内部的 `try/finally` 能让"清理"和"被测试的代码"靠得更近，也方便你单独调用这个测试方法。尤其是这个用例：`enable_ime()` 之后如果第一个断言就失败，没有 `finally` 的话，后面的 `assertTrue` 不会执行，状态会一直留到 `tearDown`。有 `finally`，语义更清楚。

**坑 4：直接改 `_text_input_active` 来"准备状态"。**

比如：

```python
platform_input._text_input_active = True   # 不要这样
```

这样绕过了 `enable_ime()`，也就绕过了 `start_text_input()`。测试看起来在测状态机，实际上测的是一个跟生产行为不一致的假状态。**准备状态也要走公开函数。**

---

## 5. 四个用例逐个拆：各自在防什么

### 5.1 `test_prepare_input_disables_text_input`

| 项目 | 内容 |
| --- | --- |
| 防的回归 | 启动时没有关闭文本输入，`WASD` 被输入法截走 |
| 怎么构造 | 直接调 `prepare_input()`，读状态 |
| 断言含义 | `_text_input_active is False` |
| 局限 | 初始值本来就是 `False`，即使函数是空操作也会通过；应先 `enable_ime()` 再测 |

### 5.2 `test_enable_then_disable`

| 项目 | 内容 |
| --- | --- |
| 防的回归 | `enable_ime()` 没把状态设真（打不了中文）；`disable_ime()` 没把状态设假（`WASD` 被吃） |
| 怎么构造 | 先 `disable` 清场，再 `enable`，断言真；再 `disable`，断言假 |
| 断言含义 | 两个方向的状态转换都正确 |
| 局限 | 只测标志，不测 SDL 的 `start/stop_text_input` 是否真的被调用 |

### 5.3 `test_focus_event_does_not_detach_while_typing`

| 项目 | 内容 |
| --- | --- |
| 防的回归 | 输入框打开时，`WINDOWFOCUSGAINED` 把输入法摘掉，玩家打不出中文 |
| 怎么构造 | `enable_ime()`，再调 `detach_ime()` |
| 断言含义 | `detach_ime()` 返回 `False`，且状态仍为 `True` |
| 局限 | 没有真的触发 `WINDOWFOCUSGAINED` 事件，只是直接调函数；但事件处理最终也是调这个函数，够了 |

### 5.4 `test_place_ime_window_accepts_rect`

| 项目 | 内容 |
| --- | --- |
| 防的回归 | 函数签名/参数类型改坏，调用时抛异常（虽然生产代码会吞掉） |
| 怎么构造 | 传一个 `pygame.Rect`，不接返回值 |
| 断言含义 | 没有异常逃出来 |
| 局限 | 因为生产代码吞异常，这个测试几乎恒过；要验证参数传递需要 mock |

---

## 6. 和其他文件的配合

| 方向 | 文件 | 约定 |
| --- | --- | --- |
| 我依赖 | `game/platform_input.py` | `_text_input_active`、`prepare_input`、`enable_ime`、`disable_ime`、`detach_ime`、`place_ime_window` |
| 我依赖 | pygame | 只用于 `init`、`set_mode`、`Rect`，不画游戏 |
| 我模拟的调用方 | `main.py` | 启动时 `prepare_input()`；焦点事件里 `detach_ime()` |
| 我模拟的调用方 | 未来的输入框 | 打开时 `enable_ime()`，关闭时 `disable_ime()` |
| 我不碰 | `game/world.py`、地图、对话 | 输入法测试完全独立 |

和生产代码的对应关系：

```text
main.py:90       prepare_input()      → test_prepare_input_disables_text_input
main.py:125      detach_ime()         → test_focus_event_does_not_detach_while_typing
（未来）输入框     enable/disable       → test_enable_then_disable
（未来）输入框布局  place_ime_window    → test_place_ime_window_accepts_rect
```

---

## 7. 怎么跑 / 怎么调试

在仓库根目录：

```powershell
cd C:\Users\qqh\PygameFishmanTown

# 只跑输入法测试
.\.venv\Scripts\python -m unittest tests.test_input -v

# 只跑"输入中不许摘"这个用例
.\.venv\Scripts\python -m unittest tests.test_input.InputSwitchTests.test_focus_event_does_not_detach_while_typing -v

# 全部测试
.\.venv\Scripts\python -m unittest discover -s tests -v
```

输出里会看到 pygame 的欢迎语和版本号，这是正常的（测试文件没有设 `PYGAME_HIDE_SUPPORT_PROMPT`）。

如果想观察测试顺序：

```powershell
.\.venv\Scripts\python -m unittest tests.test_input -v
```

`unittest` 默认按方法名字母序执行，当前顺序是：

```text
test_enable_then_disable
test_focus_event_does_not_detach_while_typing
test_place_ime_window_accepts_rect
test_prepare_input_disables_text_input
```

每个方法结束后都会跑 `tearDown`。你可以临时注释掉 `tearDown`，观察后面测试是否仍然通过——大概率仍然通过，因为测试内部大多自己收尾了；但这不是你该依赖的，一旦某个断言在收尾前失败，脏状态就会泄漏。

真正的平台验证只能手工做：

1. 在 Windows 上启动 `python main.py`；
2. 确保中文输入法是激活状态；
3. 按 `WASD`、`E`、`H`，确认角色能走、能对话；
4. Alt+Tab 切走再切回，再按一遍；
5. 如果以后做了输入框，再测"打开输入框能打中文、关闭后能走路"。

---

## 8. 动手改一改

### 练习 1（简单）：让 `prepare_input` 的测试真的有意义

现在它一开始就是 `False`，测不出"关"的动作。改成：

```python
def test_prepare_input_disables_text_input(self) -> None:
    platform_input.enable_ime()
    self.assertTrue(platform_input._text_input_active)

    platform_input.prepare_input()
    self.assertFalse(platform_input._text_input_active)
```

跑一遍。然后把 `prepare_input()` 临时改成 `return False`（不调用 `disable_ime`），确认新测试会失败，而旧测试不会。**亲手看到"弱测试"和"强测试"的区别。**

### 练习 2（中等）：用 mock 验证 SDL 层真的被调用

状态对了，不代表 `stop_text_input()` 被调了。用 `unittest.mock` 盯住它：

```python
from unittest import mock

def test_disable_calls_stop_text_input(self) -> None:
    with mock.patch("pygame.key.stop_text_input") as stop:
        platform_input.disable_ime()
        stop.assert_called_once_with()
```

再写一个 `enable` 的版本，盯 `start_text_input`。思考：为什么这两个测试不需要真实窗口？因为 mock 替换了真实函数，我们只验证"有没有调用"，不验证"调用后系统发生了什么"。

### 练习 3（进阶）：把开关包成上下文管理器

现在每个调用方都要自己记得 `enable_ime()` / `disable_ime()`，一旦中间抛异常就可能漏关。在 `platform_input.py` 里加：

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

这个练习把"状态机"和"异常安全"连了起来：**输入框可能因为任何原因提前关闭，`finally` 保证输入法一定被还回去。**

### 改完之后：一个重构方向

现在测试直接读 `_text_input_active`，这是私有变量；改个名字，测试就全红。可以加一个只读访问器：

```python
def text_input_active() -> bool:
    return _text_input_active
```

测试改成 `platform_input.text_input_active()`。这不仅是"封装"，还让测试的意图更清楚：它测的是"当前是否处于输入模式"，而不是"某个下划线变量等于什么"。

更彻底的做法是把状态机抽成一个类：

```python
class InputMode:
    def __init__(self, backend): ...
    def enable(self) -> bool: ...
    def disable(self) -> bool: ...
    def detach_if_idle(self) -> bool: ...
```

`backend` 负责真正的 SDL/Win32 调用，测试注入一个假的 backend，就能同时断言"状态变了"和"该调的 API 调了"。这比直接操作模块全局变量更接近真实结构，也更容易扩展到多个窗口。

---

## 9. 自测题

**Q1.** 为什么这个文件不测试 Windows API 是否真的生效？

<details>
<summary>答案</summary>

因为那需要真实窗口和真实输入法，CI/无显示器环境跑不了，而且结果会随输入法实现、系统版本变化。这里只测"开关状态机"，平台行为留给手工验收。测试边界的诚实声明比假装覆盖一切更有价值。

</details>

**Q2.** 为什么 `tearDown` 里要调用 `disable_ime()`？

<details>
<summary>答案</summary>

`_text_input_active` 是模块级全局变量，测试共享同一个进程。如果某个测试把它设成 `True` 后失败、没复位，下一个测试就会在脏状态下开始，导致顺序依赖。`tearDown` 在每个测试后复位，保证隔离。

</details>

**Q3.** 在 dummy 驱动下，为什么 `detach_ime()` 返回 `False`？测试为什么不该断言它返回 `True`？

<details>
<summary>答案</summary>

dummy 驱动没有真实窗口句柄，`_get_hwnd()` 返回 `None`，`detach_ime()` 在拿句柄那一步就返回 `False`；非 Windows 平台更是直接返回。断言 `True` 会让测试只能在特定 Windows 环境通过。应该断言 `_text_input_active` 的状态。

</details>

**Q4.** 如果删掉 `detach_ime()` 里的 `_text_input_active` 判断，会发生什么？

<details>
<summary>答案</summary>

输入框打开时，窗口重新获得焦点会触发 `WINDOWFOCUSGAINED` → `detach_ime()`，输入法被摘掉，玩家打不出中文。`test_focus_event_does_not_detach_while_typing` 会失败（`detach_ime()` 返回 `True`，状态也可能被改）。

</details>

**Q5.** 为什么 `test_enable_then_disable` 开头要先 `disable_ime()`？

<details>
<summary>答案</summary>

为了让测试不依赖上一个测试留下的状态。先显式把状态设成 `False`，再开始"开 → 关"的验证，测试单独跑和整组跑结果一致。这是"测试自己准备前提"的原则。

</details>

---

## 10. 一页速查

```text
tests/test_input.py 的职责：
  只测输入法开关的状态机，不测 Win32 是否真的生效

两个状态：
  _text_input_active = False   普通游玩，detach 允许
  _text_input_active = True    输入框打开，detach 必须 no-op

四个用例：
  prepare_input()        → False
  enable → disable       → True → False
  enable + detach_ime()  → detach 返回 False，状态仍 True
  place_ime_window(Rect) → 不抛异常

环境：
  SDL_VIDEODRIVER=dummy 必须在 import pygame 前
  pygame.init() + set_mode(64,64) 让文本输入 API 可用

隔离：
  tearDown → disable_ime()  每个测试后复位全局标志

跑：
  .\.venv\Scripts\python -m unittest tests.test_input -v

坑：
  - 测试顺序依赖（全局标志）
  - dummy 下断言 detach 返回 True
  - 忘记 try/finally / tearDown
  - 直接改 _text_input_active 准备状态
```

---

上一篇：[`15-tests-test_dialogue.md`](15-tests-test_dialogue.md) · 下一篇：[`17-package-init.md`](17-package-init.md)——两个只有一行的 `__init__.py` 到底在干什么。
