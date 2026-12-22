# `game/platform_input.py`：把中文输入法从游戏窗口上摘下来，打字时再挂回去

> 文件位置：`game/platform_input.py` · 169 行 · 难度：★★★☆☆
>
> 前置阅读：[`01-main.md`](01-main.md)（启动顺序、事件循环）。第 12 篇 [`12-game-world.md`](12-game-world.md) 可以稍后再看，本篇不依赖它。
>
> 读完后你应该能回答：
> - 为什么 "WASD 全没反应，但 F3 还能用" 这条线索能指向输入法，而不是死机？
> - `stop_text_input()` 和 `ImmAssociateContext()` 各管什么？为什么两层都要？
> - 为什么窗口重新获得焦点时要再摘一次输入法？
> - 自由输入框打开时，`enable_ime()` / `disable_ime()` / `place_ime_window()` 分别在哪调用，WASD 又该怎么处理？
> - `SDL_IME_SHOW_UI=1` 和 `SDL_IME_SHOW_UI=0` 有什么区别？

---

## 0. 一句话定位

**`platform_input.py` 是一个平台适配层：玩游戏时确保 Windows 中文输入法不会截走键盘事件；打开对话框自由输入框时，又能把输入法安全地还回这个窗口，退出输入框后再摘掉。**

它不处理按键逻辑，不判断"按 W 该往哪走"，也不碰游戏循环。它只做一件事：**管理"这个窗口现在要不要接收文本输入"这个开关**。

删掉它会怎样？游戏仍然能启动、能画、能跑主循环；但在 Windows 中文输入法开启时，`WASD`、`E`、`H` 可能全部失灵，方向键被拿去做候选词选择，玩家会以为游戏卡死了。

---

## 1. 它在整个游戏里的位置

```
main.py
  │
  ├─ pygame.init()
  ├─ pygame.display.set_mode(...) ──────► 这时才有真正的窗口句柄 HWND
  │
  ├─ prepare_input() ───────────────────► disable_ime()
  │                                         ├─ pygame.key.stop_text_input()
  │                                         └─ detach_ime()
  │                                              └─ imm32.ImmAssociateContext(hwnd, NULL)
  │
  ├─ World()                              （游戏对象，不直接管输入法）
  │
  └─ while running:
       ├─ WINDOWFOCUSGAINED ─────────────► detach_ime()   （切回来再摘一次；输入中自动 no-op）
       ├─ world.handle_event(event) ─────► 对话框打开时所有事件交给 DialogueBox
       └─ world.update(dt, keys)

对话框里按 T / Enter 打开自由输入框（DialogueBox.open_input）：
  1. place_ime_window(input_rect) ──────► pygame.key.set_text_input_rect(rect)
  2. enable_ime() ──────────────────────► pygame.key.start_text_input()
                                          └─ imm32.ImmAssociateContextEx(hwnd, NULL, IACE_DEFAULT)
  3. place_ime_window(input_rect) ──────► 开始文本输入后再补一次位置

发送 / 取消 / 关闭对话框（DialogueBox._end_input）：
  disable_ime() ────────────────────────► pygame.key.stop_text_input()
                                          └─ detach_ime()
```

一句话概括数据流：**窗口创建 → 摘输入法 → 主循环收键；窗口重新聚焦 → 再摘一次；需要打字 → 临时还回去；退出输入框 → 再摘掉。**

---

## 2. 读之前必须懂的 6 个概念

### 2.1 窗口句柄（HWND）

Windows 里每个窗口都有一个整数编号，叫 **HWND**（window handle）。Win32 API 不认识"pygame 的 Surface"，只认识这个编号。

pygame 把编号藏在 `pygame.display.get_wm_info()` 返回的字典里，键名是 `"window"`。所以代码必须：

1. 先 `set_mode()` 创建窗口；
2. 再调 `get_wm_info()` 拿 `HWND`；
3. 才能把 `HWND` 交给输入法 API。

**顺序反了就拿不到句柄**，这是本篇第一个大坑。

### 2.2 输入法上下文（IME context）

中文输入法不是"一个全局键盘过滤器"，而是**附着在某个窗口上的一个上下文**。你在记事本里打字，输入法附着在记事本窗口；切到游戏，它也可能附着到游戏窗口。

附着的后果：

- 你按 `W`，输入法认为你在输入拼音 `w`，于是进入候选状态，按键不再作为 `KEYDOWN` 发给游戏；
- 你按方向键，输入法拿它在候选词之间移动；
- 你按第一次 `Esc`，输入法认为你要取消这次拼音，于是只取消候选，不把 `Esc` 交给游戏。

Win32 提供 `ImmAssociateContext(hwnd, NULL)`：把"输入法上下文"和这个窗口的关联断开。**只影响这个窗口**，不会把整个系统的中文输入法关掉。

### 2.3 SDL 的文本输入开关

pygame 底层是 SDL。SDL 自己也有一个"要不要接收文本输入"的开关：

- `pygame.key.start_text_input()`：开始接收 `TEXTINPUT` / `TEXTEDITING` 事件；
- `pygame.key.stop_text_input()`：停止接收，输入法也不应该再弹候选框。

这和 Win32 的 `ImmAssociateContext` 是**两个层次**：一个在 SDL 层，一个在 Windows 窗口层。本篇两个都做，是"双保险"。

### 2.4 `ctypes`、`WinDLL`、`argtypes` / `restype`

