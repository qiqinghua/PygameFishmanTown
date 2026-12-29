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

教学注解：对话框的坐标系统
--------------------------
本文件里几乎所有位置都用"屏幕坐标"（左上角是 (0, 0)，x 向右、y 向下）。
对话框绘制时先算三样东西：

    panel_rect = Rect(30, 280, 900, 334)     # 底部的半透明面板
    option_top = panel_rect.bottom - 112     # 选项区上沿（y=502）
    portrait_rect.bottom = option_top - 6    # 立绘底边，和选项区留 6px

然后以 `content_left` 作为文字区的左边界：
- 有立绘时：`portrait_rect.right + 24`（不同角色立绘宽度不同，文字自动让位）；
- 缺图回退：`panel_rect.x + 120`（和旧版像素头像布局一致）。

绘制顺序也是有讲究的：先画面板 → 再画立绘（让立绘盖在面板上）→ 最后画文字
和选项（文字永远不会被立绘盖住）。改布局时先改 `panel_rect` / `option_top`，
其余坐标都应从它们推导，不要到处写死数字。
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
# 前三项对应 game/world.py 里的 PLAYER_LINES 固定话题，第四项是"离开"。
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

# ---------------------------------------------------------------------------
# 大立绘配置
# ---------------------------------------------------------------------------
# 立绘按角色 id 从 assets/portraits/{id}.png 懒加载。
# 广角胸像（陈海生、林小满、阿木）统一 310px 高；苏遥是竖构图，给 350px 高，
# 四张图的底部都和选项区上沿对齐，探出对话框上沿的部分由各自高度自然决定。
# 教学注解：为什么不按宽度统一？
# 四张图长宽比不同：如果强行统一宽度，人物脸部大小会不一致；统一高度更能
# 保证"半身像"的视觉比例。苏遥原图更瘦长，单独加高到 350px，避免她显得比
# 别人小一号。`PORTRAIT_HEIGHTS` 是按角色 id 覆盖默认值的"稀疏字典"。
DEFAULT_PORTRAIT_HEIGHT = 310
PORTRAIT_HEIGHTS = {"su_yao": 350}
# 缓存缩放后的 Surface：键是角色 id，值是 Surface 或 None（缺图/坏图）。
# 教学注解：为什么连 None 也要缓存？
# 如果缺图时不缓存 None，每次 draw()（每秒 60 帧）都会重新检查文件/尝试加载，
# 失败一次后就会白白重复 I/O 60 次/秒。缓存 None 表示"查过了，没有"。
_PORTRAIT_CACHE: dict[str, pygame.Surface | None] = {}


def load_portrait(character_id: str) -> pygame.Surface | None:
    """加载并等比缩放一位角色的大立绘；失败返回 None，让调用方退回像素头像。

    参数
    ----
    character_id:
        角色 id，也是素材文件名（例如 ``"chen_haisheng"`` 对应
        ``assets/portraits/chen_haisheng.png``）。不要传中文名。

    返回值
    ------
    - 成功：缩放后的 ``pygame.Surface``，高度为 310（苏遥 350），宽度等比；
    - 文件不存在 / 图片损坏 / 无法解码：``None``。

    教学注解：本函数做四件事
    ------------------------
    1. **查缓存**：同一个角色只加载、缩放一次。立绘尺寸固定，没必要每帧重算。
    2. **加载原图**：``pygame.image.load`` 读 PNG 到 Surface；PNG 的透明通道
       会被保留下来。
    3. **convert_alpha()**：把 Surface 转成适合当前显示格式、带 alpha 的版本，
       之后 blit 更快，透明边缘也更正确。但这一步要求已经创建显示窗口；
       单元测试用 dummy 驱动时可能抛 ``pygame.error``，所以单独用 try 包住，
       失败就继续用未转换的原图（会慢一点，但能画出来）。
    4. **等比缩放**：先由目标高度反推宽度：
       ``width = round(原宽 * 目标高 / 原高)``。``max(1, ...)`` 防止极端情况下
       宽度变成 0 导致 ``smoothscale`` 报错；``smoothscale`` 做平滑插值，
       比 ``scale`` 的最近邻缩放更适合照片感的立绘。

    异常处理原则：素材问题是"可恢复错误"——缺一张图不应该让游戏崩溃，
    返回 None 让 draw() 走旧的像素头像分支；只有编程错误（如参数类型错）才
    应该抛出来。
    """
    # 第 1 步：命中缓存直接返回（包括缓存的 None）。
    if character_id in _PORTRAIT_CACHE:
        return _PORTRAIT_CACHE[character_id]

    # 第 2 步：拼素材路径并尝试加载。path.exists() 先挡掉最常见的"缺图"。
    path = PORTRAIT_DIR / f"{character_id}.png"
    surface: pygame.Surface | None = None
    if path.exists():
        try:
            raw = pygame.image.load(str(path))
            # 第 3 步：convert_alpha 能加速带透明通道的 blit 并保留透明像素；
            # 测试里没有显示 Surface 时会抛 pygame.error，退回原图即可。
            try:
                raw = raw.convert_alpha()
            except pygame.error:
                pass
            # 第 4 步：按高度等比缩放。round 让宽度取整到最近像素；
            # max(1, ...) 保证宽度至少为 1。
            height = PORTRAIT_HEIGHTS.get(character_id, DEFAULT_PORTRAIT_HEIGHT)
            width = max(1, round(raw.get_width() * height / raw.get_height()))
            surface = pygame.transform.smoothscale(raw, (width, height))
        except (pygame.error, OSError):
            # 图片损坏、格式不支持、磁盘读失败等：统一降级成"没有立绘"。
            # 注意不要把异常抛给 draw()——否则一帧都画不出来，玩家直接黑屏。
            surface = None

    # 成功或失败都写入缓存：失败值 None 也缓存，避免每帧重复尝试加载。
    _PORTRAIT_CACHE[character_id] = surface
    return surface


