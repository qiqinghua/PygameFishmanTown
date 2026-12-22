"""输入法处理：防止中文输入法把游戏按键"吃掉"。

症状
----
游戏看起来像死机：
- WASD / E / H 都没反应；
- 方向键也不动了（被输入法拿去选词）；
- 按第一次 Esc 只是取消输入法，按第二次 Esc 才真的退出游戏；
- 按 F3 这类功能键却有时能用（输入法通常不拦截功能键）。

原因
----
Windows 的中文输入法会附着在游戏窗口上。玩家一按字母键，输入法就进入
"拼音候选"状态，按键不再发给 pygame；方向键则被用来在候选词之间移动。

当前的做法
----------
1. `pygame.key.stop_text_input()`：告诉 SDL 这个窗口不需要文本输入，
   输入法就不会弹候选框。
2. Windows 上再用 `ImmAssociateContext(hwnd, NULL)` 把输入法从窗口上摘下来，
   这是 Win32 游戏常见的做法，只影响本窗口，不影响其他程序。

自由输入框怎么开关输入法？
--------------------------
平时用数字键 1/2/3 选话题，不需要打字，直接关掉输入法最省事。
玩家在对话框里按 T / Enter 打开自由输入框时（`game/ui.py` 的
`DialogueBox.open_input()`）：

    place_ime_window(input_rect)   # 先定位候选框，再开始文本输入
    enable_ime()
    place_ime_window(input_rect)   # 开始文本输入后再补一次，兼容不同平台

    # 事件循环里（World -> DialogueBox.handle_event）
    if event.type == pygame.TEXTINPUT:
        buffer += event.text
    elif event.type == pygame.TEXTEDITING:
        composition = event.text     # 正在拼写的拼音

    # 发送 / 取消 / 关闭对话框
    disable_ime()

注意：`main.py` 必须在 pygame 初始化（创建 SDL 窗口）前设置
`SDL_IME_SHOW_UI=1`，否则 Windows 输入法候选框会被隐藏。

这样"玩游戏时不被输入法吃键"和"需要时能打中文"可以同时成立。
"""

from __future__ import annotations

import sys

import pygame

# Win32：恢复窗口默认的输入法上下文。
# 文档：ImmAssociateContextEx(hwnd, NULL, IACE_DEFAULT)
IACE_DEFAULT = 0x0010

# 是否处于"正在使用输入框"的状态。
# 在输入框打开期间，焦点事件不应该再把输入法摘掉。
_text_input_active = False


def _get_hwnd():
    """拿到 Windows 窗口句柄；拿不到就返回 None。"""
    try:
        return pygame.display.get_wm_info().get("window")
    except Exception:
        return None


def detach_ime() -> bool:
    """把 Windows 输入法从当前游戏窗口上摘下来（只在没开输入框时生效）。

    必须在 `pygame.display.set_mode()` 之后调用，因为要先拿到窗口句柄。
    窗口重新获得焦点时 SDL 可能又把输入法挂回去，所以焦点事件里会再调一次。

    返回值：真的调用了 Win32 API 返回 True；其他系统、失败或正在输入时返回 False。
    """
    if sys.platform != "win32" or _text_input_active:
        return False

    try:
        import ctypes
        from ctypes import wintypes

        hwnd = _get_hwnd()
        if not hwnd:
            return False

        # 声明 ctypes 参数/返回类型，尤其避免 64 位窗口句柄被误截断。
        # HWND 是窗口句柄，HANDLE 是输入法上下文句柄。
        imm32 = ctypes.WinDLL("imm32")
        imm32.ImmAssociateContext.argtypes = [wintypes.HWND, wintypes.HANDLE]
        imm32.ImmAssociateContext.restype = wintypes.HANDLE
        # 第二个参数传 NULL：解除输入法和这个窗口的关联。
        imm32.ImmAssociateContext(hwnd, None)
        return True
    except Exception as exc:
        # 输入法处理失败不应该阻止游戏运行，最多是按键体验差一点。
        print(f"[warn] 关闭输入法关联失败（不影响游戏）：{exc}")
        return False


def enable_ime() -> bool:
    """打开输入框时调用：恢复 SDL 文本输入，并把 Windows 输入法挂回窗口。

    返回是否成功恢复了 Windows 输入法；其他系统会正常开启 SDL 文本输入。
    """
    # global 表示修改模块级状态，而不是创建同名局部变量。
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


def disable_ime() -> bool:
    """关闭输入框时调用：停止文本输入，并把输入法从窗口上摘掉。"""
    global _text_input_active
    _text_input_active = False

    try:
        pygame.key.stop_text_input()
    except Exception:
        pass

    return detach_ime()


def place_ime_window(rect: pygame.Rect) -> None:
    """让输入法候选框出现在输入框附近，而不是屏幕左上角。"""
    try:
        pygame.key.set_text_input_rect(rect)
    except Exception:
        pass


def prepare_input() -> bool:
    """游戏启动时调用：默认关闭文本输入和 Windows 输入法。

    返回是否成功摘掉了 Windows 输入法，方便启动时打印一行状态。
    """
    return disable_ime()