Python 不能直接调用 C 函数。`ctypes` 是标准库里的"外部函数接口"：

```python
imm32 = ctypes.WinDLL("imm32")          # 打开 imm32.dll
imm32.ImmAssociateContext.argtypes = [wintypes.HWND, wintypes.HANDLE]
imm32.ImmAssociateContext.restype = wintypes.HANDLE
imm32.ImmAssociateContext(hwnd, None)   # 真正调用
```

- `argtypes` 告诉 ctypes 每个参数是什么 C 类型，避免 64 位下把指针截断；
- `restype` 告诉它返回值是什么类型；
- `WinDLL` 只在 Windows 上存在，Mac/Linux 上访问它会出错。

### 2.5 窗口焦点事件

`pygame.WINDOWFOCUSGAINED` 表示"窗口重新获得了键盘焦点"——你 Alt+Tab 切走再切回来时会触发。

为什么它重要？因为 **SDL / Windows 可能在窗口重新激活时把输入法上下文又挂回去**。如果只在启动时摘一次，切出去喝口水再回来，`WASD` 又死了。所以 `main.py:127-128` 在每次焦点事件里再调一次 `detach_ime()`。如果此刻正在自由输入，`_text_input_active` 为真，`detach_ime()` 会直接返回 `False`，输入法不会被误摘。

### 2.6 平台守卫

`sys.platform` 在 Windows 上是 `"win32"`，在 macOS 上是 `"darwin"`，在 Linux 上是 `"linux"`。

`imm32.dll` 是 Windows 独有的。代码在入口处写：

```python
if sys.platform != "win32" or _text_input_active:
    return False
```

这样 Mac/Linux 上根本不会尝试加载 `imm32`，也不需要为了"让代码能跑"而写一堆空的 Windows 分支。

---

## 3. 代码地图

| 行号 | 内容 | 一句话 |
| --- | --- | --- |
| 1–45 | 模块 docstring | bug 报告、根因、平时做法、自由输入框怎么按需开关输入法 |
| 47–51 | import | `sys` + `pygame`，`ctypes` 延迟到函数内部再导入 |
| 53–59 | 常量与状态 | `IACE_DEFAULT = 0x0010`；`_text_input_active` 表示是否在输入 |
| 62–68 | `_get_hwnd()` | 从 pygame 拿 Windows 窗口句柄，失败返回 `None` |
| 71–101 | `detach_ime()` | 把输入法从窗口上摘下来；输入中则 no-op |
| 104–140 | `enable_ime()` | 打开输入框时：开 SDL 文本输入 + 挂回输入法 |
| 143–153 | `disable_ime()` | 关闭输入框时：关 SDL 文本输入 + 摘掉输入法 |
| 156–161 | `place_ime_window()` | 把候选框放到输入框附近 |
| 164–169 | `prepare_input()` | 启动入口，等价于 `disable_ime()` |

---

## 4. 逐段讲解

### 4.1 第 1–45 行：文件开头的 docstring 就是一份 bug 报告

这段字符串不是普通注释，而是模块的 `__doc__`。它按"症状 → 原因 → 当前做法 → 自由输入框怎么开关输入法"组织，信息密度很高：

```
症状
----
游戏看起来像死机：
- WASD / E / H 都没反应；
- 方向键也不动了（被输入法拿去选词）；
- 按第一次 Esc 只是取消输入法，按第二次 Esc 才真的退出游戏；
- 按 F3 这类功能键却有时能用（输入法通常不拦截功能键）。
```

后半段还写明了自由输入框的调用顺序：打开时 `place_ime_window → enable_ime → place_ime_window`，事件循环里消费 `TEXTINPUT` / `TEXTEDITING`，发送、取消或关闭时 `disable_ime()`；并提醒 `SDL_IME_SHOW_UI=1` 必须在 pygame 初始化前设置。

这段值得反复读，因为它把"用户看到的现象"翻译成了"程序内部的事件流向"：

| 症状 | 说明什么 |
| --- | --- |
| `WASD` / `E` / `H` 都没反应 | 字母键在到达 pygame 之前就被截走了 |
| 方向键也不动 | 方向键被输入法拿去做候选词选择 |
| 第一次 `Esc` 只取消输入法 | 游戏根本没收到第一个 `Esc`，第二个才收到 |
| `F3` 有时能用 | **主循环还活着，窗口也有焦点，只是部分按键被拦截** |

最后一条是诊断的关键。

### 4.2 为什么 F3 这条线索能定位到输入法

先把几种"键盘没反应"分开：

| 现象 | 更可能的原因 |
| --- | --- |
| 所有键都没反应，窗口标题栏也变灰 | 窗口失去焦点 |
| 所有键都没反应，F3 也没反应，画面不动 | 主循环卡死 / 崩溃 |
| 字母键没反应，方向键乱跳，**F3 正常** | 输入法截获了字母和方向键 |
| 只有 `E` 不灵，走路正常 | 游戏逻辑问题（附近没有 NPC） |
| 只有某个键不灵 | 键位映射或键盘硬件 |

`F3` 是功能键（F1–F12）。中文输入法通常不把功能键当成拼音输入的一部分，所以它还能穿透到游戏。**F3 能用，说明事件循环、窗口焦点、pygame 事件分发都是好的**；坏掉的只是"字母键和方向键"这一类会被输入法接管的键。这个组合几乎就是输入法的指纹。

同样的道理，第一次 `Esc` 只取消候选、第二次才退出，也说明"游戏收到的事件"和"你按下的键"之间隔了一层输入法。

