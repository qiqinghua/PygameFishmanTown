"""像素美术：所有图形都用 pygame 现画，不依赖外部图片。

为什么不用 png？
- 这个项目是学习用的，png 一多你就不知道每个像素从哪来；
- 代码画的图可以随时改颜色、改尺寸，不用打开画图软件；
- 没有素材版权问题。

像素风的关键不是"分辨率低"，而是：
1. 用有限的调色板（每个角色 5~7 种颜色）；
2. 边缘硬，不用抗锯齿；
3. 先画小图（16x24），再用最近邻放大 2 倍；
4. 阴影、描边、亮面分层，而不是写实渐变。

本文件提供：
- make_character_frames(): 玩家/NPC 的四方向 + 三帧行走图
- make_tree() / make_fence(): 地图装饰
- make_tree_stack() / make_building_stack(): 用 Sprite Stack 挤出的"有厚度"版本（原型）
- make_building(): 四种建筑（船屋 / 鱼摊 / 修船棚 / 画室）
- make_boat(): 停在水上的小船
- make_shadow(): 角色脚下的椭圆影子

所有返回的 Surface 都带 alpha 通道（SRCALPHA），方便叠在地图上。
"""

from __future__ import annotations

from functools import lru_cache

import pygame

from game.sprite_stack import (
    DEFAULT_STACK_STEP,
    extrude_stack,
    stack_placement_shift,
)
from settings import (
    COLOR_BRIDGE,
    COLOR_BRIDGE_DARK,
    COLOR_FENCE,
    COLOR_FENCE_DARK,
    COLOR_LEAF,
    COLOR_LEAF_DARK,
    COLOR_LEAF_LIGHT,
    COLOR_ROCK,
    COLOR_ROCK_LIGHT,
    COLOR_SHADOW,
    COLOR_TRUNK,
    load_font,
)

# ---------------------------------------------------------------------------
# Sprite Stack 原型参数
# ---------------------------------------------------------------------------
# 原型只给两件东西打开堆叠：海生船屋和 (16, 17) 的那棵树。
# 层数越大，"侧面"越厚；但这是启动时一次性合成的成本，不是每帧成本。
TREE_STACK_DEPTH = 10
BUILDING_STACK_DEPTH = 9
# 合成图只向上、向右长，所以放置时要把它往上提 (层数-1)*rise 像素，
# 才能让合成图里的第 0 层（完整原图）仍落在原来的底边上，base_y 不变。
# 例如树原图 64x80、depth=10、step=(2,2)：合成图 82x98，放置 y 提前 18。
TREE_STACK_SHIFT = stack_placement_shift(TREE_STACK_DEPTH, DEFAULT_STACK_STEP)
BUILDING_STACK_SHIFT = stack_placement_shift(
    BUILDING_STACK_DEPTH,
    DEFAULT_STACK_STEP,
)


# ---------------------------------------------------------------------------
# 调色板
# ---------------------------------------------------------------------------

# 每个角色一套颜色。键名固定，画身体时按部位取色。
# 想给角色换衣服，只改这里，不用动画法。
PLAYER_LOOK = {
    "skin": (232, 190, 150),
    "hair": (58, 44, 38),
    "shirt": (214, 132, 62),      # 橙色雨衣
    "shirt_dark": (170, 96, 42),
    "pants": (62, 82, 108),
    "shoes": (48, 38, 34),
    "accent": (238, 206, 118),    # 帽檐 / 扣子
    "hat": (60, 82, 104),
    "accessory": "cap",
}