def wrap_text(font: pygame.font.Font, text: str, max_width: int) -> list[str]:
    """按像素宽度给中文换行。

    英文可以按空格分词，中文没有空格，只能一个字一个字量：
    如果"当前行 + 这个字"超宽，就把当前行收起来，从新行继续。

    教学注解（贪心算法）：
    - 每一步都尽量把下一个字放进当前行；放不下就立刻换行。对"只按宽度
      换行、不追求全局最少行数"的场景，贪心已经足够且实现简单。
    - 为什么用 ``font.size(candidate)[0]`` 而不是 ``len(candidate) * 字号``？
      因为中文字体里不同字符宽度可能不同（全角、半角、标点），只有字体
      自己知道精确像素宽度。``size()`` 返回 ``(宽, 高)``，所以取 ``[0]``。
    - 边界情况：``if current`` 保证单个字符即使比 max_width 还宽，也会
      单独占一行，而不会陷入"永远放不下"的死循环。
    - 返回值是字符串列表而不是 Surface 列表：调用方可以先按行数截断
      （见 ``limit_text_lines``），再逐行 render，避免为不显示的行浪费渲染。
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
        # 即使 paragraph 是空串也要 append，这样空行（连续两个 \n）不会丢。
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

    参数
    ----
    font: 用来测量像素宽度的字体，必须和后面实际渲染用的是同一个。
    text: 原始文本，可包含 ``\\n``。
    max_width: 每行最大像素宽度。
    max_lines: 最多保留几行，必须 >= 1（调用方保证；本函数不处理 0）。

    教学注解：为什么不用简单切片 ``text[:N]``？
    ------------------------------------------
    因为不知道 N 是多少个字符才能刚好放进 max_lines 行——这取决于字体、
    字号、中英文混排，必须实际测量。本函数复用 ``wrap_text`` 得到所有行，
    再按行截断；优点是和正常换行完全同一套宽度规则，不会出现"正常显示
    不超宽、截断后却超宽"的不一致。

    算法分三步：
    1. 调 ``wrap_text`` 得到完整行列表；
    2. 若行数没超，原样返回（绝不改动正常文本）；
    3. 若超了，只留前 max_lines 行，但最后一行要追加省略号 ``…``；
       省略号本身也占宽度，所以从末行尾部逐个删字符，直到"末行+…"不超宽。
       这样不会出现省略号被裁掉，或最后一行比正文区更宽压到边框。

    例子（假设每行最多 5 个等宽字）：
        wrap_text → ["一二三四五", "六七八九十", "十一十二"]
        max_lines=2 → kept=["一二三四五", "六七八九十"]
        末行加 "…" 超宽 → 删成 "六七八九…" → 返回 2 行。
    """
    # 第 1 步：先按正常规则完整换行（不先截文字，避免破坏测量）。
    lines = wrap_text(font, text, max_width)
    # 第 2 步：没有超过行数上限时直接返回，保证短文本一个字符都不会被改。
    if len(lines) <= max_lines:
        return lines
    # 第 3 步：只保留前 max_lines 行，并给最后一行腾出省略号的位置。
    kept = lines[:max_lines]
    ellipsis = "…"
    last = kept[-1]
    # 每次删掉末行最后一个字符再测量；`last` 保证不会对空串做切片，
    # 万一 max_width 连一个省略号都放不下，会退化成只显示 "…"。
    while last and font.size(last + ellipsis)[0] > max_width:
        last = last[:-1]
    # rstrip() 去掉删减后残留在末尾的空格，避免出现 "… " 或 " …"。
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
        """对话框在屏幕上的矩形。比旧版高 34px，给自由输入多留一行。

        教学注解：为什么用函数算，而不是写成全局常量？
        - SCREEN_WIDTH / SCREEN_HEIGHT 来自 settings.py，算一次 Rect 很便宜；
        - draw()、输入框定位、输入法候选框定位都要用同一个矩形，集中在这里
          可以保证三处不会各写一套坐标而慢慢对不上。
        以 960x640 窗口为例：
            x = 30, y = 640 - 360 = 280
            width = 900, height = 334
            bottom = 280 + 334 = 614（屏幕底部留 26px）
        """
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
        """把当前状态画到 target 上。每帧调用一次，越轻越好。

        教学注解：一帧的绘制顺序（从底到顶）
        ------------------------------------
        1. 半透明面板 ``draw_panel``；
        2. 立绘（大 PNG 或回退像素头像）——后画所以盖在面板上；
        3. 标题区的名字、住处、来源徽章、原因提示；
        4. 玩家回声（如果有）和正文 / 正在想动画；
        5. 底部选项或自由输入框。

        关键变量 ``content_left`` 是"文字区左边界"：立绘越宽，它越靠右。
        所有标题和正文都从它开始，而不是从固定的 ``panel_rect.x + 120``
        开始——这样换成大立绘后文字不会被人物挡住。

        另一个关键变量 ``option_top`` 是"选项区上沿"。立绘底边、正文底边
        都以它为基准往上留 6px，因此无论正文有多长，都不会压到选项区。
        """
        # 对话框不可见或还没打开过（没有 state）时，什么都不画。
        # 这是"空对象安全"：调用方不用每次先判断 visible。
        if not self.visible or self.state is None:
            return

        state = self.state
        panel_rect = self.panel_rect()
        # 选项区固定在面板底部往上 112px 处；所有"不能压到选项"的约束都用它。
        option_top = panel_rect.bottom - 112
        draw_panel(target, panel_rect)

        # ------------------------------------------------------------------
        # 第 1 块：立绘（或回退头像）——决定文字区从哪开始
        # ------------------------------------------------------------------
        # 立绘从面板左下方探出来：底部对齐选项区上方，顶部允许越过面板上沿；
        # 文字块跟着立绘右边走（content_left），所以横构图胸像也不会压住名字。
        #
        # 教学注解：这里只设置 rect 的 left 和 bottom，不直接设置 topleft。
        # 因为 Surface 的 get_rect() 初始尺寸已经是缩放后的立绘大小，先定
        # left / bottom，top 会由 pygame 自动反推：
        #     top = bottom - height
        # 苏遥的立绘高 350，于是 top 会自然跑到面板上方（"探出"面板）。
        # 如果直接写死 top，换角色/改高度时就要重新调数字。
        portrait = load_portrait(state.npc.character_id)
        if portrait is not None:
            portrait_rect = portrait.get_rect()
            portrait_rect.left = panel_rect.x + 14
            portrait_rect.bottom = option_top - 6
            target.blit(portrait, portrait_rect.topleft)
            # 文字区左边界 = 立绘右缘 + 24px 呼吸空间。
            content_left = portrait_rect.right + 24
        else:
            # 回退分支：没有大立绘时，沿用旧版 86x86 的展示框 + 64x80 像素小人。
            # 这样即使 assets/portraits 整个目录丢失，游戏仍然能正常对话。
            portrait_rect = pygame.Rect(panel_rect.x + 18, panel_rect.y + 18, 86, 86)
            pygame.draw.rect(target, COLOR_UI_PANEL_LIGHT, portrait_rect, border_radius=6)
            pygame.draw.rect(target, COLOR_UI_BORDER, portrait_rect, width=1, border_radius=6)
            # subsurface 的矩形相对于原角色图；scale 的尺寸是放大后的像素宽高。
            # frames["down"][0] 是朝下站立的第一帧，尺寸 32x40；取上半身放大 2 倍。
            fallback = state.npc.frames["down"][0].subsurface((0, 0, 32, 40))
            fallback = pygame.transform.scale(fallback, (64, 80))
            target.blit(fallback, (portrait_rect.x + 11, portrait_rect.y + 3))
            content_left = panel_rect.x + 120

        # ------------------------------------------------------------------
        # 第 2 块：标题区左侧（名字 + 住处）和右侧（来源徽章）
        # ------------------------------------------------------------------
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
        # 靠右对齐时要先 render 出 Surface，才能用它的宽度反推 x：
        #     x = 面板右缘 - 22px 边距 - 徽章宽度
        # 如果写死 x，换成"本地模板 / 思考中…"等不同长度的字就会歪。
        badge_text = "DeepSeek" if state.via_api else "本地模板"
        badge_color = COLOR_UI_GOOD if state.via_api else COLOR_UI_MUTED
        if state.pending:
            badge_text = "思考中…"
            badge_color = COLOR_UI_ACCENT
        badge = small_font.render(badge_text, True, badge_color)
        badge_rect = badge.get_rect()
        badge_rect.topleft = (panel_rect.right - badge_rect.width - 22, panel_rect.y + 18)
        target.blit(badge, badge_rect)

        # ------------------------------------------------------------------
        # 第 3 块：正文区（玩家回声 + 回复 / 等待动画）
        # ------------------------------------------------------------------
        body_font = load_font(18)
        body_top = panel_rect.y + 78  # 跳过标题区（名字 + 住处）后的正文起始 y
        body_left = content_left
        # 右边界固定留 24px 边距；左边界随立绘变化，所以宽度必须在运行时算。
        body_width = panel_rect.right - 24 - body_left
        # 立绘底部与选项区之间留 6px；正文绝对不能越过这条线。
        body_bottom = option_top - 6

        # 玩家上一句（如果有）用强调色显示在正文上方，最多两行。
        # 教学注解：回声的字体是 15px，行高取 20px（比字号多 5px 行距）；
        # 最多 2 行，超出时 limit_text_lines 会在第二行末尾加 "…"。
        # 这样即使玩家输入 80 字，也不会把 NPC 的回复挤到选项区下面。
        if state.player_echo:
            echo = f"你：{state.player_echo}"
            echo_lines = limit_text_lines(small_font, echo, body_width, 2)
            for line in echo_lines:
                target.blit(
                    small_font.render(line, True, COLOR_UI_ACCENT),
                    (body_left, body_top),
                )
                body_top += 20
            # 回声和 NPC 正文之间空 4px，视觉上把两段分开。
            body_top += 4

        if state.pending:
            # 思考中的三个点，用时间做动画。
            # 每 350ms 变一次点数：. → .. → ... → . ；不依赖帧率。
            dots = "." * (1 + int(pygame.time.get_ticks() / 350) % 3)
            pending = body_font.render(f"（{state.npc.name}正在想{dots}）", True, COLOR_UI_MUTED)
            target.blit(pending, (body_left, body_top))
        else:
            # 按剩余高度算最多几行：
            #     (正文底边 - 当前正文起点) // 行高 23px
            # 至少给 1 行（max(1, ...)），防止极端情况下出现 0 行或负数。
            # 打字机只显示前 visible_chars 个字；截断是在"可见文字"上做的，
            # 所以长回复打到后面会逐步变成省略号，而不是一上来就定死。
            max_body_lines = max(1, (body_bottom - body_top) // 23)
            shown = state.text[: state.visible_chars]
            for line in limit_text_lines(body_font, shown, body_width, max_body_lines):
                target.blit(body_font.render(line, True, COLOR_UI_TEXT), (body_left, body_top))
                body_top += 23

        # ------------------------------------------------------------------
        # 第 4 块：底部选项区（等待提示 / 打字提示 / 输入框 / 四个选项 + 自由输入）
        # ------------------------------------------------------------------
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