`main.py:40` 的 `SDL_IME_SHOW_UI=1` 是另一回事：SDL 文档里这个提示的默认值是 `"0"`（不显示原生候选框），只控制**候选框 UI 显不显示**，并不会阻止输入法截键。现在游戏需要能打中文，所以在初始化前把它设成 `"1"`；平时输入法已经从窗口摘掉，所以不会乱弹候选框，只有自由输入框打开、`enable_ime()` 把输入法挂回来时才会看到系统候选框。阻止输入法截键靠的仍然是本篇下面两层（SDL 文本输入开关 + Win32 IME 关联）。

### 4.3 第 47–59 行：导入、常量和唯一的状态

```python
from __future__ import annotations

import sys

import pygame

IACE_DEFAULT = 0x0010

_text_input_active = False
```

三个细节：

1. **`ctypes` 没有写在文件顶部**，而是等到 `detach_ime()` / `enable_ime()` 内部才 `import ctypes`。这样在 Mac/Linux 上、或者只是 `import game.platform_input` 时，不会去碰 Windows 专属模块。
2. `IACE_DEFAULT = 0x0010` 是 Win32 文档里的常量，表示"恢复窗口的默认输入法上下文"。用十六进制写，方便和文档对照。
3. `_text_input_active` 是**模块级全局变量**。整个进程只有一个值，所有函数共享。它记录的不是"输入法有没有真的挂上"，而是"游戏逻辑上是不是处于输入框打开状态"。

这个全局变量很小，但它是整个状态机的核心。`tests/test_input.py` 里的 `InputSwitchTests` 测的也正是它，后面的 `DialogueInputTests` 再验证 `DialogueBox` 是否在正确的时机调用 `enable_ime()` / `disable_ime()`。

### 4.4 第 62–68 行：拿窗口句柄，失败也不抛异常

```python
def _get_hwnd():
    """拿到 Windows 窗口句柄；拿不到就返回 None。"""
    try:
        return pygame.display.get_wm_info().get("window")
    except Exception:
        return None
```

为什么整段包在 `try` 里？

- 还没 `set_mode()` 时，`get_wm_info()` 可能直接报错；
- 在 dummy 视频驱动（测试、截图模式）下，没有真实窗口，字典里可能没有 `"window"`；
- 某些平台返回的结构不一样。

这三种情况都不应该让游戏崩溃。**拿不到句柄就返回 `None`，让上层决定怎么降级。**

注意 `.get("window")` 用的是 `get` 而不是 `["window"]`：键不存在时返回 `None`，不会抛 `KeyError`。

### 4.5 第 71–101 行：`detach_ime()`——把输入法摘下来

```python
def detach_ime() -> bool:
    if sys.platform != "win32" or _text_input_active:
        return False

    try:
        import ctypes
        from ctypes import wintypes

        hwnd = _get_hwnd()
        if not hwnd:
            return False

        imm32 = ctypes.WinDLL("imm32")
        imm32.ImmAssociateContext.argtypes = [wintypes.HWND, wintypes.HANDLE]
        imm32.ImmAssociateContext.restype = wintypes.HANDLE
        imm32.ImmAssociateContext(hwnd, None)
        return True
    except Exception as exc:
        print(f"[warn] 关闭输入法关联失败（不影响游戏）：{exc}")
        return False
```

逐层看：

**① 两个提前返回**

- `sys.platform != "win32"`：不是 Windows，直接跳过；
- `_text_input_active`：当前正在用输入框，**不能摘**，否则玩家打不出中文。

第二条件非常重要。窗口重新获得焦点时，`main.py` 会无条件调用 `detach_ime()`；如果正好输入框开着，这一调用必须是空操作。这就是"输入中 detach 必须 no-op"的由来。自由输入框打开时，`DialogueBox.open_input()` 会调用 `enable_ime()` 把 `_text_input_active` 设成 `True`，正好享受这层保护。

**② 懒加载 `ctypes`**

`import ctypes` 和 `from ctypes import wintypes` 都放在函数里。Windows 上第一次调用会付出一点导入成本，之后 Python 会缓存模块，成本可以忽略；非 Windows 上则永远不会执行。

**③ 拿句柄**

`if not hwnd` 同时处理 `None` 和 `0`。dummy 驱动下这里通常就会返回 `False`，所以 `main.py --screenshot` 不会崩。

**④ 声明函数签名**

```python
imm32.ImmAssociateContext.argtypes = [wintypes.HWND, wintypes.HANDLE]
imm32.ImmAssociateContext.restype = wintypes.HANDLE
```

不声明也能跑，但在 64 位 Python 上，ctypes 默认把参数当 `int` 处理，`HWND` 这种指针宽度可能被截断，导致调用失败或行为诡异。**显式声明是 Win32 互操作的基本功。**

**⑤ 传 `None` 就是传 `NULL`**

```python
imm32.ImmAssociateContext(hwnd, None)
```

第二个参数是新的输入法上下文；传 `NULL` 表示"这个窗口不要关联任何输入法"。函数返回值是**原来的上下文句柄**，本篇没有保存它，因为后面恢复时用的是 `IACE_DEFAULT`。

**⑥ 失败只警告**

```python
except Exception as exc:
    print(f"[warn] 关闭输入法关联失败（不影响游戏）：{exc}")
    return False
```

输入法处理是"锦上添花"，不是游戏运行的必要条件。失败时最多按键体验差一点，不能因此让主循环挂掉。