NPC_LOOKS = {
    "chen_haisheng": {
        "skin": (214, 170, 132),
        "hair": (196, 196, 190),   # 花白头发
        "shirt": (58, 84, 112),    # 深蓝旧外套
        "shirt_dark": (42, 62, 84),
        "pants": (58, 58, 64),
        "shoes": (38, 34, 30),
        "accent": (176, 146, 92),
        "hat": (62, 58, 52),
        "accessory": "straw",
    },
    "lin_xiaoman": {
        "skin": (238, 196, 156),
        "hair": (74, 48, 40),
        "shirt": (70, 142, 136),   # 青绿色围裙
        "shirt_dark": (48, 108, 104),
        "pants": (92, 72, 88),
        "shoes": (56, 42, 40),
        "accent": (204, 82, 74),   # 红头巾
        "hat": (204, 82, 74),
        "accessory": "scarf",
    },
    "amu": {
        "skin": (226, 180, 138),
        "hair": (62, 46, 34),
        "shirt": (108, 136, 82),   # 工装绿
        "shirt_dark": (76, 102, 58),
        "pants": (86, 74, 62),
        "shoes": (52, 42, 34),
        "accent": (188, 142, 82),
        "hat": (122, 88, 54),
        "accessory": "cap",
    },
    "su_yao": {
        "skin": (240, 202, 168),
        "hair": (48, 42, 56),
        "shirt": (176, 140, 76),   # 芥末黄外套
        "shirt_dark": (138, 104, 54),
        "pants": (72, 68, 92),
        "shoes": (48, 42, 46),
        "accent": (120, 92, 150),  # 紫色贝雷帽
        "hat": (120, 92, 150),
        "accessory": "beret",
    },
}


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------


def _rect(surface: pygame.Surface, color, x: int, y: int, w: int, h: int) -> None:
    """pygame.draw.rect 的简写。像素画全是矩形，包一层少写很多字。"""
    # 参数依次为目标画布、颜色、(左, 上, 宽, 高)；省略 width 时填满矩形。
    pygame.draw.rect(surface, color, (x, y, w, h))


def _darken(color, amount: int = 24):
    return tuple(max(0, channel - amount) for channel in color[:3])


def _lighten(color, amount: int = 24):
    return tuple(min(255, channel + amount) for channel in color[:3])


def make_shadow(width: int, height: int) -> pygame.Surface:
    """角色脚下的半透明椭圆影子。

    SRCALPHA 让 Surface 支持透明；如果没有这一层，影子会是一个黑方块。
    """
    surface = pygame.Surface((width, height), pygame.SRCALPHA)
    # ellipse 的第三个参数是包住椭圆的矩形 (左, 上, 宽, 高)。
    pygame.draw.ellipse(surface, COLOR_SHADOW, (0, 0, width, height))
    return surface


# ---------------------------------------------------------------------------
# 角色
# ---------------------------------------------------------------------------


