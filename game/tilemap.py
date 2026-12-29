"""地图：地形、建筑、碰撞、可达性检查。

一张地图由两层组成：

1. **地形层（grid）**：每个格子是草地、沙滩、水、路、桥、树、栅栏之一。
   它决定"能不能走"和"地面长什么样"。
2. **物件层（drawables）**：建筑、船、树、栅栏、石头、画架。
   它们有像素坐标和 base_y，参与 y 排序，所以玩家可以走到建筑后面。
   其中"海生船屋"和 (16, 17) 的树使用了 Sprite Stack 预渲染贴图，
   但对外仍是普通 Surface + base_y，绘制与排序代码完全不用特殊处理。

为什么要分两层？
- 地形可以一次性画成一张大图（ground_surface），每帧只 blit 可见区域，很快；
- 建筑/树需要和角色按 y 排序，不能焊死在地面图里，否则玩家永远盖不住树。

坐标系统
--------
- 格子坐标 (col, row)：左上角是 (0, 0)。
- 像素坐标：`x = col * TILE`，`y = row * TILE`。
- 角色/物件的 `base_y` 是"脚底/底部"的 y。排序时按 base_y 从小到大画，
  后画的会盖住先画的，于是站在下方的人会挡住上方物体的底部。
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

import pygame

from game.art import (
    BUILDING_STACK_SHIFT,
    TREE_STACK_SHIFT,
    make_boat,
    make_building,
    make_building_stack,
    make_crate,
    make_easel,
    make_fence,
    make_rock,
    make_tree,
    make_tree_stack,
)
from settings import (
    COLOR_BRIDGE,
    COLOR_BRIDGE_DARK,
    COLOR_GRASS,
    COLOR_GRASS_DARK,
    COLOR_GRASS_LIGHT,
    COLOR_ROAD,
    COLOR_ROAD_DARK,
    COLOR_SAND,
    COLOR_SAND_DARK,
    COLOR_WATER,
    COLOR_WATER_DARK,
    COLOR_WATER_LIGHT,
    MAP_COLS,
    MAP_ROWS,
    TILE,
)

# 地形代码。用字符而不是枚举，改地图时一眼能看懂。
GRASS = "."
SAND = ","
WATER = "~"
ROAD = "#"
BRIDGE = "="
TREE = "T"
FENCE = "F"

SOLID_TILES = {WATER, TREE, FENCE}

# 每个格子的像素矩形，缓存一下，避免每帧 new 很多 Rect。
_TILE_RECTS = [
    [pygame.Rect(col * TILE, row * TILE, TILE, TILE) for col in range(MAP_COLS)]
    for row in range(MAP_ROWS)
]

# ---------------------------------------------------------------------------
# Sprite Stack 原型开关
# ---------------------------------------------------------------------------
# 只把出生点左前方 (16, 17) 这一棵树换成堆叠贴图：
# - 它在开局画面正中间偏左，和旁边的普通树直接对比，很容易看出厚度；
# - 只换一棵，启动时只多合成一张图，不会拖慢整个地图。
# 想试别的树，把格子加进这个集合即可（_add_tree 会自动处理放置偏移）。
STACKED_TREE_TILES = frozenset({(16, 17)})


@dataclass
class Drawable:
    """任何需要参与 y 排序的东西：树、建筑、船、石头……

    Sprite Stack 合成后的贴图也复用这个类：它仍然只是一张 Surface、一组
    左上角坐标和一个 base_y。堆叠发生在"造贴图"阶段，不发生在 draw() 里。
    """

    surface: pygame.Surface
    x: int
    y: int
    base_y: int
    solid_rect: pygame.Rect | None = None

    def draw(self, target: pygame.Surface, camera) -> None:
        target.blit(self.surface, (self.x - camera.ix, self.y - camera.iy))


@dataclass
class Building:
    name: str
    npc_id: str
    tile_x: int
    tile_y: int
    tile_w: int
    tile_h: int
    kind: str
    roof_color: tuple[int, int, int] = (150, 74, 62)
    # True 时 ensure_surface() 用 make_building_stack() 生成堆叠贴图；
    # 默认 False 保持旧行为，碰撞矩形 rect 与 base_y 都不受这个开关影响。
    stacked: bool = False
    surface: pygame.Surface | None = None

    @property
    def rect(self) -> pygame.Rect:
        return pygame.Rect(
            self.tile_x * TILE,
            self.tile_y * TILE,
            self.tile_w * TILE,
            self.tile_h * TILE,
        )

    @property
    def base_y(self) -> int:
        return self.rect.bottom

    def ensure_surface(self) -> pygame.Surface:
        if self.surface is None:
            # 两个工厂函数签名一致、都返回 SRCALPHA Surface：
            # stacked=True 只是把 2D 平面图换成 Sprite Stack 合成图。
            builder = make_building_stack if self.stacked else make_building
            self.surface = builder(
                self.name,
                self.rect.width,
                self.rect.height,
                self.kind,
                self.roof_color,
            )
        return self.surface


@dataclass
class Boat:
    name: str
    tile_x: int
    tile_y: int
    tile_w: int
    tile_h: int
    hull_color: tuple[int, int, int] = (126, 72, 48)
    sail_color: tuple[int, int, int] = (230, 220, 196)
    surface: pygame.Surface | None = None

    @property
    def rect(self) -> pygame.Rect:
        return pygame.Rect(
            self.tile_x * TILE,
            self.tile_y * TILE,
            self.tile_w * TILE,
            self.tile_h * TILE,
        )

    @property
    def base_y(self) -> int:
        return self.rect.bottom

    def ensure_surface(self) -> pygame.Surface:
        if self.surface is None:
            self.surface = make_boat(
                self.rect.width,
                self.rect.height,
                self.name,
                self.hull_color,
                self.sail_color,
            )
        return self.surface


class TownMap:
    """渔夫小镇的完整地图。

    构造顺序很重要：
        1. 铺地形（海、沙滩、河、路、桥）
        2. 放建筑和船（同时登记碰撞矩形）
        3. 放树、栅栏、石头（避开路和建筑）
        4. 预渲染地面大图
    """

    def __init__(self) -> None:
        self.width = MAP_COLS
        self.height = MAP_ROWS
        self.grid: list[list[str]] = [
            [GRASS for _ in range(self.width)] for _ in range(self.height)
        ]
        self.solid_rects: list[pygame.Rect] = []
        self.drawables: list[Drawable] = []
        self.buildings: dict[str, Building] = {}
        self.boats: list[Boat] = []
        # 玩家出生点：桥南边的路上。
        self.spawn_tile = (19, 18)
        # 每个 NPC 的站位（格子坐标）。人物本身由 world.py 创建。
        self.npc_tiles: dict[str, tuple[int, int]] = {
            "chen_haisheng": (8, 28),
            "lin_xiaoman": (11, 21),
            "amu": (9, 13),
            "su_yao": (40, 28),
        }

        self._build_terrain()
        self._build_buildings()
        self._build_boats()
        self._build_nature()
        self.ground_surface = self._render_ground()
        self._validate_geometry()

    # ------------------------------------------------------------------
    # 1. 地形
    # ------------------------------------------------------------------

    def _fill(self, col: int, row: int, w: int, h: int, code: str) -> None:
        """把一块矩形区域刷成同一种地形，自动裁掉越界部分。"""
        # range 的终点不包含在内；max/min 把起止坐标裁到地图范围。
        for y in range(max(0, row), min(self.height, row + h)):
            for x in range(max(0, col), min(self.width, col + w)):
                self.grid[y][x] = code

    def _build_terrain(self) -> None:
        # 底部是海。用 MAP_ROWS - 31 而不是写死 3，
        # 这样以后在 settings.py 里调整地图高度，海面也会自动补满。
        self._fill(0, 31, MAP_COLS, MAP_ROWS - 31, WATER)
        # 海上面三行是沙滩。
        self._fill(0, 28, MAP_COLS, 3, SAND)

        # 一条从北到南的河，把镇子分成左右两半。河在 y=30 汇入大海。
        self._fill(21, 0, 3, 31, WATER)

        # 横贯全镇的主路。桥面正好跨过河。
        self._fill(0, 15, MAP_COLS, 2, ROAD)
        self._fill(21, 15, 3, 2, BRIDGE)

        # 从主路通向码头的竖路，以及伸进海里的木栈桥。
        self._fill(18, 17, 2, 14, ROAD)
        self._fill(18, 31, 3, 4, BRIDGE)

        # 通往四位居民的小路。用 ROAD（土路）和草地区分开。
        self._fill(8, 10, 2, 6, ROAD)     # 去阿木修船棚
        self._fill(8, 16, 2, 13, ROAD)    # 去陈海生船屋/海滩
        self._fill(11, 16, 2, 6, ROAD)    # 去林小满鱼摊
        self._fill(36, 16, 2, 12, ROAD)   # 去苏遥画室/沙滩

        # 鱼摊和画室门前各铺一小块空地，避免"门开在草里"。
        self._fill(12, 20, 5, 2, ROAD)
        self._fill(30, 25, 2, 3, ROAD)

    # ------------------------------------------------------------------
    # 2. 建筑和船
    # ------------------------------------------------------------------

    def _add_solid(self, rect: pygame.Rect) -> None:
        self.solid_rects.append(rect.copy())

    def _build_buildings(self) -> None:
        # Sprite Stack 原型：只给第一栋"海生船屋"打开 stacked，其他三栋仍用
        # 普通 2D 贴图，方便在游戏里直接对比。stacked 只影响贴图，不影响
        # tile_w/tile_h：碰撞仍按原来的 5x3 格矩形计算。
        definitions = [
            Building(
                name="海生船屋",
                npc_id="chen_haisheng",
                tile_x=3,
                tile_y=23,
                tile_w=5,
                tile_h=3,
                kind="house",
                roof_color=(146, 80, 66),
                stacked=True,
            ),
            Building(
                name="小满鱼摊",
                npc_id="lin_xiaoman",
                tile_x=13,
                tile_y=18,
                tile_w=4,
                tile_h=2,
                kind="stall",
            ),
            Building(
                name="阿木修船棚",
                npc_id="amu",
                tile_x=5,
                tile_y=7,
                tile_w=5,
                tile_h=3,
                kind="shed",
                roof_color=(96, 104, 118),
            ),
            Building(
                name="苏遥画室",
                npc_id="su_yao",
                tile_x=31,
                tile_y=22,
                tile_w=5,
                tile_h=3,
                kind="studio",
                roof_color=(78, 108, 140),
            ),
        ]

        for building in definitions:
            building.ensure_surface()
            self.buildings[building.npc_id] = building
            self._add_solid(building.rect)
            # 堆叠贴图比 rect 高（向上多出 16px）、也宽（向右多出 16px）。
            # 放置时只把贴图左上角往上提，让合成图里的第 0 层（完整原图）
            # 仍对齐 building.rect 的左上角；底边/base_y 保持 rect.bottom 不变。
            offset_x, offset_y = (
                BUILDING_STACK_SHIFT if building.stacked else (0, 0)
            )
            self.drawables.append(
                Drawable(
                    surface=building.surface,
                    x=building.rect.x + offset_x,
                    y=building.rect.y + offset_y,
                    base_y=building.rect.bottom,
                    solid_rect=building.rect,
                )
            )

        # 鱼摊旁边的鱼箱（不参与碰撞，纯装饰）。
        for col, row in ((12, 18), (12, 19), (17, 18)):
            crate = make_crate(col + row)
            self.drawables.append(
                Drawable(
                    surface=crate,
                    x=col * TILE + 2,
                    y=row * TILE + 8,
                    base_y=row * TILE + TILE,
                )
            )

        # 修船棚门口的木板和木箱。
        crate = make_crate(1)
        self.drawables.append(
            Drawable(
                surface=crate,
                x=10 * TILE + 4,
                y=10 * TILE + 6,
                base_y=11 * TILE,
            )
        )

        # 苏遥的画架：放在沙滩上，作为她的小地标。
        easel = make_easel()
        self.drawables.append(
            Drawable(
                surface=easel,
                x=39 * TILE + 2,
                y=27 * TILE + 8,
                base_y=28 * TILE + 8,
            )
        )

    def _build_boats(self) -> None:
        # 陈海生的"归潮"号：搁浅在船屋前的沙滩边。
        chen_boat = Boat(
            name="归潮",
            tile_x=9,
            tile_y=30,
            tile_w=3,
            tile_h=2,
            hull_color=(120, 72, 50),
            sail_color=(226, 216, 190),
        )
        # 林小满进货用的小渔船：停在码头外侧的水面上。
        lin_boat = Boat(
            name="小满号",
            tile_x=23,
            tile_y=31,
            tile_w=3,
            tile_h=2,
            hull_color=(96, 82, 66),
            sail_color=(214, 206, 186),
        )
        for boat in (chen_boat, lin_boat):
            boat.ensure_surface()
            self.boats.append(boat)
            self._add_solid(boat.rect)
            self.drawables.append(
                Drawable(
                    surface=boat.surface,
                    x=boat.rect.x,
                    y=boat.rect.y,
                    base_y=boat.rect.bottom,
                    solid_rect=boat.rect,
                )
            )

    # ------------------------------------------------------------------
    # 3. 树、栅栏、石头
    # ------------------------------------------------------------------

    def _is_free_for_decor(self, col: int, row: int) -> bool:
        """装饰物不能压到路、桥、水、建筑、NPC 站位和出生点。"""
        if not (0 <= col < self.width and 0 <= row < self.height):
            return False

        code = self.grid[row][col]
        if code not in (GRASS, SAND):
            return False

        rect = _TILE_RECTS[row][col]
        if any(rect.colliderect(solid) for solid in self.solid_rects):
            return False

        # 出生点和 NPC 周围留出空间，避免一开局就被树卡住。
        reserved = {self.spawn_tile, *self.npc_tiles.values()}
        for tile_col, tile_row in reserved:
            if abs(col - tile_col) <= 1 and abs(row - tile_row) <= 1:
                return False
        return True

    def _add_tree(self, col: int, row: int, variant: int) -> None:
        self.grid[row][col] = TREE
        stacked = (col, row) in STACKED_TREE_TILES
        tree = make_tree_stack(variant) if stacked else make_tree(variant)
        # 普通树是 64x80，左上角放在 (col*TILE - 16, row*TILE - 48)；
        # 堆叠树尺寸变成 82x98（向上、向右各多 18），但底边仍要落在
        # row*TILE + TILE。所以放置 y 要加上 TREE_STACK_SHIFT 的 -18：
        # 贴图变高了，y 却更小，底边才不动。x 不变，第 0 层左缘仍对齐原树。
        shift_x, shift_y = TREE_STACK_SHIFT if stacked else (0, 0)
        self.drawables.append(
            Drawable(
                surface=tree,
                x=col * TILE - 16 + shift_x,
                y=row * TILE - 48 + shift_y,
                base_y=row * TILE + TILE,
                solid_rect=_TILE_RECTS[row][col],
            )
        )

    def _add_fence_drawable(self, col: int, row: int) -> None:
        # 看左右有没有栅栏，决定画横排还是竖排。
        horizontal = (
            0 <= col - 1 < self.width and self.grid[row][col - 1] == FENCE
        ) or (
            0 <= col + 1 < self.width and self.grid[row][col + 1] == FENCE
        )
        fence = make_fence(horizontal)
        self.drawables.append(
            Drawable(
                surface=fence,
                x=col * TILE,
                y=row * TILE,
                base_y=row * TILE + TILE,
                solid_rect=_TILE_RECTS[row][col],
            )
        )

    def _add_rock(self, col: int, row: int, variant: int, solid: bool = True) -> None:
        rock = make_rock(variant)
        rect = pygame.Rect(col * TILE + 4, row * TILE + 8, 24, 16)
        if solid:
            self._add_solid(rect)
        self.drawables.append(
            Drawable(
                surface=rock,
                x=col * TILE,
                y=row * TILE + 8,
                base_y=row * TILE + 24,
                solid_rect=rect if solid else None,
            )
        )

    def _build_nature(self) -> None:
        # 手工放的树。为什么不用完全随机？
        # 因为随机很容易把唯一的路堵死；手工 + 可达性测试更可靠。
        tree_spots = [
            (2, 2), (4, 3), (7, 2), (12, 3), (15, 3), (19, 2),
            (26, 3), (30, 2), (34, 3), (38, 2), (41, 3),
            (2, 8), (13, 8), (16, 10), (27, 8), (29, 10), (41, 7),
            (2, 12), (4, 16), (13, 12), (16, 17), (26, 12), (28, 14),
            (41, 12), (2, 19), (4, 20), (16, 22), (25, 19), (27, 21),
            (41, 18), (14, 24), (24, 24), (28, 25), (33, 20), (41, 24),
            (2, 26), (5, 27), (12, 26), (16, 27), (26, 27), (34, 26),
        ]
        # 普通树调用 make_tree()，只有 STACKED_TREE_TILES 里的格子会走
        # make_tree_stack()；是否启用由 _add_tree() 统一判断。
        for index, (col, row) in enumerate(tree_spots):
            if self._is_free_for_decor(col, row):
                self._add_tree(col, row, index % 4)

        # 栅栏：围出小院子，但一定留出入口。
        # 分两步：先把所有栅栏格子写进 grid，再统一决定每格画横排还是竖排。
        # 如果边放边画，一排栅栏的第一格会因为"右边还没放"而画成竖排。
        fence_spots = [
            (4, 11), (4, 12), (4, 13), (4, 14),
            (5, 14), (6, 14), (7, 14),
            (17, 20), (17, 21),
            (30, 27), (31, 27), (32, 27),
        ]
        placed_fences: list[tuple[int, int]] = []
        for col, row in fence_spots:
            if self._is_free_for_decor(col, row):
                self.grid[row][col] = FENCE
                placed_fences.append((col, row))
        for col, row in placed_fences:
            self._add_fence_drawable(col, row)

        # 海边/路边的石头。放在远离 NPC 的位置，避免堵路。
        rock_spots = [
            (14, 29, 0), (20, 29, 1), (30, 29, 2), (33, 30, 0),
            (5, 29, 1), (42, 27, 2), (13, 25, 0), (32, 18, 1),
        ]
        for col, row, variant in rock_spots:
            if self._is_free_for_decor(col, row):
                self._add_rock(col, row, variant)

    # ------------------------------------------------------------------
    # 4. 地面预渲染
    # ------------------------------------------------------------------

    def _render_ground(self) -> pygame.Surface:
        """把所有地形画到一张大图上，之后每帧只取窗口可见部分。

        这是最常用的 2D 性能技巧：静态背景只画一次。
        如果不这么做，每帧要画 1496 个格子的草叶和水纹，没必要。
        """
        # Surface((宽, 高)) 创建离屏画布；convert() 匹配显示格式，
        # 所以调用前需要先用 display.set_mode 创建显示 Surface。
        surface = pygame.Surface(
            (self.width * TILE, self.height * TILE)
        ).convert()

        for row in range(self.height):
            for col in range(self.width):
                code = self.grid[row][col]
                rect = _TILE_RECTS[row][col]
                # 用坐标做随机种子，保证每次启动图案一样，不会闪。
                rng = random.Random(col * 92821 + row * 68917)

                if code in (GRASS, TREE, FENCE):
                    self._paint_grass(surface, rect, rng)
                elif code == SAND:
                    self._paint_sand(surface, rect, rng)
                elif code == WATER:
                    self._paint_water(surface, rect, rng)
                elif code == ROAD:
                    self._paint_road(surface, rect, rng)
                elif code == BRIDGE:
                    self._paint_bridge(surface, rect, rng)

        # 水岸泡沫：水格旁边不是水，就在交界处画一条浅色线。
        for row in range(self.height):
            for col in range(self.width):
                if self.grid[row][col] != WATER:
                    continue
                rect = _TILE_RECTS[row][col]
                if row > 0 and self.grid[row - 1][col] != WATER:
                    pygame.draw.rect(surface, COLOR_WATER_LIGHT, (rect.x, rect.y, TILE, 2))
                if row + 1 < self.height and self.grid[row + 1][col] != WATER:
                    pygame.draw.rect(
                        surface, COLOR_WATER_LIGHT, (rect.x, rect.y + TILE - 2, TILE, 2)
                    )
                if col > 0 and self.grid[row][col - 1] != WATER:
                    pygame.draw.rect(surface, COLOR_WATER_LIGHT, (rect.x, rect.y, 2, TILE))
                if col + 1 < self.width and self.grid[row][col + 1] != WATER:
                    pygame.draw.rect(
                        surface, COLOR_WATER_LIGHT, (rect.x + TILE - 2, rect.y, 2, TILE)
                    )

        return surface

    def _paint_grass(self, surface, rect, rng: random.Random) -> None:
        # 用两种绿色做棋盘式微差，避免整片草地死板。
        base = COLOR_GRASS if (rect.x // TILE + rect.y // TILE) % 2 == 0 else COLOR_GRASS_DARK
        surface.fill(base, rect)
        for _ in range(4):
            x = rect.x + rng.randint(2, TILE - 3)
            y = rect.y + rng.randint(4, TILE - 3)
            color = COLOR_GRASS_LIGHT if rng.random() < 0.5 else COLOR_GRASS_DARK
            pygame.draw.line(surface, color, (x, y), (x, y - 3), 1)

    def _paint_sand(self, surface, rect, rng: random.Random) -> None:
        surface.fill(COLOR_SAND, rect)
        for _ in range(6):
            x = rect.x + rng.randint(1, TILE - 2)
            y = rect.y + rng.randint(1, TILE - 2)
            pygame.draw.rect(surface, COLOR_SAND_DARK, (x, y, 1, 1))
        if rng.random() < 0.12:
            # 偶尔画一枚小贝壳
            x = rect.x + rng.randint(6, TILE - 8)
            y = rect.y + rng.randint(6, TILE - 8)
            pygame.draw.arc(surface, (246, 232, 204), (x, y, 6, 4), 0, 3.14, 1)

    def _paint_water(self, surface, rect, rng: random.Random) -> None:
        surface.fill(COLOR_WATER, rect)
        # 横向深浅条纹，模拟水面的层次。
        for y in range(rect.y, rect.y + TILE, 8):
            pygame.draw.rect(surface, COLOR_WATER_DARK, (rect.x, y, TILE, 2))
        for _ in range(3):
            x = rect.x + rng.randint(2, TILE - 12)
            y = rect.y + rng.randint(4, TILE - 6)
            pygame.draw.rect(surface, COLOR_WATER_LIGHT, (x, y, rng.randint(5, 10), 1))

    def _paint_road(self, surface, rect, rng: random.Random) -> None:
        surface.fill(COLOR_ROAD, rect)
        for _ in range(5):
            x = rect.x + rng.randint(1, TILE - 3)
            y = rect.y + rng.randint(1, TILE - 3)
            pygame.draw.rect(surface, COLOR_ROAD_DARK, (x, y, 2, 1))
        # 路边缘压暗，路面看起来更"陷"进草里。
        if rect.y // TILE == 15:
            pygame.draw.rect(surface, COLOR_ROAD_DARK, (rect.x, rect.y, TILE, 2))

    def _paint_bridge(self, surface, rect, rng: random.Random) -> None:
        surface.fill(COLOR_BRIDGE, rect)
        # 木板缝
        for y in range(rect.y, rect.y + TILE, 8):
            pygame.draw.rect(surface, COLOR_BRIDGE_DARK, (rect.x, y, TILE, 2))
        for x in (rect.x + 4, rect.x + TILE - 6):
            pygame.draw.rect(surface, COLOR_BRIDGE_DARK, (x, rect.y, 2, TILE))
        # 钉子
        for y in (rect.y + 3, rect.y + 19):
            pygame.draw.rect(surface, (226, 200, 150), (rect.x + 3, y, 2, 2))
            pygame.draw.rect(surface, (226, 200, 150), (rect.x + TILE - 5, y, 2, 2))

    # ------------------------------------------------------------------
    # 碰撞
    # ------------------------------------------------------------------

    def tile_at(self, col: int, row: int) -> str:
        if 0 <= col < self.width and 0 <= row < self.height:
            return self.grid[row][col]
        return WATER  # 地图外一律当水，防止走出边界

    def tile_walkable(self, col: int, row: int) -> bool:
        """格子中心能不能站人。用于 BFS 可达性检查。"""
        if not (0 <= col < self.width and 0 <= row < self.height):
            return False
        if self.grid[row][col] in SOLID_TILES:
            return False
        # 这里仅检查格子中心，是寻路近似；玩家移动使用更严格的 rect_walkable。
        center = _TILE_RECTS[row][col].center
        return not any(solid.collidepoint(center) for solid in self.solid_rects)

    def rect_walkable(self, rect: pygame.Rect) -> bool:
        """像素级碰撞：脚底矩形不能压到任何不可走的格子或物件。"""
        if (
            rect.left < 0
            or rect.top < 0
            or rect.right > self.width * TILE
            or rect.bottom > self.height * TILE
        ):
            return False

        # Rect 的 right/bottom 是排他边界：减 1 才是最后一个实际占用的像素。
        # // 将像素坐标映射回格子坐标。
        left = rect.left // TILE
        right = (rect.right - 1) // TILE
        top = rect.top // TILE
        bottom = (rect.bottom - 1) // TILE

        for row in range(top, bottom + 1):
            for col in range(left, right + 1):
                if self.grid[row][col] in SOLID_TILES:
                    return False

        for solid in self.solid_rects:
            if rect.colliderect(solid):
                return False
        return True

    # ------------------------------------------------------------------
    # 可达性检查
    # ------------------------------------------------------------------

    def reachable_tiles(self) -> set[tuple[int, int]]:
        """从出生点做 BFS，返回所有能走到的格子。

        这是地图设计的"保险丝"：如果某位 NPC 被树/栅栏围死，
        测试会直接失败，而不是等你玩到那里才发现。
        """
        start = self.spawn_tile
        if not self.tile_walkable(*start):
            return set()

        # BFS 按层访问四邻格；seen 避免重复入队及在环形路径中无限循环。
        seen = {start}
        queue = [start]
        while queue:
            col, row = queue.pop(0)
            for dc, dr in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nxt = (col + dc, row + dr)
                if nxt in seen:
                    continue
                if self.tile_walkable(*nxt):
                    seen.add(nxt)
                    queue.append(nxt)
        return seen

    def npc_reachable(self, npc_id: str) -> bool:
        """NPC 自己站的格子，或者它上下左右一格，能不能走到。"""
        col, row = self.npc_tiles[npc_id]
        reachable = self.reachable_tiles()
        # 集合交集非空表示自身或至少一个四邻格可从出生点到达。
        candidates = {(col, row)}
        for dc, dr in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            candidates.add((col + dc, row + dr))
        return bool(candidates & reachable)

    def _validate_geometry(self) -> None:
        """开发期自检：出错时直接抛异常，避免带着坏地图继续玩。"""
        if not self.tile_walkable(*self.spawn_tile):
            raise ValueError("出生点不可走，请检查 game/tilemap.py")

        for npc_id, (col, row) in self.npc_tiles.items():
            if not (0 <= col < self.width and 0 <= row < self.height):
                raise ValueError(f"{npc_id} 的站位越界")
            rect = _TILE_RECTS[row][col]
            if any(rect.colliderect(solid) for solid in self.solid_rects):
                raise ValueError(f"{npc_id} 的站位和建筑/船重叠")

    def building_for(self, npc_id: str) -> Building | None:
        return self.buildings.get(npc_id)