**⑦ 返回 `True` 的含义**

`True` 只表示"Win32 调用真的执行了"，**不保证输入法一定被摘掉**（不同输入法实现可能有差异）。`main.py:111-114` 用它来决定打印哪一行启动提示：

```python
if ime_detached:
    print("输入法：已从游戏窗口分离（Windows）")
elif sys.platform == "win32":
    print("输入法：未能自动分离；按键无反应时请按 Shift 切到英文输入")
```

### 4.6 第 104–140 行：`enable_ime()`——把输入法还回来

```python
def enable_ime() -> bool:
    global _text_input_active
    _text_input_active = True

    try:
        pygame.key.start_text_input()
    except Exception:
        pass

    if sys.platform != "win32":
        return False

    try:
        import ctypes
        from ctypes import wintypes

        hwnd = _get_hwnd()
        if not hwnd:
            return False

        imm32 = ctypes.WinDLL("imm32")
        imm32.ImmAssociateContextEx.argtypes = [
            wintypes.HWND,
            wintypes.HANDLE,
            wintypes.DWORD,
        ]
        imm32.ImmAssociateContextEx.restype = wintypes.BOOL
        imm32.ImmAssociateContextEx(hwnd, None, IACE_DEFAULT)
        return True
    except Exception as exc:
        print(f"[warn] 恢复输入法失败（不影响游戏）：{exc}")
        return False
```

和 `detach_ime()` 对照着看：

| 步骤 | detach | enable |
| --- | --- | --- |
| 改状态 | 不改（由 `disable_ime` 改） | 先设 `True` |
| SDL 层 | 由 `disable_ime` 调 `stop_text_input` | 调 `start_text_input` |
| Win32 API | `ImmAssociateContext(hwnd, NULL)` | `ImmAssociateContextEx(hwnd, NULL, IACE_DEFAULT)` |
| 失败时 | 返回 `False` | 返回 `False` |
| 非 Windows | 直接返回 `False` | 仍然会开 SDL 文本输入，然后返回 `False` |

几个容易误解的点：

1. **状态先改，API 后调。** 即使 Win32 调用失败，`_text_input_active` 也是 `True`。这表示"游戏认为现在处于输入模式"，SDL 文本输入也确实开了。状态和"Windows 输入法是否真的挂上"不是一回事。
2. **非 Windows 也会 `start_text_input()`。** Mac/Linux 上虽然没有 `imm32`，但 SDL 的文本输入是跨平台的，所以先开 SDL，再因平台不符返回 `False`。
3. **用的是 `ImmAssociateContextEx(..., IACE_DEFAULT)`，不是 `ImmAssociateContext(hwnd, 某个保存的句柄)`。** 后者需要提前保存原上下文，代码更复杂；`IACE_DEFAULT` 让系统恢复默认上下文，足够本作用。
4. `restype = wintypes.BOOL`：这个 API 返回成功/失败，不是句柄。

### 4.7 第 143–153 行：`disable_ime()`——顺序就是逻辑

```python
def disable_ime() -> bool:
    global _text_input_active
    _text_input_active = False

    try:
        pygame.key.stop_text_input()
    except Exception:
        pass

    return detach_ime()
```

注意顺序：**先把 `_text_input_active` 设为 `False`，再调用 `detach_ime()`。**

如果反过来写：

```python
result = detach_ime()      # 此时 _text_input_active 还是 True
_text_input_active = False
```

`detach_ime()` 会在第一行判断 `_text_input_active` 为真，直接返回 `False`，输入法根本不会被摘掉。**关闭输入框看起来成功了，实际上没关。** 这类"顺序即逻辑"的 bug 很难靠读代码一眼发现，测试里专门有一个用例盯着它。

`stop_text_input()` 包 `try` 是因为：没有初始化显示、或者 SDL 版本不支持时，它可能抛异常；关闭输入框不应该因此失败。

最后 `detach_ime()` 的返回值被原样返回，所以 `disable_ime()` / `prepare_input()` 的布尔值含义和 `detach_ime()` 一致：**是否真的执行了 Win32 摘除**。

### 4.8 第 156–161 行：`place_ime_window()`——候选框别跑到屏幕左上角

```python
def place_ime_window(rect: pygame.Rect) -> None:
    """让输入法候选框出现在输入框附近，而不是屏幕左上角。"""
    try:
        pygame.key.set_text_input_rect(rect)
    except Exception:
        pass
```

`set_text_input_rect` 是 SDL 的提示：告诉输入法"文本光标大概在这个矩形里"，输入法据此决定候选框位置。

它只是**提示**，不是强制。不同输入法、不同 DPI 缩放下位置可能仍有偏差。失败也完全不影响游戏，所以整段吞掉异常。

现在它由 `DialogueBox.open_input()` 调用。调用顺序是先 `place_ime_window(self.input_rect())`，再 `enable_ime()`，再补一次 `place_ime_window(self.input_rect())`：SDL 文档建议先设置文本输入矩形再开启文本输入，而有些平台要等文本输入开启后才接受位置，所以干脆前后各设一次。`input_rect()` 返回输入框文字区域的屏幕矩形（`panel.x + 34, panel.bottom - 106, panel.width - 68, 28`），候选框就会贴近输入框，而不是跑到屏幕左上角。

### 4.9 第 164–169 行：`prepare_input()`——启动时的一行封装