def _draw_character(
    palette: dict,
    direction: str,
    frame: int,
) -> pygame.Surface:
    """画一个 16x24 的小人，返回未放大的 Surface。

    坐标约定（逻辑像素）：
        y=2..5    帽子/头发
        y=5..11   脸
        y=11..18  身体
        y=18..24  腿和鞋
    角色面朝下时能看到两只眼睛；朝上时只看到后脑勺；
    朝左/朝右只画一只眼睛，右向由左向水平翻转得到。
    """
    # 右侧不单独画：统一按"左侧"画，再由 make_character_frames 水平翻转。
    # 这里再兜一层，防止以后有人直接传 "right" 进来，结果画出一张没有眼睛的脸。
    if direction == "right":
        direction = "left"

    surface = pygame.Surface((16, 24), pygame.SRCALPHA)
    skin = palette["skin"]
    hair = palette["hair"]
    shirt = palette["shirt"]
    shirt_dark = palette["shirt_dark"]
    pants = palette["pants"]
    shoes = palette["shoes"]
    accent = palette["accent"]
    accessory = palette["accessory"]

    # 行走时两条腿交替。不同朝向的迈步方式不一样：
    # - 上下（正面/背面）：两条腿并排，靠"左右分开 + 一高一低"表现迈步；
    # - 左右（侧面）：两条腿前后错开，靠 x 的前后变化表现迈步。
    # 侧面如果也照搬正面的"两腿大幅左右分开"，看起来会像在劈叉，
    # 这就是之前向右走时脚步别扭的原因。
    if direction in ("left", "right"):
        # 侧视走路：近腿（亮色）和远腿（暗色）反相摆动。
        #   frame 1：近腿在前踩地，远腿在后抬起；
        #   frame 2：近腿在后抬起，远腿在前踩地。
        # 两条腿颜色一深一浅，否则左右镜像后两帧看起来一模一样。
        back_pants = _darken(pants, 18)
        back_shoes = _darken(shoes, 18)
        if frame == 1:
            front_leg_x, front_leg_y = 4, 22
            back_leg_x, back_leg_y = 9, 21
        elif frame == 2:
            front_leg_x, front_leg_y = 9, 21
            back_leg_x, back_leg_y = 4, 22
        else:
            # 站立：两只脚在身体下方靠拢。
            front_leg_x, front_leg_y = 6, 22
            back_leg_x, back_leg_y = 8, 22

        # 先画远腿，再画近腿，近腿会自然盖住远腿。
        _rect(surface, back_pants, back_leg_x, 18, 3, back_leg_y - 17)
        _rect(surface, back_shoes, back_leg_x, back_leg_y, 4, 2)
        _rect(surface, pants, front_leg_x, 18, 3, front_leg_y - 17)
        _rect(surface, shoes, front_leg_x, front_leg_y, 4, 2)
    else:
        left_leg_y = 21
        right_leg_y = 21
        left_leg_x = 4
        right_leg_x = 10
        if frame == 1:
            left_leg_y = 20
            right_leg_y = 22
            left_leg_x = 3
            right_leg_x = 11
        elif frame == 2:
            left_leg_y = 22
            right_leg_y = 20
            left_leg_x = 5
            right_leg_x = 9

        # 腿（先画腿，再画身体盖住裤腰）
        _rect(surface, pants, left_leg_x, 18, 3, left_leg_y - 17)
        _rect(surface, pants, right_leg_x, 18, 3, right_leg_y - 17)
        _rect(surface, shoes, left_leg_x - 1, left_leg_y, 4, 2)
        _rect(surface, shoes, right_leg_x, right_leg_y, 4, 2)

    # 身体
    _rect(surface, shirt, 4, 11, 8, 8)
    _rect(surface, shirt_dark, 4, 17, 8, 2)  # 衣服下摆阴影
    _rect(surface, accent, 7, 12, 2, 5)      # 围裙带 / 衣扣

    # 手臂：行走时前后摆。
    # 侧视时主要看到靠近镜头的这一条手臂，另一条只留一道暗边，
    # 否则会像正面一样两边各伸一只手，侧脸就白画了。
    arm_offset = 0 if frame == 0 else (1 if frame == 1 else -1)
    if direction in ("left", "right"):
        _rect(surface, _darken(shirt, 18), 5, 12 - arm_offset, 1, 4)
        _rect(surface, shirt_dark, 7, 12 + arm_offset, 2, 4)
        _rect(surface, skin, 7, 16 + arm_offset, 2, 2)
    else:
        _rect(surface, shirt_dark, 2, 12 + arm_offset, 2, 4)
        _rect(surface, shirt_dark, 12, 12 - arm_offset, 2, 4)
        _rect(surface, skin, 2, 16 + arm_offset, 2, 2)
        _rect(surface, skin, 12, 16 - arm_offset, 2, 2)

    # 头
    _rect(surface, skin, 5, 5, 6, 7)

    # 头发 / 帽子
    if accessory == "cap":
        _rect(surface, hair, 4, 3, 8, 3)
        _rect(surface, palette["hat"], 4, 2, 8, 3)
        _rect(surface, accent, 3, 4, 10, 2)   # 帽檐
    elif accessory == "straw":
        _rect(surface, hair, 4, 3, 8, 3)
        _rect(surface, palette["hat"], 4, 1, 8, 4)
        _rect(surface, _lighten(palette["hat"], 20), 2, 4, 12, 2)
    elif accessory == "scarf":
        _rect(surface, hair, 4, 3, 8, 4)
        _rect(surface, palette["hat"], 4, 2, 8, 2)
        _rect(surface, accent, 4, 9, 8, 2)    # 脖子上的头巾
        _rect(surface, accent, 11, 10, 2, 4)  # 头巾垂下来的一角
    elif accessory == "beret":
        _rect(surface, hair, 4, 3, 8, 4)
        _rect(surface, palette["hat"], 4, 1, 8, 4)
        _rect(surface, _lighten(palette["hat"], 28), 6, 0, 4, 2)
        _rect(surface, palette["hat"], 11, 4, 3, 1)
    else:
        _rect(surface, hair, 4, 3, 8, 4)

    # 五官：朝上时只留后脑勺
    if direction == "up":
        _rect(surface, hair, 5, 6, 6, 5)
    elif direction == "down":
        _rect(surface, (40, 34, 32), 6, 7, 1, 2)
        _rect(surface, (40, 34, 32), 9, 7, 1, 2)
        _rect(surface, _darken(skin, 30), 7, 10, 2, 1)
    elif direction == "left":
        # 侧脸：一只眼睛靠近前方，鼻尖在脸的左缘，后脑勺的头发只盖住右后侧。
        # 之前把一整块头发画到眼睛高度（x=8..11），看起来像戴了眼罩。
        _rect(surface, (40, 34, 32), 6, 7, 1, 2)      # 眼睛
        _rect(surface, skin, 4, 8, 1, 2)               # 鼻尖，微微突出脸外
        _rect(surface, _darken(skin, 30), 5, 10, 2, 1) # 下巴阴影
        _rect(surface, hair, 9, 5, 3, 4)               # 后脑勺的头发

    return surface


