"""界面层：HUD、对话框、对话记录。

pygame 没有现成的 UI 控件，所以这里手写三种界面：

1. HUD：左上角镇名/地点，右上角 API 状态，底部操作提示。
2. DialogueBox：底部对话框，带打字机效果、编号选项、自由输入框、思考中动画。
3. HistoryOverlay：按 H 打开，翻看最近的对话日志。

学习提示
--------
- 所有文字都先用 `font.render()` 变成 Surface，再 `blit()` 到屏幕上。
- 中文换行不能按空格切，要按"字符"逐个测量宽度，见 `wrap_text()`。
- 半透明面板要先建一个 SRCALPHA Surface，再往上画，最后 blit；
  直接在主屏幕上画 alpha 颜色是不会生效的。
- 自由输入框的输入法按需开关：打开输入框时 `enable_ime()`，退出时
  `disable_ime()`；上屏文字来自 TEXTINPUT，正在拼的拼音来自 TEXTEDITING。
- 大立绘是透明 PNG，不裁切、直接 blit 到面板之上；坐标由 `panel_rect`
  和 `option_top` 推出来，所以草帽、贝雷帽能自然探出对话框上沿。
  找不到立绘文件时退回旧的 64x80 像素小人头像，保证游戏照常能跑。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import pygame

from game import platform_input
from game.sprites import NPC
from settings import (
    COLOR_UI_ACCENT,
    COLOR_UI_BORDER,
    COLOR_UI_GOOD,
    COLOR_UI_MUTED,
    COLOR_UI_PANEL,
    COLOR_UI_PANEL_LIGHT,
    COLOR_UI_TEXT,
    PORTRAIT_DIR,
    SCREEN_HEIGHT,
    SCREEN_WIDTH,
    load_font,
)

# 对话选项。key 是玩家按的数字，text 会作为"玩家说的话"送进对话引擎。
DIALOGUE_OPTIONS = (
    ("1", "今天过得怎么样？"),
    ("2", "你最近在忙什么？"),
    ("3", "这小镇有什么新鲜事吗？"),
    ("4", "我先走了，回见。"),
)

# 自由输入框最多容纳的字符数。限制长度既方便排版，也避免一次提交过多 token。
MAX_INPUT_CHARS = 80

# 立绘按角色 id 从 assets/portraits/{id}.png 懒加载。
# 广角胸像（陈海生、林小满、阿木）统一 310px 高；苏遥是竖构图，给 350px 高，
# 四张图的底部都和选项区上沿对齐，探出对话框上沿的部分由各自高度自然决定。
DEFAULT_PORTRAIT_HEIGHT = 310
PORTRAIT_HEIGHTS = {"su_yao": 350}
# 缓存缩放后的 Surface：键是角色 id，值是 Surface 或 None（缺图/坏图）。
_PORTRAIT_CACHE: dict[str, pygame.Surface | None] = {}


def load_portrait(character_id: str) -> pygame.Surface | None:
    """加载并等比缩放一位角色的大立绘；失败返回 None，让调用方退回像素头像。"""
    if character_id in _PORTRAIT_CACHE:
        return _PORTRAIT_CACHE[character_id]

    path = PORTRAIT_DIR / f"{character_id}.png"
    surface: pygame.Surface | None = None
    if path.exists():
        try:
            raw = pygame.image.load(str(path))
            # convert_alpha 能加速带透明通道的 blit；测试里没有显示 Surface 时退回原图。
            try:
                raw = raw.convert_alpha()
            except pygame.error:
                pass
            height = PORTRAIT_HEIGHTS.get(character_id, DEFAULT_PORTRAIT_HEIGHT)
            width = max(1, round(raw.get_width() * height / raw.get_height()))
            surface = pygame.transform.smoothscale(raw, (width, height))
        except (pygame.error, OSError):
            surface = None

    _PORTRAIT_CACHE[character_id] = surface
    return surface


def wrap_text(font: pygame.font.Font, text: str, max_width: int) -> list[str]:
    """按像素宽度给中文换行。

    英文可以按空格分词，中文没有空格，只能一个字一个字量：
    如果"当前行 + 这个字"超宽，就把当前行收起来，从新行继续。
    """
    lines: list[str] = []
    # 先保留显式换行，再逐字符累计；最终返回每行字符串，而不是 Surface。
    for paragraph in text.split("\n"):
        current = ""
        for char in paragraph:
            candidate = current + char
            # font.size 返回 (宽, 高)，单位像素；单字符本身超宽时仍保留该字符。
            if current and font.size(candidate)[0] > max_width:
                lines.append(current)
                current = char
            else:
                current = candidate
        lines.append(current)
    return lines


def limit_text_lines(
    font: pygame.font.Font,
    text: str,
    max_width: int,
    max_lines: int,
) -> list[str]:
    """按像素宽度换行，并限制最多显示几行；超出的部分用省略号收尾。

    大立绘会把文字区挤窄，80 字回声加 100 字回复在窄区域里可能放不下。
    这里做一次软截断：玩家回声最多两行，正文按选项区上方的剩余高度算行数，
    保证文字不会压到选项、输入框或立绘上。
    """
    lines = wrap_text(font, text, max_width)
    if len(lines) <= max_lines:
        return lines
    kept = lines[:max_lines]
    ellipsis = "…"
    last = kept[-1]
    while last and font.size(last + ellipsis)[0] > max_width:
        last = last[:-1]
    kept[-1] = last.rstrip() + ellipsis
    return kept


def draw_panel(
    target: pygame.Surface,
    rect: pygame.Rect,
    *,
    color=COLOR_UI_PANEL,
    alpha: int = 236,
    border=COLOR_UI_BORDER,
    radius: int = 8,
) -> None:
    """画一个半透明圆角面板。"""
    # 在支持逐像素透明度的临时 Surface 上画 RGBA，再 blit 到目标。
    # width=2 是边框粗细；省略 width 的那次绘制是填充。
    panel = pygame.Surface(rect.size, pygame.SRCALPHA)
    pygame.draw.rect(panel, (*color, alpha), panel.get_rect(), border_radius=radius)
    pygame.draw.rect(panel, (*border, 255), panel.get_rect(), width=2, border_radius=radius)
    target.blit(panel, rect.topleft)


def draw_keycap(
    target: pygame.Surface,
    x: int,
    y: int,
    label: str,
    *,
    size: int = 24,
    active: bool = False,
) -> None:
    """画一个键帽，例如 [E] / [1]。"""
    rect = pygame.Rect(x, y, size, size)
    pygame.draw.rect(
        target,
        COLOR_UI_ACCENT if active else COLOR_UI_PANEL_LIGHT,
        rect,
        border_radius=4,
    )
    pygame.draw.rect(target, COLOR_UI_BORDER, rect, width=1, border_radius=4)
    font = load_font(14, bold=True)
    text = font.render(label, True, (30, 26, 20) if active else COLOR_UI_TEXT)
    target.blit(text, text.get_rect(center=rect.center))


@dataclass
class DialogueState:
    """对话框当前展示的内容。"""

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


class DialogueBox:
    """底部对话框。

    交互流程：
        走近 NPC -> 按 E -> open() 显示本地招呼
        按 1/2/3 -> 外部调用引擎 -> set_pending() -> set_reply()
        按 T / Enter -> open_input() 打开输入框，打字自由聊天
        按 4 或 Esc -> 关闭
    """

    CHARS_PER_SECOND = 40

    def __init__(self) -> None:
        self.visible = False
        self.state: DialogueState | None = None

    # ------------------------------------------------------------------
    # 状态切换
    # ------------------------------------------------------------------

    @staticmethod
    def panel_rect() -> pygame.Rect:
        """对话框在屏幕上的矩形。比旧版高 34px，给自由输入多留一行。"""
        return pygame.Rect(30, SCREEN_HEIGHT - 360, SCREEN_WIDTH - 60, 334)

    @classmethod
    def input_rect(cls) -> pygame.Rect:
        """输入文字所在区域（屏幕坐标），同时用来定位输入法候选框。"""
        panel = cls.panel_rect()
        return pygame.Rect(panel.x + 34, panel.bottom - 106, panel.width - 68, 28)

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

    def close(self) -> None:
        self._end_input()
        self.visible = False
        self.state = None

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

    def _end_input(self) -> None:
        """退出自由输入模式，清空草稿，并把输入法从窗口上摘掉。"""
        if self.state is None:
            return
        if self.state.input_active:
            platform_input.disable_ime()
        self.state.input_active = False
        self.state.input_text = ""
        self.state.composition = ""

    def set_pending(self, player_text: str) -> None:
        if self.state is None:
            return
        self._end_input()
        self.state.player_echo = player_text
        self.state.text = ""
        self.state.pending = True
        self.state.elapsed = 0.0
        self.state.visible_chars = 0

    def set_reply(self, text: str, *, via_api: bool, reason: str) -> None:
        if self.state is None:
            return
        self.state.text = text
        self.state.pending = False
        self.state.elapsed = 0.0
        self.state.visible_chars = 0
        self.state.via_api = via_api
        self.state.reason = reason

    # ------------------------------------------------------------------
    # 每帧更新 / 键盘
    # ------------------------------------------------------------------

    def update(self, dt: float) -> None:
        if self.state is None or self.state.pending:
            return
        self.state.elapsed += dt
        # 打字机：按时间推进，而不是按帧，换电脑速度也一致。
        # elapsed 为秒，CHARS_PER_SECOND 为字符/秒；min 防止超出文本长度。
        self.state.visible_chars = min(
            len(self.state.text),
            int(self.state.elapsed * self.CHARS_PER_SECOND),
        )

    def handle_event(
        self,
        event: pygame.event.Event,
    ) -> tuple[str, int | str] | None:
        """处理一个 pygame 事件。

        普通模式只关心 KEYDOWN；自由输入模式还接收 TEXTINPUT（已上屏文字）
        和 TEXTEDITING（输入法正在拼写的拼音）。
        """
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

    def handle_key(self, key: int) -> tuple[str, int | str] | None:
        """返回 ("choice", 序号)、("say", 文本) 或 ("close", 0)；无动作返回 None。"""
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
            pygame.K_1,
            pygame.K_2,
            pygame.K_3,
            pygame.K_4,
            pygame.K_t,
            pygame.K_RETURN,
            pygame.K_KP_ENTER,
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

    # ------------------------------------------------------------------
    # 自由输入：TEXTINPUT / TEXTEDITING 与编辑键
    # ------------------------------------------------------------------

    def _append_text(self, text: str) -> None:
        """把已上屏的文字追加到草稿；过滤控制字符并限制长度。"""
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

    def _set_composition(self, text: str) -> None:
        """记录输入法正在拼写的内容（如 "ni"），只用于界面提示。"""
        if self.state is None or not self.state.input_active:
            return
        self.state.composition = "".join(
            char
            for char in text
            if char.isprintable() and char not in "\r\n\t"
        )

    def _handle_input_key(self, key: int) -> tuple[str, int | str] | None:
        """输入框打开时的按键：只处理 Esc / Enter / Backspace。"""
        state = self.state
        if state is None:
            return None

        if key == pygame.K_ESCAPE:
            if state.composition:
                # 正在拼写时先取消拼音，再按一次才退出输入框。
                state.composition = ""
            else:
                self._end_input()
            return None

        if key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            if state.composition:
                # 输入法可能用 Enter 上屏；先交给输入法，不发送半成品。
                return None
            text = state.input_text.strip()
            if not text:
                return None
            self._end_input()
            return ("say", text)

        if key == pygame.K_BACKSPACE:
            if state.composition:
                # 拼写中的 Backspace 应该由输入法处理，不能删已经上屏的文字。
                return None
            state.input_text = state.input_text[:-1]
        return None

    # ------------------------------------------------------------------
    # 绘制
    # ------------------------------------------------------------------

    def draw(self, target: pygame.Surface) -> None:
        if not self.visible or self.state is None:
            return

        state = self.state
        panel_rect = self.panel_rect()
        option_top = panel_rect.bottom - 112
        draw_panel(target, panel_rect)

        # ---- 立绘：大 PNG 优先，缺图时退回旧的像素小头像 ----
        # 立绘从面板左下方探出来：底部对齐选项区上方，顶部允许越过面板上沿；
        # 文字块跟着立绘右边走（content_left），所以横构图胸像也不会压住名字。
        portrait = load_portrait(state.npc.character_id)
        if portrait is not None:
            portrait_rect = portrait.get_rect()
            portrait_rect.left = panel_rect.x + 14
            portrait_rect.bottom = option_top - 6
            target.blit(portrait, portrait_rect.topleft)
            content_left = portrait_rect.right + 24
        else:
            portrait_rect = pygame.Rect(panel_rect.x + 18, panel_rect.y + 18, 86, 86)
            pygame.draw.rect(target, COLOR_UI_PANEL_LIGHT, portrait_rect, border_radius=6)
            pygame.draw.rect(target, COLOR_UI_BORDER, portrait_rect, width=1, border_radius=6)
            # subsurface 的矩形相对于原角色图；scale 的尺寸是放大后的像素宽高。
            fallback = state.npc.frames["down"][0].subsurface((0, 0, 32, 40))
            fallback = pygame.transform.scale(fallback, (64, 80))
            target.blit(fallback, (portrait_rect.x + 11, portrait_rect.y + 3))
            content_left = panel_rect.x + 120

        # ---- 名字 / 住处 ----
        name_font = load_font(24, bold=True)
        small_font = load_font(15)
        target.blit(
            name_font.render(state.npc.name, True, COLOR_UI_TEXT),
            (content_left, panel_rect.y + 16),
        )
        home = f"{state.npc.home_name} · {state.npc.name}的地盘"
        target.blit(
            small_font.render(home, True, COLOR_UI_MUTED),
            (content_left, panel_rect.y + 46),
        )

        # 状态徽章：告诉玩家这次有没有花 token。
        badge_text = "DeepSeek" if state.via_api else "本地模板"
        badge_color = COLOR_UI_GOOD if state.via_api else COLOR_UI_MUTED
        if state.pending:
            badge_text = "思考中…"
            badge_color = COLOR_UI_ACCENT
        badge = small_font.render(badge_text, True, badge_color)
        badge_rect = badge.get_rect()
        badge_rect.topleft = (panel_rect.right - badge_rect.width - 22, panel_rect.y + 18)
        target.blit(badge, badge_rect)

        # ---- 正文 ----
        body_font = load_font(18)
        body_top = panel_rect.y + 78
        body_left = content_left
        body_width = panel_rect.right - 24 - body_left
        # 立绘底部与选项区之间留 6px；正文绝对不能越过这条线。
        body_bottom = option_top - 6

        # 玩家上一句（如果有）用暗一点的颜色显示在正文上方，最多两行。
        if state.player_echo:
            echo = f"你：{state.player_echo}"
            echo_lines = limit_text_lines(small_font, echo, body_width, 2)
            for line in echo_lines:
                target.blit(
                    small_font.render(line, True, COLOR_UI_ACCENT),
                    (body_left, body_top),
                )
                body_top += 20
            body_top += 4

        if state.pending:
            # 思考中的三个点，用时间做动画。
            dots = "." * (1 + int(pygame.time.get_ticks() / 350) % 3)
            pending = body_font.render(f"（{state.npc.name}正在想{dots}）", True, COLOR_UI_MUTED)
            target.blit(pending, (body_left, body_top))
        else:
            # 按剩余高度算最多几行；超出用省略号，避免压住下面的选项。
            max_body_lines = max(1, (body_bottom - body_top) // 23)
            shown = state.text[: state.visible_chars]
            for line in limit_text_lines(body_font, shown, body_width, max_body_lines):
                target.blit(body_font.render(line, True, COLOR_UI_TEXT), (body_left, body_top))
                body_top += 23

        # ---- 选项 / 自由输入 ----
        option_font = load_font(16)
        if state.pending:
            hint = small_font.render("等对方说完，或按 Esc 先离开。", True, COLOR_UI_MUTED)
            target.blit(hint, (panel_rect.x + 22, option_top))
        elif state.typing:
            hint = small_font.render("按数字键或 T 跳过打字，按 Esc 离开。", True, COLOR_UI_MUTED)
            target.blit(hint, (panel_rect.x + 22, option_top))
        elif state.input_active:
            self._draw_input_box(target, panel_rect, state)
        else:
            # 两列布局：1/2 在左，3/4 在右。
            for index, (key_label, text) in enumerate(DIALOGUE_OPTIONS):
                col = index % 2
                row = index // 2
                x = panel_rect.x + 22 + col * (panel_rect.width // 2 - 10)
                y = option_top + row * 31
                draw_keycap(target, x, y, key_label, active=index < 3)
                target.blit(
                    option_font.render(text, True, COLOR_UI_TEXT),
                    (x + 32, y + 2),
                )
            # 第三行：自由输入入口。
            free_x = panel_rect.x + 22
            free_y = option_top + 62
            draw_keycap(target, free_x, free_y, "T", active=True)
            target.blit(
                option_font.render(
                    "自由输入文字，想聊什么都可以（Enter 也可以）",
                    True,
                    COLOR_UI_TEXT,
                ),
                (free_x + 32, free_y + 2),
            )

        # 标题区右侧：显示本轮真实调用还是降级原因，方便学习和排查。
        if state.reason and not state.pending:
            reason_map = {
                "api": "本次真实调用了 DeepSeek",
                "min-interval": "冷却中，本次用本地模板",
                "no-api-key": "没有 API Key，本次用本地模板",
                "offline-forced": "已强制离线，本次用本地模板",
            }
            text = reason_map.get(
                state.reason,
                "API 请求失败，已自动降级为本地模板",
            )
            color = COLOR_UI_GOOD if state.reason == "api" else COLOR_UI_MUTED
            reason_surface = small_font.render(text, True, color)
            # 右对齐到面板内侧，避免和左边可变的 home 文字撞在一起。
            target.blit(
                reason_surface,
                (panel_rect.right - reason_surface.get_width() - 22, panel_rect.y + 46),
            )

    def _draw_input_box(
        self,
        target: pygame.Surface,
        panel_rect: pygame.Rect,
        state: DialogueState,
    ) -> None:
        """画自由输入框：已上屏文字、输入法拼写提示、闪烁光标和操作提示。"""
        box = pygame.Rect(
            panel_rect.x + 22,
            panel_rect.bottom - 116,
            panel_rect.width - 44,
            104,
        )
        draw_panel(
            target,
            box,
            color=COLOR_UI_PANEL_LIGHT,
            alpha=252,
            border=COLOR_UI_ACCENT,
            radius=6,
        )

        text_font = load_font(18)
        hint_font = load_font(14)
        text_left = box.x + 12
        text_width = box.width - 24
        text_top = box.y + 10

        committed = state.input_text
        composition = state.composition
        combined = committed + composition

        if not combined:
            placeholder = text_font.render("输入想说的话…", True, COLOR_UI_MUTED)
            target.blit(placeholder, (text_left, text_top))
            caret_x, caret_y = text_left, text_top + 2
        else:
            all_lines = wrap_text(text_font, combined, text_width)
            # 最多显示最后两行：80 个汉字约两行，光标永远在最后一行末尾。
            start_line = max(0, len(all_lines) - 2)
            lines = all_lines[start_line:]
            char_offset = sum(len(line) for line in all_lines[:start_line])
            committed_len = len(committed)

            y = text_top
            last_x = text_left
            for line in lines:
                line_end = char_offset + len(line)
                if composition and line_end > committed_len:
                    # 只有还没上屏的拼音部分用强调色，和已确认文字区分开。
                    cut = max(0, committed_len - char_offset)
                    prefix, suffix = line[:cut], line[cut:]
                    if prefix:
                        target.blit(
                            text_font.render(prefix, True, COLOR_UI_TEXT),
                            (text_left, y),
                        )
                    if suffix:
                        suffix_x = text_left + (text_font.size(prefix)[0] if prefix else 0)
                        target.blit(
                            text_font.render(suffix, True, COLOR_UI_ACCENT),
                            (suffix_x, y),
                        )
                else:
                    target.blit(
                        text_font.render(line, True, COLOR_UI_TEXT),
                        (text_left, y),
                    )
                last_x = text_left + text_font.size(line)[0]
                char_offset = line_end
                y += 23
            caret_x, caret_y = last_x + 2, y - 23 + 2

        # 光标每 500 毫秒闪一次，让人一眼看出现在能打字。
        if (pygame.time.get_ticks() // 500) % 2 == 0:
            pygame.draw.rect(target, COLOR_UI_ACCENT, (caret_x, caret_y, 2, 20))

        hint = (
            f"Enter 发送 · Esc 取消 · Backspace 删除 · "
            f"{len(committed)}/{MAX_INPUT_CHARS}"
        )
        target.blit(
            hint_font.render(hint, True, COLOR_UI_MUTED),
            (text_left, box.bottom - 24),
        )


class HUD:
    """屏幕上的常驻信息。"""

    def __init__(self) -> None:
        self.title_font = load_font(26, bold=True)
        self.small_font = load_font(14)
        self.body_font = load_font(16)
        self.location_font = load_font(15)

    def draw(
        self,
        target: pygame.Surface,
        *,
        engine,
        location: str,
        near_npc: NPC | None,
        dialogue_visible: bool,
    ) -> None:
        # 左上角：镇名 + 当前地点
        title_rect = pygame.Rect(18, 16, 250, 66)
        draw_panel(target, title_rect, alpha=214)
        target.blit(
            self.title_font.render("渔夫小镇", True, COLOR_UI_TEXT),
            (title_rect.x + 14, title_rect.y + 6),
        )
        target.blit(
            self.location_font.render(location, True, COLOR_UI_ACCENT),
            (title_rect.x + 15, title_rect.y + 40),
        )

        # 右上角：API 状态
        status_rect = pygame.Rect(SCREEN_WIDTH - 300, 16, 282, 66)
        draw_panel(target, status_rect, alpha=214)
        target.blit(
            self.small_font.render("对话后端", True, COLOR_UI_MUTED),
            (status_rect.x + 14, status_rect.y + 8),
        )
        status_color = COLOR_UI_GOOD if engine.api_enabled else COLOR_UI_MUTED
        target.blit(
            self.body_font.render(engine.status_text, True, status_color),
            (status_rect.x + 14, status_rect.y + 29),
        )
        target.blit(
            self.small_font.render(
                f"最近：{_reason_label(engine.last_reason)}",
                True,
                COLOR_UI_MUTED,
            ),
            (status_rect.x + 14, status_rect.y + 49),
        )

        # 底部操作提示（对话框打开时让位）
        if not dialogue_visible:
            hint_rect = pygame.Rect(18, SCREEN_HEIGHT - 44, 540, 30)
            draw_panel(target, hint_rect, alpha=190)
            target.blit(
                self.small_font.render(
                    "WASD / 方向键 移动     E / 空格 交谈     H 对话记录     Esc 退出",
                    True,
                    COLOR_UI_TEXT,
                ),
                (hint_rect.x + 12, hint_rect.y + 7),
            )

        # 靠近 NPC 时的交互提示
        if near_npc is not None and not dialogue_visible:
            prompt = f"按 E 和 {near_npc.name} 交谈"
            width = self.body_font.size(prompt)[0] + 90
            prompt_rect = pygame.Rect(
                (SCREEN_WIDTH - width) // 2,
                SCREEN_HEIGHT - 100,
                width,
                42,
            )
            draw_panel(target, prompt_rect, color=COLOR_UI_PANEL_LIGHT, alpha=226)
            draw_keycap(target, prompt_rect.x + 12, prompt_rect.y + 9, "E", active=True)
            target.blit(
                self.body_font.render(prompt, True, COLOR_UI_TEXT),
                (prompt_rect.x + 46, prompt_rect.y + 10),
            )


class HistoryOverlay:
    """按 H 打开的对话记录。"""

    PAGE_SIZE = 5

    def __init__(self) -> None:
        self.visible = False
        self.offset = 0
        self.title_font = load_font(24, bold=True)
        self.small_font = load_font(14)
        self.body_font = load_font(17)

    def toggle(self) -> None:
        self.visible = not self.visible
        self.offset = 0

    def handle_key(self, key: int) -> None:
        if key in (pygame.K_ESCAPE, pygame.K_h):
            self.visible = False
        elif key == pygame.K_UP:
            self.offset = max(0, self.offset - 1)
        elif key == pygame.K_DOWN:
            self.offset += 1

    def draw(self, target: pygame.Surface, events: list[dict]) -> None:
        if not self.visible:
            return

        # 先压暗整个屏幕，突出面板。
        veil = pygame.Surface((SCREEN_WIDTH, SCREEN_HEIGHT), pygame.SRCALPHA)
        veil.fill((6, 10, 18, 190))
        target.blit(veil, (0, 0))

        panel = pygame.Rect(90, 60, SCREEN_WIDTH - 180, SCREEN_HEIGHT - 120)
        draw_panel(target, panel, alpha=246)
        target.blit(
            self.title_font.render("对话记录", True, COLOR_UI_TEXT),
            (panel.x + 22, panel.y + 14),
        )
        target.blit(
            self.small_font.render(
                "↑ / ↓ 滚动    H 或 Esc 关闭",
                True,
                COLOR_UI_MUTED,
            ),
            (panel.right - 270, panel.y + 24),
        )

        if not events:
            target.blit(
                self.body_font.render("还没有对话。走近居民，按 E 聊聊。", True, COLOR_UI_MUTED),
                (panel.x + 24, panel.y + 70),
            )
            return

        # offset 是从末尾往回数多少条；负数保护一下。
        # 切片 [start:end] 不包含 end；offset 越大，显示越早的记录。
        end = max(0, len(events) - self.offset)
        start = max(0, end - self.PAGE_SIZE)
        visible = events[start:end]
        self.offset = min(self.offset, max(0, len(events) - 1))

        y = panel.y + 66
        for event in visible:
            speaker = event.get("speaker", "?")
            color = COLOR_UI_ACCENT if speaker == "你" else COLOR_UI_TEXT
            stamp = _format_time(event.get("time", ""))
            header = f"{speaker}  {stamp}"
            target.blit(self.small_font.render(header, True, color), (panel.x + 24, y))
            y += 22

            for line in wrap_text(
                self.body_font,
                event.get("text", ""),
                panel.width - 60,
            )[:3]:
                target.blit(
                    self.body_font.render(line, True, COLOR_UI_MUTED),
                    (panel.x + 24, y),
                )
                y += 22
            y += 8

        target.blit(
            self.small_font.render(
                f"显示 {start + 1}-{end} / 共 {len(events)} 条",
                True,
                COLOR_UI_MUTED,
            ),
            (panel.x + 24, panel.bottom - 30),
        )


def _format_time(value: str) -> str:
    """把 ISO UTC 时间转成 HH:MM，方便阅读。失败就原样返回。"""
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.strftime("%H:%M")
    except ValueError:
        return value[:5] if value else "--:--"


def _reason_label(reason: str) -> str:
    """把内部原因代码翻译成中文，显示在 HUD 右上角。"""
    if reason.startswith("api-error"):
        return "API 失败，已降级"
    return {
        "idle": "还没有对话",
        "api": "刚刚真实调用",
        "min-interval": "冷却中，本地模板",
        "no-api-key": "没有 Key，本地模板",
        "offline-forced": "强制离线",
    }.get(reason, reason)