```python
def prepare_input() -> bool:
    return disable_ime()
```

为什么不直接叫 `disable_ime()`？因为**调用点的语义不同**：

- 启动时叫 `prepare_input()`，读代码的人知道"这是在准备输入环境"；
- 输入框关闭时叫 `disable_ime()`，语义是"结束输入模式"。

实现上完全一样。这种"薄封装"在平台适配层很常见：给不同场景一个更准确的名字，同时保留唯一的实现。

`main.py:93` 保存返回值，只用于启动日志，不影响后续流程。

### 4.10 四个常见坑

**坑 1：在 `set_mode()` 之前调用。**

此时没有 `HWND`，`_get_hwnd()` 返回 `None`，`detach_ime()` 静默返回 `False`。游戏能跑，但输入法照吃按键。启动日志会显示"未能自动分离"，这是最重要的排查线索。

**坑 2：把"摘输入法"理解成"全局禁用输入法"。**

`ImmAssociateContext` 只改**当前窗口**的关联。你在浏览器、记事本里仍然可以正常打中文。代码也不会切换键盘布局，玩家的中/英文状态不变。

**坑 3：窗口重新聚焦后忘记再摘。**

Alt+Tab 回来，SDL 可能把输入法挂回去。`main.py:127-128` 的 `WINDOWFOCUSGAINED` 分支就是补这一刀。如果你以后自己重写主循环，别忘了它。输入框打开时这一刀会被 `_text_input_active` 自动挡掉。

**坑 4：在 Mac/Linux 上强行调 `imm32`。**

`ctypes.WinDLL` 在非 Windows 上不存在；即使被 `try` 捕获，也会每次焦点事件打印一条警告，污染日志。`sys.platform` 守卫要在最前面，而不是靠异常兜底。

还有一个不那么明显、但值得知道的坑：**输入框打开期间，`WINDOWFOCUSGAINED` 仍然会触发。** 如果 `detach_ime()` 里没有 `_text_input_active` 判断，玩家切出去再切回来，输入法就被摘了，中文打不出来。这正是 `tests/test_input.py` 第三个用例守的行为。

---

## 5. 关键函数逐个拆

### `_get_hwnd() -> int | None`

| 项目 | 说明 |
| --- | --- |
| 输入 | 无（读 pygame 全局显示状态） |
| 输出 | Windows 窗口句柄；拿不到返回 `None` |
| 副作用 | 无 |
| 边界 | 未 `set_mode()`、dummy 驱动、非 Windows 都可能返回 `None` |
| 谁调用 | `detach_ime()`、`enable_ime()` |

### `detach_ime() -> bool`

| 项目 | 说明 |
| --- | --- |
| 作用 | 断开当前窗口与输入法上下文的关联 |
| 返回 | 真的执行了 Win32 调用返回 `True`；其他系统、无句柄、异常、正在输入返回 `False` |
| 副作用 | 修改窗口的 IME 关联；失败时打印警告 |
| 幂等性 | 重复调用安全；已经断开时再传 `NULL` 不会出错 |
| 关键守卫 | `sys.platform != "win32" or _text_input_active` |
| 谁调用 | `prepare_input()` 间接、`disable_ime()`、`main.py` 的焦点事件 |

### `enable_ime() -> bool`

| 项目 | 说明 |
| --- | --- |
| 作用 | 进入"允许文本输入"状态 |
| 返回 | Windows 上成功挂回输入法返回 `True`；非 Windows、无句柄、异常返回 `False` |
| 副作用 | 设置 `_text_input_active = True`；调 `start_text_input()`；可能打印警告 |
| 边界 | 即使返回 `False`，SDL 文本输入可能已经打开 |
| 谁调用 | `DialogueBox.open_input()`（自由输入框打开时）；`tests/test_input.py` |

### `disable_ime() -> bool`

| 项目 | 说明 |
| --- | --- |
| 作用 | 退出"允许文本输入"状态 |
| 返回 | 同 `detach_ime()` |
| 副作用 | 设置 `_text_input_active = False`；调 `stop_text_input()`；摘输入法 |
| 关键点 | **必须先清标志，再 `detach_ime()`** |
| 谁调用 | `prepare_input()`、`DialogueBox._end_input()`（发送/取消/关闭对话框）、`tests/test_input.py` 的 `tearDown` |

### `place_ime_window(rect) -> None`

| 项目 | 说明 |
| --- | --- |
| 输入 | 一个 `pygame.Rect`，表示文本光标/输入框的位置 |
| 输出 | 无 |
| 副作用 | 调 `set_text_input_rect`，失败静默 |
| 边界 | dummy 驱动下没有实际意义，但不能抛异常 |
| 谁调用 | `DialogueBox.open_input()`（打开输入框时前后各调一次） |

### `prepare_input() -> bool`

| 项目 | 说明 |
| --- | --- |
| 作用 | 启动时关闭文本输入和 Windows 输入法 |
| 返回 | 同 `disable_ime()` |
| 调用时机 | `pygame.display.set_mode()` 之后、进入主循环之前 |
| 为什么单独存在 | 给"启动准备"一个明确的名字 |

---

## 6. 和其他文件的配合

### 6.1 和 `main.py`