@lru_cache(maxsize=32)
def make_character_frames(look_name: str) -> dict[str, list[pygame.Surface]]:
    """返回 `{方向: [站立, 迈左脚, 迈右脚]}` 的放大后角色图。

    参数 look_name 是 "player" 或 `data.py` 里的角色 id。
    lru_cache 会缓存结果，避免每帧重复画小人。
    """
    if look_name == "player":
        palette = PLAYER_LOOK
    else:
        palette = NPC_LOOKS.get(look_name, PLAYER_LOOK)

    frames: dict[str, list[pygame.Surface]] = {}
    for direction in ("down", "up", "left", "right"):
        directional: list[pygame.Surface] = []
        for frame in range(3):
            # 右向用"左向"作画再水平镜像，这样眼睛、头发、脚步都自然对称。
            draw_direction = "left" if direction == "right" else direction
            small = _draw_character(palette, draw_direction, frame)
            # 最近邻放大 2 倍：边缘保持硬，不会变糊。
            # scale 的第二个参数是目标尺寸；flip 的布尔参数依次控制水平、垂直翻转。
            large = pygame.transform.scale(small, (32, 48))
            if direction == "right":
                large = pygame.transform.flip(large, True, False)
            directional.append(large)
        frames[direction] = directional
    return frames


# ---------------------------------------------------------------------------
# 树、栅栏、石头
# ---------------------------------------------------------------------------


@lru_cache(maxsize=8)
def make_tree(variant: int = 0) -> pygame.Surface:
    """一棵 64x80 的像素树，底部对齐。variant 让树看起来不完全一样。"""
    surface = pygame.Surface((64, 80), pygame.SRCALPHA)
    offsets = ((0, 0), (3, -2), (-3, 2), (0, 3))
    dx, dy = offsets[variant % len(offsets)]

    # 树干
    _rect(surface, COLOR_TRUNK, 29 + dx, 52 + dy, 7, 26)
    _rect(surface, _darken(COLOR_TRUNK, 24), 33 + dx, 52 + dy, 3, 26)

    # 树冠：三个深色圆打底，再用亮色像素点出层次。
    pygame.draw.circle(surface, COLOR_LEAF_DARK, (32 + dx, 34 + dy), 24)
    pygame.draw.circle(surface, COLOR_LEAF, (22 + dx, 30 + dy), 17)
    pygame.draw.circle(surface, COLOR_LEAF, (43 + dx, 30 + dy), 17)
    pygame.draw.circle(surface, COLOR_LEAF_LIGHT, (27 + dx, 22 + dy), 12)
    pygame.draw.circle(surface, COLOR_LEAF_LIGHT, (40 + dx, 25 + dy), 9)

    # 少量高光方块，模拟像素画里的"点簇"。
    for x, y in ((18, 24), (26, 18), (44, 23), (48, 32), (24, 38), (38, 40)):
        _rect(surface, _lighten(COLOR_LEAF_LIGHT, 18), x + dx, y + dy, 3, 3)

    return surface


