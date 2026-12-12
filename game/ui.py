"""界面层：HUD、对话框、对话记录。

pygame 没有现成的 UI 控件，所以这里手写三种界面：

1. HUD：左上角镇名/地点，右上角 API 状态，底部操作提示。
2. DialogueBox：底部对话框，带打字机效果、编号选项、思考中动画。
3. HistoryOverlay：按 H 打开，翻看最近的对话日志。

学习提示
--------
- 所有文字都先用 `font.render()` 变成 Surface，再 `blit()` 到屏幕上。
- 中文换行不能按空格切，要按"字符"逐个测量宽度，见 `wrap_text()`。
- 半透明面板要先建一个 SRCALPHA Surface，再往上画，最后 blit；
  直接在主屏幕上画 alpha 颜色是不会生效的。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import pygame

from game.sprites import NPC
from settings import (
    COLOR_UI_ACCENT,
    COLOR_UI_BORDER,
    COLOR_UI_GOOD,
    COLOR_UI_MUTED,
    COLOR_UI_PANEL,
    COLOR_UI_PANEL_LIGHT,
    COLOR_UI_TEXT,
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

    @property
    def typing(self) -> bool:
        return self.visible_chars < len(self.text)


class DialogueBox:
    """底部对话框。

    交互流程：
        走近 NPC -> 按 E -> open() 显示本地招呼
        按 1/2/3 -> 外部调用引擎 -> set_pending() -> set_reply()
        按 4 或 Esc -> 关闭
    """

    CHARS_PER_SECOND = 40

    def __init__(self) -> None:
        self.visible = False
        self.state: DialogueState | None = None

    # ------------------------------------------------------------------
    # 状态切换
    # ------------------------------------------------------------------

    def open(self, npc: NPC, greeting: str) -> None:
        self.visible = True
        # 招呼语直接显示完，不搞打字机：玩家刚走过来，应该马上能选话题。
        self.state = DialogueState(
            npc=npc,
            text=greeting,
            elapsed=0.0,
            visible_chars=len(greeting),
        )

    def close(self) -> None:
        self.visible = False
        self.state = None

    def set_pending(self, player_text: str) -> None:
        if self.state is None:
            return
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

    # ------------------------------------------------------------------
    # 绘制
    # ------------------------------------------------------------------

    def draw(self, target: pygame.Surface) -> None:
        if not self.visible or self.state is None:
            return

        state = self.state
        panel_rect = pygame.Rect(30, SCREEN_HEIGHT - 326, SCREEN_WIDTH - 60, 300)
        draw_panel(target, panel_rect)

        # ---- 头像 ----
        portrait_rect = pygame.Rect(panel_rect.x + 18, panel_rect.y + 18, 86, 86)
        pygame.draw.rect(target, COLOR_UI_PANEL_LIGHT, portrait_rect, border_radius=6)
        pygame.draw.rect(target, COLOR_UI_BORDER, portrait_rect, width=1, border_radius=6)
        # subsurface 的矩形相对于原角色图；scale 的尺寸是放大后的像素宽高。
        portrait = state.npc.frames["down"][0].subsurface((0, 0, 32, 40))
        portrait = pygame.transform.scale(portrait, (64, 80))
        target.blit(portrait, (portrait_rect.x + 11, portrait_rect.y + 3))

        # ---- 名字 / 住处 / 心情 ----
        name_font = load_font(24, bold=True)
        small_font = load_font(15)
        target.blit(
            name_font.render(state.npc.name, True, COLOR_UI_TEXT),
            (panel_rect.x + 120, panel_rect.y + 16),
        )
        home = f"{state.npc.home_name} · {state.npc.name}的地盘"
        target.blit(
            small_font.render(home, True, COLOR_UI_MUTED),
            (panel_rect.x + 120, panel_rect.y + 46),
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
        body_left = panel_rect.x + 120
        body_width = panel_rect.width - 150

        # 玩家上一句（如果有）用暗一点的颜色显示在正文上方。
        if state.player_echo:
            echo = f"你：{state.player_echo}"
            echo_lines = wrap_text(small_font, echo, body_width)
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
            shown = state.text[: state.visible_chars]
            for line in wrap_text(body_font, shown, body_width):
                target.blit(body_font.render(line, True, COLOR_UI_TEXT), (body_left, body_top))
                body_top += 23

        # ---- 选项 ----
        option_font = load_font(16)
        option_top = panel_rect.bottom - 82
        if state.pending:
            hint = small_font.render("等对方说完，或按 Esc 先离开。", True, COLOR_UI_MUTED)
            target.blit(hint, (panel_rect.x + 22, option_top))
        elif state.typing:
            hint = small_font.render("按数字键跳过打字，按 Esc 离开。", True, COLOR_UI_MUTED)
            target.blit(hint, (panel_rect.x + 22, option_top))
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

        # 底部小字：显示 API 降级原因，方便学习和排查。
        if state.reason and not state.pending:
            reason_map = {
                "api": "本次真实调用了 DeepSeek",
                "min-interval": "10 分钟冷却中，本次用本地模板",
                "no-api-key": "没有 API Key，本次用本地模板",
                "offline-forced": "已强制离线，本次用本地模板",
            }
            text = reason_map.get(
                state.reason,
                "API 请求失败，已自动降级为本地模板",
            )
            color = COLOR_UI_GOOD if state.reason == "api" else COLOR_UI_MUTED
            target.blit(
                small_font.render(text, True, color),
                (panel_rect.right - 330, panel_rect.y + 46),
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