| 位置 | 代码 | 作用 |
| --- | --- | --- |
| `main.py:40` | `SDL_IME_SHOW_UI=1` | 允许显示系统候选框（默认 `"0"` 会隐藏）；**不能**阻止输入法截键 |
| `main.py:90` | `set_mode()` | 创建窗口，之后才有 `HWND` |
| `main.py:93` | `prepare_input()` | 启动时摘输入法，保存返回值 |
| `main.py:111-114` | 启动日志 | 根据返回值提示用户；启动提示里也列出了 `T/Enter 自由输入` |
| `main.py:127-128` | `WINDOWFOCUSGAINED` | 切回窗口时再摘一次（输入中自动 no-op） |

`main.py` 是唯一调用 `detach_ime()` 和 `prepare_input()` 的地方；打开/关闭自由输入框时，调用 `enable_ime()` / `disable_ime()` / `place_ime_window()` 的是 `game/ui.py` 的 `DialogueBox`。`platform_input` 不知道 `World` 或 `DialogueBox` 的存在，也不知道游戏规则。

### 6.2 和 `game/ui.py`、`game/world.py`

`world.py` **不直接导入** `platform_input`。它在 `handle_event` 里，当对话框可见时把所有事件交给 `DialogueBox.handle_event`：

```python
if self.dialogue_box.visible:
    action = self.dialogue_box.handle_event(event)
    ...
```

`game/ui.py` 才是真正持有输入法开关的地方：

- 按 `T` / `Enter` → `open_input()` → `place_ime_window()` → `enable_ime()` → 再 `place_ime_window()`；
- 输入模式下 `TEXTINPUT` 交给 `_append_text()`，`TEXTEDITING` 交给 `_set_composition()`；
- `Enter` 提交或 `Esc` 取消 → `_end_input()` → `disable_ime()`；
- `set_pending()` / `open()` / `close()` 也会调用 `_end_input()`，保证离开输入状态时输入法一定被摘掉；
- 输入模式下 `handle_key` 只处理 `Esc` / `Enter` / `Backspace`，其余按键留给输入法，不会被当成选项或移动。

如果输入法把 `Esc` 吃掉了，`world.handle_event` 根本收不到这个事件。**这就是"输入法问题"和"游戏逻辑问题"的分界线**：`world.py` 不需要为输入法写任何特殊分支。

### 6.3 和 `tests/test_input.py`

测试分两层，但都不验证 Win32 是否真的生效：

1. `InputSwitchTests` 测 `platform_input` 状态机：
   - `prepare_input()` 后 `_text_input_active is False`；
   - `enable_ime()` → `True`，`disable_ime()` → `False`；
   - 输入中 `detach_ime()` 必须返回 `False` 且不改状态；
   - `place_ime_window(Rect)` 不抛异常。
2. `DialogueInputTests` 用 `DialogueBox` / `World` 测自由输入接线：
   - 按 `T` 打开输入框后 `enable_ime()` 生效，`TEXTINPUT` 累积文字，`Enter` 返回 `("say", text)` 且 `disable_ime()` 生效；
   - `TEXTEDITING` 拼写期间 `Backspace` / `Enter` 不误删、不发送；`Esc` 先取消拼写再退出输入框；
   - 草稿过滤换行并限制 80 字；打完字前按 `T` 先补全、不打开输入框；
   - `World.handle_event` 把 `TEXTINPUT` + `Enter` 路由到 `_start_reply()`。

原因在 `tests/test_input.py:3-5` 写得很清楚：真实窗口在 CI 上没有，测不了 Win32；但状态机错了，玩家会遇到"该关没关"或"该开没开"两种相反的问题。

### 6.4 和 SDL 环境变量的分工

| 手段 | 管什么 | 能不能阻止字母键被吃 |
| --- | --- | --- |
| `SDL_IME_SHOW_UI=1`（默认 `"0"` 不显示） | 原生候选框 UI 是否允许显示 | 不能 |
| `stop_text_input()` | SDL 文本输入事件 | 大部分情况能，但不一定管到 Win32 层 |
| `ImmAssociateContext(hwnd, NULL)` | Windows 窗口的 IME 关联 | 能，针对本窗口 |

三者不是重复，而是不同层。少任何一层，都可能在某种输入法/系统组合下漏掉；而 `SDL_IME_SHOW_UI=1` 决定了"把输入法挂回来之后，玩家能不能看见候选框"。

### 6.5 实际的自由输入框接线

当前项目已经接好了，`enable_ime()` / `disable_ime()` / `place_ime_window()` 的调用者就是 `DialogueBox`：

```python
# 1. 打开输入框（DialogueBox.open_input）
platform_input.place_ime_window(self.input_rect())
platform_input.enable_ime()
platform_input.place_ime_window(self.input_rect())

# 2. 事件循环里（World.handle_event -> DialogueBox.handle_event）
if self.state.input_active:
    if event.type == pygame.TEXTINPUT:
        self._append_text(event.text)       # 已上屏文字，过滤控制字符 + 80 字上限
    elif event.type == pygame.TEXTEDITING:
        self._set_composition(event.text)   # 正在拼的拼音，只用于显示

# 3. 输入框里的编辑键（DialogueBox._handle_input_key）
#    Esc：先清 composition，再按一次退出输入框
#    Enter：composition 非空时不发送；否则 strip() 后返回 ("say", text)
#    Backspace：composition 非空时不删；否则删最后一个已上屏字符

# 4. 退出输入框（DialogueBox._end_input）
if self.state.input_active:
    platform_input.disable_ime()
```

三个必须注意的点（这套实现都已经处理）：