@lru_cache(maxsize=8)
def make_tree_stack(variant: int = 0) -> pygame.Surface:
    """`make_tree()` 的 Sprite Stack 版本：在 2D 轮廓后面再挤出 9 层剪影（共 10 层）。

    和 make_tree() 的区别只有"厚度"：
    - 第 0 层仍是 make_tree(variant) 的原图，树叶高光和树干细节都在；
    - 后面的 9 层由 extrude_stack() 自动生成：越靠后越暗，每层向右上偏 2px；
    - 返回尺寸从 64x80 变成 82x98（10 层 → 多出 18x18）；
    - 放置时配合 TREE_STACK_SHIFT（y 提前 18），底边/base_y 与原树完全一致。

    为什么要 lru_cache？
    合成一次要画 10 层。缓存之后，同一种 variant 只合成一次；主循环拿到的
    仍然是一张普通 Surface，只做一次 blit。若以后要加朝向，就把朝向也加入
    缓存键（例如 make_tree_stack(variant, facing)）。
    """
    return extrude_stack(
        make_tree(variant),
        depth=TREE_STACK_DEPTH,
        near_shade=0.82,
        far_shade=0.46,
    )


@lru_cache(maxsize=4)
def make_fence(horizontal: bool) -> pygame.Surface:
    """一格栅栏。横排和竖排长得不一样，否则竖着看会像梯子。"""
    surface = pygame.Surface((32, 32), pygame.SRCALPHA)
    if horizontal:
        # 两根立柱 + 两条横杆
        _rect(surface, COLOR_FENCE_DARK, 3, 10, 4, 20)
        _rect(surface, COLOR_FENCE, 4, 11, 2, 18)
        _rect(surface, COLOR_FENCE_DARK, 25, 10, 4, 20)
        _rect(surface, COLOR_FENCE, 26, 11, 2, 18)
        _rect(surface, COLOR_FENCE_DARK, 0, 14, 32, 5)
        _rect(surface, COLOR_FENCE, 0, 15, 32, 2)
        _rect(surface, COLOR_FENCE_DARK, 0, 23, 32, 4)
        _rect(surface, COLOR_FENCE, 0, 24, 32, 2)
    else:
        # 竖排：两根横杆改成竖杆
        _rect(surface, COLOR_FENCE_DARK, 7, 2, 4, 28)
        _rect(surface, COLOR_FENCE, 8, 3, 2, 26)
        _rect(surface, COLOR_FENCE_DARK, 21, 2, 4, 28)
        _rect(surface, COLOR_FENCE, 22, 3, 2, 26)
        _rect(surface, COLOR_FENCE_DARK, 10, 4, 12, 4)
        _rect(surface, COLOR_FENCE, 10, 5, 12, 2)
        _rect(surface, COLOR_FENCE_DARK, 10, 24, 12, 4)
        _rect(surface, COLOR_FENCE, 10, 25, 12, 2)
    return surface


@lru_cache(maxsize=4)
def make_rock(variant: int = 0) -> pygame.Surface:
    """一块 32x24 的石头，用作海边/路边的点缀。"""
    surface = pygame.Surface((32, 24), pygame.SRCALPHA)
    _rect(surface, _darken(COLOR_ROCK, 36), 4, 14, 24, 8)
    pygame.draw.polygon(
        surface,
        COLOR_ROCK,
        [(6, 18), (10, 8), (20, 5), (28, 12), (26, 20), (10, 21)],
    )
    pygame.draw.polygon(
        surface,
        COLOR_ROCK_LIGHT,
        [(10, 10), (18, 7), (22, 11), (15, 13)],
    )
    return surface


