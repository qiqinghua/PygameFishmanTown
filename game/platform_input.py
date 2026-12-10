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

解决
----
1. `pygame.key.stop_text_input()`：告诉 SDL 这个窗口不需要文本输入，
   输入法就不会弹候选框。
2. Windows 上再用 `ImmAssociateContext(hwnd, NULL)` 把输入法从窗口上摘下来，
   这是 Win32 游戏常见的做法，只影响本窗口，不影响其他程序。

其他系统直接跳过，什么也不做。
"""

from __future__ import annotations

import sys

import pygame


def detach_ime() -> bool:
    """把 Windows 输入法从当前游戏窗口上摘下来。

    必须在 `pygame.display.set_mode()` 之后调用，因为要先拿到窗口句柄。
    窗口重新获得焦点时 SDL 可能又把输入法挂回去，所以焦点事件里会再调一次。

    返回值：真的调用了 Win32 API 返回 True；其他系统或失败返回 False。
    """
    if sys.platform != "win32":
        return False

    try:
        import ctypes
        from ctypes import wintypes

        info = pygame.display.get_wm_info()
        hwnd = info.get("window")
        if not hwnd:
            return False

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


def prepare_input() -> bool:
    """初始化输入：关闭 SDL 文本输入，并尝试摘掉 Windows 输入法。

    返回是否成功摘掉了 Windows 输入法，方便启动时打印一行状态。
    """
    try:
        # 我们只用 KEYDOWN 事件，不需要 TEXTINPUT / TEXTEDITING。
        pygame.key.stop_text_input()
    except Exception:
        pass
    return detach_ime()