1. **`TEXTEDITING` 是"正在输入、还没上屏"的拼音，不能直接拼进最终文本。** 只把 `TEXTINPUT` 的内容追加到 `input_text`；`TEXTEDITING` 只写进 `composition`，在输入框里用强调色显示，`TEXTINPUT` 到达时清空。
2. **输入框打开时，不要把 `WASD` 当移动。** `World.update` 在对话可见时已经冻结玩家；`World.handle_event` 又把事件全部交给 `DialogueBox`，普通字母键在输入模式下不会触发任何选项逻辑。
3. **`Esc` 的优先级。** 输入框打开时，第一个 `Esc` 只取消拼写或退出输入框（回到选项），不会直接走到"退出游戏"；`World.handle_event` 在对话框分支里直接 `return None`，不会继续走正常游玩分支。

---

## 7. 怎么调试 / 怎么跑

| 想看什么 | 怎么做 |
| --- | --- |
| 输入法有没有被摘掉 | 正常启动，看控制台是否打印"输入法：已从游戏窗口分离（Windows）" |
| 摘除失败 | Windows 上会打印"未能自动分离……"；先检查是不是在 `set_mode()` 之前调用的 |
| 游戏是不是还活着 | 按 `F3`。能切换红/黄/绿线框，说明主循环和焦点都正常 |
| 切窗口后是否复发 | Alt+Tab 切走再切回，立刻按 `WASD`；如果又失灵，检查 `WINDOWFOCUSGAINED` 分支 |
| dummy 驱动下是否安全 | `python main.py --screenshot shot.png`，应该正常出图、不崩 |
| 自由输入框有没有打开输入法 | 在对话框按 `T` 后敲拼音，应该看到系统候选框；`Esc` 取消后 `WASD` 应立刻恢复移动 |
| 候选框位置不对 | 看 `DialogueBox.input_rect()` 的矩形，或检查 `main.py` 是否在初始化前设了 `SDL_IME_SHOW_UI=1` |
| 具体拿到了什么句柄 | 临时在 `_get_hwnd()` 里 `print(hwnd)`；真实窗口下应是一个非零整数 |
| Win32 调用是否真的执行 | 临时在 `ImmAssociateContext(...)` 前后打印；注意别把 `print` 留在热路径 |

两个环境相关的小提示：

- PowerShell 里看到 `[warn]` 中文变成乱码，是控制台编码问题，不是代码问题。可以临时 `chcp 65001`，或设置 `$env:PYTHONIOENCODING="utf-8"`。
- 在远程桌面、虚拟机、不同输入法（微软拼音、搜狗等）下，表现可能有差异。这段代码用的是标准 IMM32 接口，不针对某个具体输入法做 hook。

跑相关测试：

```powershell
cd C:\Users\qqh\PygameFishmanTown
.\.venv\Scripts\python -m unittest tests.test_input -v
```

---

## 8. 动手改一改

### 练习 1（简单）：加一个 `--keep-ime` 开关，亲眼看看 bug

在 `main.py` 的 `parse_args()` 里加：

```python
parser.add_argument("--keep-ime", action="store_true", help="不摘输入法（用于复现按键被吃）")
```

然后在 `main()` 里：

```python
ime_detached = False if args.keep_ime else prepare_input()
```

用中文输入法启动 `python main.py --keep-ime`，按 `WASD`，再按 `F3`。你应该能复现"人物不动但调试层能开"的现象。这个练习的价值是：**让你亲手确认 F3 线索的含义**。

### 练习 2（中等）：给状态机加一个只读查询函数

现在测试直接读 `platform_input._text_input_active`，这是私有变量，改名就会把测试弄坏。加一个公开函数：

```python
def text_input_active() -> bool:
    """当前是否处于输入框打开状态（只读）。"""
    return _text_input_active
```

然后把 `tests/test_input.py` 里读 `platform_input._text_input_active` 的断言都换成 `platform_input.text_input_active()`。思考：为什么返回 `bool` 而不是直接返回全局变量？因为布尔值是不可变的，调用方拿到后无法反向修改内部状态。

### 练习 3（进阶）：给现有自由输入框加"输入中"光标定位

现有实现已经在 `DialogueBox` 里把 `enable_ime` / `disable_ime` / `place_ime_window` 用起来了。试着改 `DialogueBox.input_rect()`，让候选框跟着**光标实际位置**移动：先用 `text_font.size(...)` 算出最后一行文字的宽度，再返回以光标为中心的 `Rect`。提示：`open_input()` 只在打开输入框时调用一次 `place_ime_window`；如果想让候选框随输入更新，可以在 `_append_text()` / `_set_composition()` 里也调用它，但注意不要每次按键都重开输入法。

做完后你会发现：**真正难的不是调 API，而是"什么时候该开、什么时候该关、谁来消费这个按键"这三件事。** 这也解释了为什么本篇把状态机单独抽出来测试。

### 改完之后：一个重构方向

现在的实现把"状态机"和"Win32 调用"写在同一个函数里。想更容易测试，可以拆成两层：

```python
class ImeBackend(Protocol):
    def detach(self, hwnd) -> bool: ...
    def attach(self, hwnd) -> bool: ...

class Win32ImeBackend:
    ...

class NullImeBackend:
    def detach(self, hwnd) -> bool: return False
    def attach(self, hwnd) -> bool: return False
```

`platform_input` 只负责 `_text_input_active` 的翻转和调用 backend；测试注入一个假的 backend，就能断言"输入中不调 detach""关闭时先调 stop 再调 detach"。这比直接读全局变量更接近真实行为，也不需要真实窗口。