# ---------------------------------------------------------------------------
# 建筑
# ---------------------------------------------------------------------------


def _draw_sign(
    surface: pygame.Surface,
    text: str,
    x: int,
    y: int,
    width: int,
) -> None:
    """在建筑上画一块小招牌。文字用中文字体渲染。"""
    # render(text, antialias, color) 返回新的文字 Surface，不会直接画到窗口。
    font = load_font(12)
    label = font.render(text, True, (244, 226, 188))
    board_width = max(width, label.get_width() + 8)
    board = pygame.Surface((board_width, 18), pygame.SRCALPHA)
    board.fill((92, 62, 40))
    pygame.draw.rect(board, (196, 158, 104), (0, 0, board_width, 18), 1)
    board.blit(label, ((board_width - label.get_width()) // 2, 3))
    # 以传入的 x 为“中心偏左”的基准，宽度变化时向两边扩展。
    surface.blit(board, (x - (board_width - width) // 2, y))


def make_building(
    name: str,
    width: int,
    height: int,
    kind: str,
    roof_color=(150, 74, 62),
) -> pygame.Surface:
    """画一栋建筑。kind 决定外观：house / stall / shed / studio。

    width/height 是像素尺寸（格子数 * TILE），由 tilemap 传入。
    返回值带 alpha，底部对齐建筑矩形底边。
    """
    surface = pygame.Surface((width, height), pygame.SRCALPHA)

    # 底部阴影，让建筑"踩"在地上而不是飘着。
    pygame.draw.ellipse(
        surface,
        (28, 34, 30, 70),
        (max(0, width // 2 - width // 3), height - 14, width * 2 // 3, 16),
    )

    if kind == "stall":
        # 鱼摊：四根柱子 + 条纹雨棚 + 柜台 + 鱼箱
        _rect(surface, (118, 84, 54), 8, 18, 6, height - 30)
        _rect(surface, (118, 84, 54), width - 14, 18, 6, height - 30)
        _rect(surface, (150, 112, 70), 10, height - 26, width - 20, 12)
        _rect(surface, (112, 78, 48), 10, height - 15, width - 20, 6)

        # 雨棚：红白条纹
        stripe_width = max(10, width // 7)
        for index in range(7):
            x = 4 + index * stripe_width
            color = (198, 86, 74) if index % 2 == 0 else (232, 220, 194)
            pygame.draw.polygon(
                surface,
                color,
                [(x, 8), (x + stripe_width, 8), (x + stripe_width - 4, 26), (x + 4, 26)],
            )
            _rect(surface, (120, 66, 54), x, 26, stripe_width, 3)

        # 柜台上的鱼
        for x in range(20, width - 30, 26):
            _rect(surface, (176, 196, 204), x, height - 34, 14, 5)
            _rect(surface, (210, 226, 230), x + 2, height - 36, 7, 3)
            _rect(surface, (70, 90, 100), x + 12, height - 34, 3, 3)

        _draw_sign(surface, name, width // 2 - 30, 30, 60)
        return surface

    if kind == "shed":
        # 修船棚：木板墙 + 斜屋顶 + 大门 + 挂着的工具
        _rect(surface, (112, 82, 56), 4, 26, width - 8, height - 30)
        for y in range(30, height - 6, 8):
            _rect(surface, (94, 68, 46), 4, y, width - 8, 1)
        pygame.draw.polygon(
            surface,
            roof_color,
            [(0, 28), (width // 2, 4), (width, 28)],
        )
        pygame.draw.polygon(
            surface,
            _lighten(roof_color, 18),
            [(6, 26), (width // 2, 8), (width // 2, 15), (18, 26)],
        )
        # 大门
        _rect(surface, (66, 48, 36), width // 2 - 18, height - 42, 36, 38)
        _rect(surface, (94, 68, 46), width // 2 - 15, height - 39, 30, 32)
        _rect(surface, (54, 40, 30), width // 2 - 2, height - 39, 4, 32)
        # 窗户和工具
        _rect(surface, (72, 96, 108), 14, 36, 22, 18)
        _rect(surface, (150, 190, 210), 16, 38, 18, 14)
        _rect(surface, (92, 74, 58), width - 34, 34, 16, 4)
        _draw_sign(surface, name, width // 2 - 30, 30, 60)
        return surface

    if kind == "studio":
        # 画室：奶油墙 + 蓝屋顶 + 大窗 + 门边的画架
        _rect(surface, (226, 214, 186), 4, 30, width - 8, height - 34)
        _rect(surface, (206, 192, 162), 4, height - 12, width - 8, 8)
        pygame.draw.polygon(
            surface,
            (72, 102, 132),
            [(0, 32), (width // 2, 6), (width, 32)],
        )
        pygame.draw.polygon(
            surface,
            (100, 136, 166),
            [(8, 30), (width // 2, 11), (width // 2, 18), (20, 30)],
        )
        # 大窗：十字窗框
        _rect(surface, (96, 74, 54), 18, 42, 34, 28)
        _rect(surface, (158, 200, 220), 21, 45, 28, 22)
        _rect(surface, (96, 74, 54), 34, 45, 3, 22)
        _rect(surface, (96, 74, 54), 21, 55, 28, 3)
        # 门
        _rect(surface, (110, 82, 58), width - 42, height - 42, 26, 38)
        _rect(surface, (140, 106, 72), width - 39, height - 39, 20, 32)
        _draw_sign(surface, name, width // 2 - 30, 30, 60)
        return surface

    # 默认 house：陈海生的老船屋
    _rect(surface, (150, 126, 96), 4, 30, width - 8, height - 32)
    for y in range(34, height - 8, 9):
        _rect(surface, (128, 104, 78), 4, y, width - 8, 1)
    pygame.draw.polygon(
        surface,
        roof_color,
        [(0, 32), (width // 2, 4), (width, 32)],
    )
    pygame.draw.polygon(
        surface,
        _lighten(roof_color, 20),
        [(8, 30), (width // 2, 9), (width // 2, 16), (20, 30)],
    )
    # 烟囱
    _rect(surface, (92, 74, 66), width - 42, 10, 14, 20)
    _rect(surface, (64, 52, 46), width - 44, 8, 18, 5)
    # 门和窗
    _rect(surface, (76, 52, 38), width // 2 - 16, height - 40, 32, 36)
    _rect(surface, (108, 78, 52), width // 2 - 12, height - 36, 24, 29)
    _rect(surface, (188, 160, 108), width // 2 - 15, height - 24, 3, 3)
    _rect(surface, (72, 104, 124), 16, 42, 24, 20)
    _rect(surface, (162, 202, 220), 18, 44, 20, 16)
    _rect(surface, (72, 104, 124), width - 40, 42, 24, 20)
    _rect(surface, (162, 202, 220), width - 38, 44, 20, 16)

    _draw_sign(surface, name, width // 2 - 34, 30, 68)
    return surface


@lru_cache(maxsize=8)
def make_building_stack(
    name: str,
    width: int,
    height: int,
    kind: str,
    roof_color=(150, 74, 62),
) -> pygame.Surface:
    """`make_building()` 的 Sprite Stack 版本（原型里只给"海生船屋"用）。

    参数和 make_building() 完全相同，方便 tilemap 里只换一个布尔开关：

        builder = make_building_stack if building.stacked else make_building

    合成结果：
    - 第 0 层是完整的房子（招牌、门窗、屋顶高光都在）；
    - 后 8 层是颜色更暗的剪影，每层向右上偏 2px，看起来像屋顶和右侧墙的厚度；
    - 160x96 的房子变成 176x112；配合 BUILDING_STACK_SHIFT（y 提前 16），
      房子底边仍等于 building.rect.bottom，碰撞矩形完全不用改。

    局限：剪影是单一平均色，不是逐层手绘的墙体/屋顶横截面，所以木纹和瓦片
    不会延伸到侧面；它证明的是"叠层 + 预渲染 + 底边锚定"的管线，而不是完整
    的 3D 渲染。lru_cache 的键是 (name, width, height, kind, roof_color)，
    同一栋楼只会合成一次。
    """
    return extrude_stack(
        make_building(name, width, height, kind, roof_color),
        depth=BUILDING_STACK_DEPTH,
        near_shade=0.80,
        far_shade=0.46,
    )


def make_boat(
    width: int,
    height: int,
    name: str,
    hull_color=(126, 72, 48),
    sail_color=(230, 220, 196),
) -> pygame.Surface:
    """画一条停在水上的小船。底部对齐，便于和水面叠在一起。"""
    surface = pygame.Surface((width, height), pygame.SRCALPHA)

    # 船身：梯形，底部窄一点
    hull = [
        (4, height - 24),
        (width - 4, height - 24),
        (width - 16, height - 4),
        (16, height - 4),
    ]
    pygame.draw.polygon(surface, _darken(hull_color, 30), hull)
    inner = [
        (10, height - 21),
        (width - 10, height - 21),
        (width - 18, height - 9),
        (18, height - 9),
    ]
    pygame.draw.polygon(surface, hull_color, inner)
    _rect(surface, (196, 156, 94), 8, height - 23, width - 16, 4)
    _rect(surface, _darken(hull_color, 50), width // 2 - 8, height - 18, 16, 9)

    # 桅杆和帆
    mast_x = width // 2
    _rect(surface, (92, 64, 42), mast_x - 2, 8, 4, height - 32)
    pygame.draw.polygon(
        surface,
        sail_color,
        [(mast_x + 2, 10), (width - 12, height - 30), (mast_x + 2, height - 34)],
    )
    pygame.draw.polygon(
        surface,
        _darken(sail_color, 26),
        [(mast_x - 2, 14), (16, height - 30), (mast_x - 2, height - 34)],
    )
    _rect(surface, (190, 80, 70), mast_x + 2, 7, 12, 5)  # 小旗

    font = load_font(11)
    label = font.render(name, True, (238, 224, 196))
    surface.blit(label, (width // 2 - label.get_width() // 2, height - 18))
    return surface


def make_easel() -> pygame.Surface:
    """苏遥写生用的画架。放在沙滩上作为地标。"""
    surface = pygame.Surface((40, 56), pygame.SRCALPHA)
    # 三脚架
    _rect(surface, (112, 82, 52), 18, 18, 3, 34)
    pygame.draw.line(surface, (112, 82, 52), (20, 20), (8, 52), 3)
    pygame.draw.line(surface, (112, 82, 52), (20, 20), (32, 52), 3)
    # 画布
    _rect(surface, (86, 64, 46), 4, 6, 32, 28)
    _rect(surface, (236, 230, 206), 7, 9, 26, 22)
    # 抽象的海和太阳
    _rect(surface, (78, 138, 172), 9, 22, 22, 7)
    _rect(surface, (226, 150, 92), 24, 12, 6, 6)
    _rect(surface, (244, 240, 218), 12, 14, 5, 3)
    return surface


@lru_cache(maxsize=4)
def make_crate(variant: int = 0) -> pygame.Surface:
    """鱼箱/木箱，给鱼摊和修船棚增加生活气。"""
    surface = pygame.Surface((28, 24), pygame.SRCALPHA)
    base = (146, 108, 66) if variant % 2 == 0 else (120, 92, 62)
    _rect(surface, _darken(base, 30), 1, 4, 26, 19)
    _rect(surface, base, 3, 6, 22, 15)
    _rect(surface, _darken(base, 18), 3, 10, 22, 2)
    _rect(surface, _lighten(base, 18), 6, 8, 4, 2)
    return surface