另一个更小的改进：`ImmAssociateContext` 会返回原来的上下文句柄。如果想"原样恢复"而不是用 `IACE_DEFAULT`，可以把它存下来，在 `enable_ime()` 时传回去。代价是多一份需要维护的状态，而且窗口重建后旧句柄可能失效——对本作来说，`IACE_DEFAULT` 是更省事的选择。

---

## 9. 自测题

**Q1.** 玩家说"WASD 没反应，但按 F3 还能看到碰撞盒"。这条信息排除了哪些原因？指向什么？

<details>
<summary>答案</summary>

排除了：主循环卡死、窗口失去焦点、pygame 事件系统整体失效。因为 F3 能被游戏收到，说明循环在跑、窗口有焦点、事件分发正常。

指向：输入法只截获了字母键和方向键，功能键穿过去了。这正是中文输入法附着在窗口上的典型表现。

</details>

**Q2.** 已经有了 `stop_text_input()`，为什么还要调用 `ImmAssociateContext(hwnd, NULL)`？

<details>
<summary>答案</summary>

两者在不同层。`stop_text_input()` 是 SDL 层的开关，管 SDL 的文本输入事件和候选框；`ImmAssociateContext` 是 Win32 层，直接断开窗口与输入法上下文的关联。某些 Windows 输入法会在 SDL 之前截键，只关 SDL 不一定够。两层都做是双保险。

</details>

**Q3.** 为什么 `main.py` 在 `WINDOWFOCUSGAINED` 时还要再调一次 `detach_ime()`？

<details>
<summary>答案</summary>

窗口重新获得焦点时，SDL / Windows 可能把输入法上下文重新挂回窗口。只在启动时摘一次，Alt+Tab 回来后 `WASD` 会再次失灵。焦点事件里再摘一次，保证切回来仍然可玩。

</details>

**Q4.** 如果在 `pygame.display.set_mode()` 之前调用 `prepare_input()`，会发生什么？游戏会崩吗？

<details>
<summary>答案</summary>

不会崩。`_get_hwnd()` 拿不到窗口句柄，返回 `None`；`detach_ime()` 返回 `False`。但输入法没有被摘掉，按键仍可能被吃。启动日志会显示"未能自动分离"，这是排查线索。

</details>

**Q5.** `disable_ime()` 为什么必须先写 `_text_input_active = False`，再调用 `detach_ime()`？反过来会怎样？

<details>
<summary>答案</summary>

因为 `detach_ime()` 开头会检查 `_text_input_active`，为 `True` 就直接返回 `False`（输入中不允许摘）。如果先调 `detach_ime()`，此时标志还是 `True`，摘除被跳过；然后再把标志设为 `False`，结果就是"状态说已关闭，输入法其实还挂着"。

</details>

**Q6.** SDL 的 `SDL_IME_SHOW_UI` 默认值是多少？`main.py` 现在设成多少，为什么？

<details>
<summary>答案</summary>

默认是 `"0"`：SDL 不显示系统原生候选框。`main.py` 在导入 pygame / 创建窗口前设成 `"1"`，否则自由输入框打开、输入法挂回来以后，Windows 的拼音候选框不会出现。它只影响候选框是否显示，不能阻止输入法截键；防止平时 WASD 被吃靠的是 `stop_text_input()` + `ImmAssociateContext()`，以及平时把输入法摘掉、只在输入框打开时 `enable_ime()`。

</details>

---

## 10. 一页速查

```text
platform_input.py 的职责：
  管理"这个窗口要不要接收文本输入"，不处理游戏按键逻辑

启动顺序（不能乱）：
  set_mode() → prepare_input() → World() → 主循环

两层处理：
  SDL 层     stop_text_input() / start_text_input()
  Win32 层   ImmAssociateContext(hwnd, NULL)        摘
             ImmAssociateContextEx(hwnd, NULL, IACE_DEFAULT)  还

状态机：
  _text_input_active = False   普通游玩，允许 detach
  _text_input_active = True    输入框打开，detach 必须 no-op

四个函数：
  detach_ime()        摘；非 Windows / 输入中 / 无句柄 → False
  enable_ime()        开 SDL 文本输入 + 挂回 IME
  disable_ime()       清标志 → stop_text_input → detach_ime
  place_ime_window()  候选框位置提示，失败静默

焦点：
  WINDOWFOCUSGAINED → detach_ime()  （main.py:127-128；输入中自动 no-op）

自由输入框（DialogueBox）：
  open_input()  → place_ime_window → enable_ime → place_ime_window
  handle_event  → TEXTINPUT 追加 input_text；TEXTEDITING 写 composition
  _handle_input_key → Esc(先清拼写再退出) / Enter(strip 后提交) / Backspace
  _end_input()  → 若 input_active 则 disable_ime()，清空草稿与拼写

常见坑：
  - set_mode 之前调用，拿不到 HWND
  - 以为会全局禁用输入法（只影响本窗口）
  - 切回窗口后忘记再摘
  - Mac/Linux 上强行加载 imm32
  - 忘了在初始化前设 SDL_IME_SHOW_UI=1，候选框不显示
```

---

上一篇：[`12-game-world.md`](12-game-world.md) · 下一篇：[`14-tests-test_map.md`](14-tests-test_map.md)——用测试保证地图不会被改坏。（还提到了 `16-tests-test_input.md`：输入法开关与自由输入框测试。）
