# `game/tilemap.py`：地形、建筑、碰撞和"路到底通不通"

> 文件位置：`game/tilemap.py` · 731 行 · 难度：★★★★☆
>
> 前置阅读：[02-settings.md](02-settings.md)（`TILE`、`MAP_COLS`、`MAP_ROWS`）、[07-game-art.md](07-game-art.md)（建筑/树/船的图从哪来）、[09-game-camera.md](09-game-camera.md)（镜头怎么取景）。
>
> 读完后你应该能回答：
> - 为什么地图要分"地形层"和"物件层"，不能焊成一张大图？
> - 玩家为什么能走到树后面，却走不过树？
> - 加一栋房子要改哪几处，漏一处会怎样？
> - `tile_walkable()` 和 `rect_walkable()` 有什么区别，各自给谁用？
> - Sprite Stack 贴图变大了，为什么碰撞矩形和 `base_y` 完全不用跟着改？

---

## 0. 一句话定位

**`game/tilemap.py` 是小镇的"总平面图"：它铺地形、摆建筑和船、种树围栅栏、预渲染地面大图，并回答两个问题——"这个格子能不能走"和"这个脚底矩形能不能站"。**

它不负责画角色，也不负责移动角色；它只提供地图数据和碰撞判断。`world.py` 把玩家/NPC 放进来，`sprites.py` 每走一步都来问它。

---

## 1. 它在整个游戏里的位置

```
settings.py
  MAP_COLS=44  MAP_ROWS=38  TILE=32
  颜色常量
        │
        ▼
game/art.py ── make_building(_stack) / make_boat / make_tree(_stack) / make_fence / make_rock
        │                    │
        │                    ▼
        │            game/tilemap.py
        │              TownMap.__init__
        │                ├─ grid        38×44 字符（能不能走 + 地面）
        │                ├─ solid_rects 建筑/船/石头的碰撞矩形
        │                ├─ drawables   参与 y 排序的图
        │                ├─ buildings   npc_id → Building
        │                ├─ boats
        │                ├─ npc_tiles / spawn_tile
        │                ├─ _build_terrain  海/沙/河/路/桥
        │                ├─ _build_buildings
        │                ├─ _build_boats
        │                ├─ _build_nature
        │                ├─ _render_ground  → ground_surface
        │                └─ _validate_geometry
        │
        ▼
game/world.py
  Camera(MAP_COLS*TILE, MAP_ROWS*TILE)
  Player(spawn) / NPC(npc_tiles)
  draw:
    1) ground_surface 按镜头取一块
    2) drawables + NPC + player 按 base_y 排序后逐个 blit
        │
        ├──► game/sprites.py
        │      Player._can_stand → town_map.rect_walkable(feet)
        │
        └──► tests/test_map.py
               tile_walkable + reachable_tiles + solid_rects
```

一句话记住：**`art.py` 决定"长什么样"，`tilemap.py` 决定"放在哪、能不能走"，`world.py` 决定"这一帧谁先画"。**

---

## 2. 读之前必须懂的 5 个概念

### 2.1 两层地图：`grid` 和 `drawables`

`TownMap` 里有两套完全不同的数据：

| 层 | 数据结构 | 存什么 | 谁用 |
| --- | --- | --- | --- |
| 地形层 | `self.grid[row][col]`，字符 | 草地/沙/水/路/桥/树/栅栏 | 碰撞、地面预渲染、BFS |
| 物件层 | `self.drawables`，`Drawable` 列表 | 建筑、船、树、栅栏、石头、画架 | `world.draw()` 的 y 排序 |

为什么不能把建筑直接画进地面大图？因为地面大图是**一张画好就不再变的背景**。如果建筑焊在里面，玩家永远画在建筑上面——你走到树后面时，树不会挡住你，树干会从你脸上穿过去。

所以：**地面是背景，建筑/树是"可以挡住角色的贴纸"。** 贴纸按 `base_y` 排序，和角色一起画。

### 2.2 格子坐标和像素坐标

- 格子坐标 `(col, row)`：左上角 `(0, 0)`，`col` 向右，`row` 向下。
- 像素坐标：`x = col * TILE`，`y = row * TILE`。

`TILE = 32`，地图 `44×38` 格，所以像素尺寸是 `1408×1216`。窗口是 `960×640`，比地图小，镜头才有东西可以滚。

角色/物件的 `base_y` 是"脚底/底部"的 y。`world.draw()` 按 `base_y` **从小到大**排序，然后依次画：

```python
drawables.sort(key=lambda item: item.base_y)
for item in drawables:
    item.draw(screen, camera)
```

后画的盖住先画的，所以 `base_y` 越大（越靠下）越晚画、越在前。站在树下方的玩家会挡住树干底部；站在树上方的玩家会被树冠挡住。这就是"y 排序"。

### 2.3 预渲染地面 + 镜头取景

`_render_ground()` 把所有地形画到一张 `1408×1216` 的 `Surface` 上，之后每帧只 blit 窗口看到的那一块：

```python
screen.blit(
    self.town_map.ground_surface,
    (0, 0),
    pygame.Rect(self.camera.ix, self.camera.iy, SCREEN_WIDTH, SCREEN_HEIGHT),
)
```

`blit` 的第三个参数是"源矩形"：从大图的 `(camera.ix, camera.iy)` 开始，取 `960×640` 一块贴到屏幕左上角。这样每帧只需要一次 blit，而不是画 1672 个格子。

### 2.4 两种碰撞：格子中心 vs 脚底矩形

`tile_walkable(col, row)` 看的是**格子中心**：这个中心有没有落在 `SOLID_TILES` 或某个 `solid_rect` 里。它粗、快，适合 BFS。

`rect_walkable(rect)` 看的是**整个脚底矩形**：矩形覆盖到的所有格子都不能是水/树/栅栏，也不能和任何 `solid_rect` 相交。它细、准，适合玩家每帧移动。

两者不是"哪个更高级"，而是**用途不同**：BFS 只需要知道"这一格大概能不能站"，玩家需要知道"我这 20×12 的脚会不会卡进墙里"。

### 2.5 BFS：从出生点能不能走到 NPC

`reachable_tiles()` 从 `spawn_tile` 出发，每次走上下左右一格，能走就加入队列，最后返回所有能到的格子集合。

这是地图设计的"保险丝"：如果某位 NPC 被树、栅栏或建筑围死，测试会失败，而不是等你玩到那里才发现。注意它只看格子，不看像素，所以它和 `rect_walkable()` 的结论可能略有差异。

---

## 3. 代码地图

| 行号 | 内容 | 一句话 |
| --- | --- | --- |
| 1–22 | 模块 docstring | 两层设计、坐标系、`base_y` 排序 |
| 24–60 | imports | `random`、`dataclass`、`pygame`、`art`、`settings` |
| 62–71 | 地形字符 | `GRASS/SAND/WATER/ROAD/BRIDGE/TREE/FENCE` |
| 73–77 | `_TILE_RECTS` | 每格的 `pygame.Rect`，启动时建一次 |
| 79–86 | `STACKED_TREE_TILES` | Sprite Stack 开关：只让 `(16, 17)` 的树用堆叠贴图 |
| 89–104 | `Drawable` | 图 + 像素坐标 + `base_y` + 可选碰撞矩形 |
| 107–147 | `Building` | 建筑数据；`stacked` 开关；`rect/base_y/ensure_surface` |
| 150–183 | `Boat` | 船数据；同样有 `rect/base_y/ensure_surface` |
| 186–221 | `TownMap.__init__` | 出生点、NPC 站位、构造顺序 |
| 227–232 | `_fill()` | 刷一块矩形地形，自动裁剪越界 |
| 234–260 | `_build_terrain()` | 海、沙滩、河、主路、桥、支路、空地 |
| 266–267 | `_add_solid()` | 登记一个碰撞矩形（复制一份） |
| 269–368 | `_build_buildings()` | 四栋建筑 + 鱼箱/木板/画架装饰 |
| 370–403 | `_build_boats()` | “归潮”和“小满号” |
| 409–427 | `_is_free_for_decor()` | 装饰物能不能放在这一格 |
| 429–446 | `_add_tree()` | 写 `TREE`，加树的可绘制物 |
| 448–464 | `_add_fence_drawable()` | 根据左右邻居选横/竖栅栏 |
| 466–479 | `_add_rock()` | 石头；碰撞矩形比图小 |
| 481–523 | `_build_nature()` | 手工树位、两遍法栅栏、石头 |
| 529–578 | `_render_ground()` | 预渲染地面 + 水岸泡沫 |
| 580–588 | `_paint_grass()` | 棋盘式深浅 + 草叶 |
| 590–600 | `_paint_sand()` | 沙粒 + 偶尔贝壳 |
| 602–610 | `_paint_water()` | 横向暗纹 + 亮色水波 |
| 612–620 | `_paint_road()` | 土路 + 小石子 + 上边缘压暗 |
| 622–632 | `_paint_bridge()` | 木板缝、纵梁、钉子 |
| 638–641 | `tile_at()` | 越界一律当水 |
| 643–651 | `tile_walkable()` | 格子中心能不能站（BFS 用） |
| 653–678 | `rect_walkable()` | 脚底矩形能不能放（玩家用） |
| 684–706 | `reachable_tiles()` | 从出生点 BFS |
| 708–716 | `npc_reachable()` | NPC 自己或上下左右一格可达 |
| 718–728 | `_validate_geometry()` | 开发期自检，出错直接抛异常 |
| 730–731 | `building_for()` | `npc_id → Building` 或 `None` |

---

## 4. 逐段讲解

### 4.1 第 1–22 行：为什么分两层

模块 docstring 把设计动机写得很清楚：

```text
1. 地形层（grid）：每个格子是草地、沙滩、水、路、桥、树、栅栏之一。
   它决定"能不能走"和"地面长什么样"。
2. 物件层（drawables）：建筑、船、树、栅栏、石头、画架。
   它们有像素坐标和 base_y，参与 y 排序，所以玩家可以走到建筑后面。
```

再加一句关键结论：

> 建筑/树需要和角色按 y 排序，不能焊死在地面图里，否则玩家永远盖不住树。

这句话是整篇的纲。你后面看到的所有"为什么建筑要单独 `_add_solid`""为什么树要同时写 `grid` 和 `drawables`"，都是这句话的推论。

### 4.2 第 62–86 行：字符、`SOLID_TILES`、Rect 缓存和堆叠开关

地形用字符而不是枚举：

```python
GRASS = "."
SAND = ","
WATER = "~"
ROAD = "#"
BRIDGE = "="
TREE = "T"
FENCE = "F"

SOLID_TILES = {WATER, TREE, FENCE}
```

好处是打印出来一眼能看懂：

```python
for row in town.grid:
    print("".join(row))
```

你会看到 `~~~~` 的海、`####` 的路、`TTTT` 的树。用 `IntEnum` 或对象也行，但调试时没有字符直观。

`SOLID_TILES` 只包含水、树、栅栏。**`BRIDGE` 和 `ROAD` 是可走的**；`SAND`、`GRASS` 也可走。这个集合是 `tile_walkable()` 和 `rect_walkable()` 的共同判据。

`_TILE_RECTS` 在模块导入时就建好：

```python
_TILE_RECTS = [
    [pygame.Rect(col * TILE, row * TILE, TILE, TILE) for col in range(MAP_COLS)]
    for row in range(MAP_ROWS)
]
```

- 每格一个 `Rect`，共 `44×38=1672` 个；
- 碰撞、绘制、装饰检查都反复用它们，避免每帧 `new` 一堆 `Rect`；
- 创建 `Rect` 不需要 `pygame.display.set_mode()`，所以模块导入时就能建。

**注意：这些 `Rect` 是共享的可变对象。** `_add_tree()` / `_add_fence_drawable()` 直接把 `_TILE_RECTS[row][col]` 塞进 `Drawable.solid_rect`。如果以后有人对这些矩形调用 `move_ip()`，所有引用同一格的物件都会跟着变。当前代码没有这么做，但这是重构时要小心的地方。

紧接着是 Sprite Stack 原型的树开关（79–86 行）：

```python
STACKED_TREE_TILES = frozenset({(16, 17)})
```

- 用 `frozenset` 而不是 `list`：模块级常量不应该被顺手 `append`，`in` 查询也更快；
- 里面是**格子坐标** `(col, row)`，不是像素坐标；`_add_tree()` 直接拿 `(col, row) in STACKED_TREE_TILES` 判断；
- 只放 `(16, 17)`：它在出生点前的画面里很显眼，旁边就是普通树，方便同屏对比；其余 39 棵树保持普通贴图；
- 加别的树只要把格子加进集合，`_add_tree()` 会自动选工厂并加 `TREE_STACK_SHIFT`；但测试里有一条硬断言认 `(16, 17)`，扩大原型范围时要同步 `tests/test_sprite_stack.py`（见 19 篇）；
- 为什么树用格子集合，而建筑用 `Building.stacked`？建筑本身是带字段的 `Building` 实例，加一个布尔字段最自然；树是批量生成的，没有独立的 dataclass，用"位置白名单"改动最小。

### 4.3 第 89–183 行：`Drawable`、`Building`、`Boat`

`Drawable` 是"能画的东西"的最小契约：

```python
@dataclass
class Drawable:
    surface: pygame.Surface
    x: int
    y: int
    base_y: int
    solid_rect: pygame.Rect | None = None

    def draw(self, target, camera):
        target.blit(self.surface, (self.x - camera.ix, self.y - camera.iy))
```

- `x/y` 是图的左上角在世界里的像素坐标；
- `base_y` 只用于排序，不参与绘制；
- `solid_rect` 是"这个物件对应的碰撞矩形"的引用，但**真正的碰撞查询用的是 `TownMap.solid_rects`**，不是这个字段。`Drawable.solid_rect` 目前主要是给数据留个记录，F3 调试层也没有读它。
- `draw()` 用 `camera.ix/iy`（取整后的镜头坐标）做偏移，避免像素抖动（见 09 篇）。

`Building` 和 `Boat` 都是 dataclass，结构几乎一样：

```python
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
    stacked: bool = False          # True → ensure_surface() 走 make_building_stack()
    surface: pygame.Surface | None = None
```

三个关键属性：

```python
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
        # 两个工厂签名相同：stacked 只决定用平面图还是 Sprite Stack 合成图。
        builder = make_building_stack if self.stacked else make_building
        self.surface = builder(
            self.name,
            self.rect.width,
            self.rect.height,
            self.kind,
            self.roof_color,
        )
    return self.surface
```

- **`rect` 是格子坐标算出来的像素矩形**，每次访问都新建一个 `Rect`（不是缓存），所以外部拿到后可以放心改；
- **`base_y = rect.bottom`**，即建筑底边；排序时越靠下越晚画；
- **`ensure_surface()` 是延迟生成**：`surface` 初始是 `None`，第一次调用才让 `art.py` 画。当前 `_build_buildings()` 在构造时马上调用它，所以启动时还是会全部生成；这个设计主要是把"数据"和"画图"解耦，也方便以后做按需加载；
- **`stacked` 只影响用哪个贴图工厂，不改变 `rect`/`base_y`**。`make_building_stack()` 返回的图比 `rect` 宽 16、高 16（深度 9、步长 `(2,2)`），但碰撞矩形仍是原来的 5×3 格；
- **贴图变大后位置由调用方补偿**：`_build_buildings()` 给 `Drawable.y` 加上 `BUILDING_STACK_SHIFT`（即 `-16`），让合成图里的第 0 层（完整原图）仍与 `rect` 顶边对齐、底边仍落在 `rect.bottom`。`Building` 自己不必知道这个偏移；
- **`width/height` 是像素尺寸**，不是格子数。`art.make_building()` 依赖这一点，07 篇讲过。

`Boat` 的 `rect/base_y/ensure_surface` 完全同构，只是调用 `make_boat()`。

### 4.4 第 186–221 行：构造顺序，以及顺序错了会怎样

`__init__` 先准备数据：

```python
self.width = MAP_COLS
self.height = MAP_ROWS
self.grid = [[GRASS for _ in range(self.width)] for _ in range(self.height)]
self.solid_rects = []
self.drawables = []
self.buildings = {}
self.boats = []
self.spawn_tile = (19, 18)
self.npc_tiles = {
    "chen_haisheng": (8, 28),
    "lin_xiaoman": (11, 21),
    "amu": (9, 13),
    "su_yao": (40, 28),
}
```

然后按固定顺序构造：

```python
self._build_terrain()       # 1. 铺地形
self._build_buildings()     # 2. 建筑 + 碰撞 + 可绘制物
self._build_boats()         # 3. 船 + 碰撞 + 可绘制物
self._build_nature()        # 4. 树/栅栏/石头（避开路和建筑）
self.ground_surface = self._render_ground()  # 5. 预渲染
self._validate_geometry()   # 6. 自检
```

为什么不能换顺序：

| 交换 | 后果 |
| --- | --- |
| 建筑先于地形 | 建筑按草地/水面的坐标放下去，随后地形刷过来会把建筑脚下的格子改成路/水；碰撞和画面不一致 |
| 自然先于建筑 | `_is_free_for_decor()` 检查时 `solid_rects` 还是空的，树可能种进建筑 footprint，最后被建筑盖住或卡在墙里 |
| 预渲染先于自然 | 之后写进 `grid` 的 `TREE/FENCE` 不会反映到地面大图；如果你改的是水/路，画面会直接和碰撞脱节 |
| 自检放最后 | 这是对的：它要在所有碰撞都登记完之后检查；但代价是坏地图也会先花时间渲染一遍 |

一个具体的例子：`_build_nature()` 里的 `_is_free_for_decor()` 会查 `self.solid_rects`。如果建筑还没登记碰撞，树就会觉得"这块草地空的"，种下去之后 `_add_solid` 才把建筑矩形加进来——树已经在建筑里面了。

### 4.5 第 227–260 行：`_fill()` 和整个地形

`_fill()` 是一个带裁剪的矩形刷子：

```python
def _fill(self, col, row, w, h, code):
    for y in range(max(0, row), min(self.height, row + h)):
        for x in range(max(0, col), min(self.width, col + w)):
            self.grid[y][x] = code
```

`max(0, ...)` / `min(...)` 让越界的调用也能安全执行。比如 `_fill(0, 31, 44, 38-31, WATER)` 只刷 rows 31..37；如果你传 `_fill(-5, -5, 10, 10, WATER)`，只会刷到左上角 5×5。

`_build_terrain()` 的顺序是"从大块到小块"：

```python
# 1) 底部是海。用 MAP_ROWS - 31 而不是写死 3。
self._fill(0, 31, MAP_COLS, MAP_ROWS - 31, WATER)   # rows 31..37
# 2) 海上面三行是沙滩。
self._fill(0, 28, MAP_COLS, 3, SAND)                # rows 28..30

# 3) 一条从北到南的河，把镇子分成左右两半。河在 y=30 汇入大海。
self._fill(21, 0, 3, 31, WATER)                     # cols 21..23, rows 0..30

# 4) 横贯全镇的主路。桥面正好跨过河。
self._fill(0, 15, MAP_COLS, 2, ROAD)                # rows 15..16
self._fill(21, 15, 3, 2, BRIDGE)                    # cols 21..23

# 5) 从主路通向码头的竖路，以及伸进海里的木栈桥。
self._fill(18, 17, 2, 14, ROAD)                     # cols 18..19, rows 17..30
self._fill(18, 31, 3, 4, BRIDGE)                    # cols 18..20, rows 31..34

# 6) 四条支路
self._fill(8, 10, 2, 6, ROAD)                       # 去阿木修船棚
self._fill(8, 16, 2, 13, ROAD)                      # 去陈海生船屋/海滩
self._fill(11, 16, 2, 6, ROAD)                      # 去林小满鱼摊
self._fill(36, 16, 2, 12, ROAD)                     # 去苏遥画室/沙滩

# 7) 门前空地
self._fill(12, 20, 5, 2, ROAD)                      # 鱼摊门前
self._fill(30, 25, 2, 3, ROAD)                      # 画室门前
```

几个容易读错的点：

- **海从第 31 行开始**，沙滩是 28–30 行，所以南边有 3 行沙、7 行海（31–37）。河从 0 行一直流到 30 行，正好切穿沙滩，汇入海。
- **主路是 15–16 行**，石桥只覆盖河的 21–23 列。桥面先被主路刷成 `ROAD`，再被 `BRIDGE` 覆盖，所以桥是可走的 `=`。
- **竖路是 18–19 列**，从 17 行到 30 行；木栈桥是 18–20 列、31–34 行，伸进海里。栈桥比竖路宽一列，视觉上像码头。
- **四条支路**分别通向阿木（8–9 列、10–15 行）、陈海生/海滩（8–9 列、16–28 行）、林小满（11–12 列、16–21 行）、苏遥（36–37 列、16–27 行）。
- **门前空地**让鱼摊和画室的门不是直接开在草里。鱼摊门前是 12–16 列、20–21 行；画室门前是 30–31 列、25–27 行。
- 支路 `_fill(8, 16, 2, 13, ROAD)` 覆盖到第 28 行，会在沙滩上留下一条土路；这是故意的，陈海生站在 `(8, 28)`，脚下是路不是沙。

**为什么海要留到第 38 行？** 因为镜头有边界钳制。地图高 `38×32=1216`，窗口高 640，镜头最大 y 是 `1216-640=576`。玩家站在第 30 行（y≈960）时，镜头理想位置是 `960-320=640`，被钳到 576，玩家在屏幕上大约 y=384，不会被底部对话框挡住。如果地图只到第 31 行（高 992），镜头最大 y 只有 352，玩家会被压到屏幕底部 y≈608，正好被对话框盖住。多出来的 7 行海不是为了好看，是为了给镜头留出"往上让"的空间。

### 4.6 第 266–368 行：四栋建筑和纯装饰

`_add_solid()` 只做一件事：

```python
def _add_solid(self, rect):
    self.solid_rects.append(rect.copy())
```

**复制**很重要：调用方之后改自己的 `Rect`，不会影响已经登记的碰撞。

`_build_buildings()` 先定义四栋建筑：

| 名字 | `npc_id` | 格子坐标 | 尺寸 | `kind` | `roof_color` | `stacked` |
| --- | --- | --- | --- | --- | --- | --- |
| 海生船屋 | `chen_haisheng` | `(3, 23)` | 5×3 | `house` | `(146, 80, 66)` | `True`（原型） |
| 小满鱼摊 | `lin_xiaoman` | `(13, 18)` | 4×2 | `stall` | 默认，未使用 | 默认 `False` |
| 阿木修船棚 | `amu` | `(5, 7)` | 5×3 | `shed` | `(96, 104, 118)` | 默认 `False` |
| 苏遥画室 | `su_yao` | `(31, 22)` | 5×3 | `studio` | `(78, 108, 140)`（studio 分支实际硬编码蓝色） | 默认 `False` |

然后统一处理：

```python
for building in definitions:
    building.ensure_surface()
    self.buildings[building.npc_id] = building
    self._add_solid(building.rect)
    # 堆叠贴图向上、向右各多出 16px；放置时把 y 提前 16，
    # 合成图里的第 0 层（原图）仍与 rect 顶边对齐，底边仍是 rect.bottom。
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
```

这四行是"新增建筑"的模板：

1. `ensure_surface()` 让 `art.py` 画图（`stacked=True` 时自动改用堆叠工厂）；
2. `buildings[npc_id] = building` 供 `world.py` 查"这个 NPC 住哪"；
3. `_add_solid(rect)` 让碰撞认识它——始终登记原来的 `rect`，不是变大的贴图；
4. `drawables.append(...)` 让它参与 y 排序；堆叠版只是 `x/y` 加上 `BUILDING_STACK_SHIFT`，`base_y` 仍取 `rect.bottom`。

**漏掉第 3 步，玩家就能穿墙；漏掉第 4 步，建筑在图里消失但碰撞还在。** 这是 08 篇最重要的 checklist。

> **为什么只给海生船屋开 `stacked`？** 原型需要在真实画面里做 A/B 对比：同一屏里既有普通建筑（鱼摊、画室），也有一栋带厚度的房子。打开全部建筑只需给它们的 `Building(...)` 加 `stacked=True`，但要接受所有贴图各多合成 9 层、视觉风格也要统一调整。

接下来是三类纯装饰：

```python
# 鱼摊旁边的鱼箱（不参与碰撞，纯装饰）。
for col, row in ((12, 18), (12, 19), (17, 18)):
    crate = make_crate(col + row)
    self.drawables.append(Drawable(surface=crate, x=col*TILE+2, y=row*TILE+8,
                                   base_y=row*TILE+TILE))

# 修船棚门口的木板和木箱。
crate = make_crate(1)
self.drawables.append(Drawable(surface=crate, x=10*TILE+4, y=10*TILE+6,
                               base_y=11*TILE))

# 苏遥的画架：放在沙滩上。
easel = make_easel()
self.drawables.append(Drawable(surface=easel, x=39*TILE+2, y=27*TILE+8,
                               base_y=28*TILE+8))
```

它们只进 `drawables`，不进 `solid_rects`，所以可以踩过去。`base_y` 分别取"格子底边"或"图底边"，保证排序时和角色一致。

注意这些装饰写在 `_build_buildings()` 里，而不是 `_build_nature()`。方法名有点不准，但无伤大雅；读的时候知道"这里也放了几件小东西"就行。

### 4.7 第 370–403 行：两条船

```python
chen_boat = Boat(
    name="归潮",
    tile_x=9, tile_y=30, tile_w=3, tile_h=2,
    hull_color=(120, 72, 50),
    sail_color=(226, 216, 190),
)
lin_boat = Boat(
    name="小满号",
    tile_x=23, tile_y=31, tile_w=3, tile_h=2,
    hull_color=(96, 82, 66),
    sail_color=(214, 206, 186),
)
```

- **“归潮”**在 `(9, 30)`，占 2 行：第 30 行是沙滩，第 31 行是海，所以它看起来"搁浅在沙滩边"；
- **“小满号”**在 `(23, 31)`，整条都在海里，靠近木栈桥的东侧。

两条船都走和建筑一样的流程：`ensure_surface()` → `boats.append()` → `_add_solid(boat.rect)` → `drawables.append(...)`。所以船也是实体，玩家不能从船上走过去。

### 4.8 第 409–523 行：树、栅栏、石头的放置规则

`_is_free_for_decor(col, row)` 有四个条件：

```python
# 1) 必须在边界内
if not (0 <= col < self.width and 0 <= row < self.height):
    return False

# 2) 只能是草地或沙滩
code = self.grid[row][col]
if code not in (GRASS, SAND):
    return False

# 3) 不能和建筑/船/石头碰撞
rect = _TILE_RECTS[row][col]
if any(rect.colliderect(solid) for solid in self.solid_rects):
    return False

# 4) 出生点和 NPC 周围 1 格内不能放
reserved = {self.spawn_tile, *self.npc_tiles.values()}
for tile_col, tile_row in reserved:
    if abs(col - tile_col) <= 1 and abs(row - tile_row) <= 1:
        return False
return True
```

第 2 条意味着：**路、桥、水、树、栅栏上永远不会再放装饰。** 第 4 条是切比雪夫距离 ≤1 的 3×3 区域，避免一开局就被树卡住。

**为什么树是手工坐标，而不是全随机？**

```python
# 为什么不用完全随机？
# 因为随机很容易把唯一的路堵死；手工 + 可达性测试更可靠。
```

`_is_free_for_decor()` 只保证"不压在路/建筑/NPC 上"，**它不保证连通性**。随机撒树完全可能把一条 1 格宽的支路夹死；手工坐标 + `tests/test_map.py` 的 BFS 才是双保险。

树位列表有 41 个候选，实际种下 40 棵：`(4, 16)` 落在主路（rows 15–16）上，被第 2 条静默跳过。**“静默跳过”是这一节最值得注意的行为**：坐标写错不会报错，只会少一棵树。

`_add_tree()`：

```python
self.grid[row][col] = TREE
stacked = (col, row) in STACKED_TREE_TILES
tree = make_tree_stack(variant) if stacked else make_tree(variant)
# 堆叠树 82×98，比普通树（64×80）多出 18px；放置 y 提前 18，
# 使合成图的底边仍落在 row*TILE + TILE。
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
```

- 写 `grid` 是为了碰撞（`TREE` 在 `SOLID_TILES` 里）；
- 普通树是 64×80，`x-16` 让树冠左右居中，`y-48` 让树根落在格子底边附近；
- **`STACKED_TREE_TILES` 里的树**（当前只有 `(16, 17)`）改用 `make_tree_stack()`：10 层（1 原图 + 9 剪影）使贴图变成 82×98，向上、向右各多 18 像素；`TREE_STACK_SHIFT = (0, -18)` 让 `y` 提前 18，第 0 层仍在原位，底边仍是 `row*TILE + TILE`。`x` 不变，所以树的左缘仍对齐原位置，只是右侧和顶部多出"厚度"；
- **树没有 `_add_solid()`**，所以它不会出现在 `solid_rects` 里，F3 也不会给它画红框。它的碰撞完全靠 `grid`（大小仍是一个 32×32 的格子），与贴图多大无关。这一点和建筑不同，读 F3 时容易误会。

**栅栏的“两遍法”**：

```python
placed_fences: list[tuple[int, int]] = []
for col, row in fence_spots:
    if self._is_free_for_decor(col, row):
        self.grid[row][col] = FENCE
        placed_fences.append((col, row))

for col, row in placed_fences:
    self._add_fence_drawable(col, row)
```

如果边放边画，第一格栅栏在决定"横还是竖"时，右边的格子还没写成 `FENCE`，于是会被画成竖排；等第二格放下去，第一格已经画错了。两遍法先把所有 `FENCE` 写进 `grid`，再统一判断，第一格就能看到右邻居。

`_add_fence_drawable()` 的判断：

```python
horizontal = (
    0 <= col - 1 < self.width and self.grid[row][col - 1] == FENCE
) or (
    0 <= col + 1 < self.width and self.grid[row][col + 1] == FENCE
)
```

**只要左或右有栅栏，就画横排；否则画竖排。** 这解决了"一排栅栏的第一格"，但没有解决"转角"：拐角那一格如果右边也有栅栏，会被画成横排，和上方的竖排不完全接缝。当前地图的转角在 `(4, 14)`，就是这种情况。教学项目里可以接受；真要修，需要给 `make_fence()` 增加左上/右上/左下/右下四种转角图。

栅栏候选 12 个，实际放下 10 个：`(30, 27)` 和 `(31, 27)` 落在画室门前的 `ROAD` 空地（`_fill(30, 25, 2, 3, ROAD)`）上，被第 2 条跳过；只剩 `(32, 27)` 一根，按竖排画。也就是说，原本想围的画室小院少了两格。这是"静默跳过"的另一个例子。

石头：

```python
rect = pygame.Rect(col * TILE + 4, row * TILE + 8, 24, 16)
if solid:
    self._add_solid(rect)
self.drawables.append(Drawable(surface=rock, x=col*TILE, y=row*TILE+8,
                               base_y=row*TILE+24, solid_rect=rect))
```

- 图是 32×24，碰撞只有 24×16：左右各缩 4 像素，顶部对齐，底部缩 8 像素；
- 这是为了"脚可以稍微压到石头边缘"，走起来不会隔空卡住；
- 石头和建筑/船一样进 `solid_rects`，所以 F3 会画红框。

### 4.9 第 529–632 行：地面预渲染

`_render_ground()` 建一张不透明大图：

```python
surface = pygame.Surface((self.width * TILE, self.height * TILE)).convert()
```

- 没有 `SRCALPHA`，因为它是底层背景，不需要透明；
- `.convert()` 把格式转成和显示 Surface 一致，blit 更快；它要求已经 `set_mode()`，所以测试里也要先建一个 dummy display（`tests/test_map.py:25`）。

然后逐格画：

```python
for row in range(self.height):
    for col in range(self.width):
        code = self.grid[row][col]
        rect = _TILE_RECTS[row][col]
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
```

三个关键点：

1. **预渲染是为了性能。** 地图有 `44×38=1672` 格（docstring 里写的 1496 是旧地图的行数，`44×34` 才是 1496；现在 `MAP_ROWS=38`）。如果每帧画 1672 次草叶和水纹，60 FPS 下就是十万次绘制；预渲染后每帧只有一次大图 blit。
2. **`random.Random(col*92821 + row*68917)` 是固定种子。** 同一格每次启动都得到同一串随机数，草叶/沙粒/水波的位置不会变。如果直接用全局 `random`，每次启动图案都会变，甚至可能在重绘时闪烁。
3. **`TREE` 和 `FENCE` 也走 `_paint_grass`。** 地面只在树/栅栏下面铺草，真正的树和栅栏是 `drawables` 里的贴纸。所以 `grid` 里的 `TREE` 同时承担"碰撞"和"地面用草"两个职责。

各 `_paint_*` 的画法：

| 函数 | 画什么 |
| --- | --- |
| `_paint_grass` | 按 `(x//TILE + y//TILE) % 2` 选深/浅绿做棋盘；4 根 3 像素的草叶，随机亮/暗 |
| `_paint_sand` | 沙色底 + 6 个深色沙粒；12% 概率画一枚小贝壳（`pygame.draw.arc`） |
| `_paint_water` | 水色底 + 每 8 像素一条深色横纹 + 3 条随机亮色短波 |
| `_paint_road` | 土色底 + 5 颗小石子；**只有 `rect.y // TILE == 15` 时**才压暗上边缘 |
| `_paint_bridge` | 木色底 + 每 8 像素一条板缝 + 两条纵梁 + 两排钉子 |

`_paint_road` 的 `if rect.y // TILE == 15` 只处理主路的第一行，竖路和支路没有压暗边缘。这是一个视觉上的小不一致，不影响玩法；如果你想让所有路都有立体感，可以改成检查"上方是不是非路"。

最后画水岸泡沫：

```python
for row in range(self.height):
    for col in range(self.width):
        if self.grid[row][col] != WATER:
            continue
        rect = _TILE_RECTS[row][col]
        if row > 0 and self.grid[row - 1][col] != WATER:
            pygame.draw.rect(surface, COLOR_WATER_LIGHT, (rect.x, rect.y, TILE, 2))
        if row + 1 < self.height and self.grid[row + 1][col] != WATER:
            pygame.draw.rect(surface, COLOR_WATER_LIGHT,
                             (rect.x, rect.y + TILE - 2, TILE, 2))
        if col > 0 and self.grid[row][col - 1] != WATER:
            pygame.draw.rect(surface, COLOR_WATER_LIGHT, (rect.x, rect.y, 2, TILE))
        if col + 1 < self.width and self.grid[row][col + 1] != WATER:
            pygame.draw.rect(surface, COLOR_WATER_LIGHT,
                             (rect.x + TILE - 2, rect.y, 2, TILE))
```

四条边分别判断：上是水就画上边，下是水就画下边，左右同理。地图边缘不画（`row > 0` / `col + 1 < width`），因为外面没有"岸"。泡沫在所有地形画完之后统一加，所以会盖在水格边缘，形成一条 2 像素的浅色线。

### 4.10 第 638–678 行：两种碰撞

```python
def tile_at(self, col, row):
    if 0 <= col < self.width and 0 <= row < self.height:
        return self.grid[row][col]
    return WATER  # 地图外一律当水，防止走出边界
```

`tile_at()` 是"安全读取"：越界不抛 `IndexError`，而是返回 `WATER`。这样任何调用方都不用先判边界。

`tile_walkable()`：

```python
def tile_walkable(self, col, row):
    if not (0 <= col < self.width and 0 <= row < self.height):
        return False
    if self.grid[row][col] in SOLID_TILES:
        return False
    center = _TILE_RECTS[row][col].center
    return not any(solid.collidepoint(center) for solid in self.solid_rects)
```

- 先判越界；
- 再看地形字符；
- 最后看**格子中心**有没有落在建筑/船/石头的矩形里。

它用 `collidepoint(center)`，不是 `colliderect`。一个建筑矩形正好覆盖整格，所以中心一定在里面；石头矩形只有 24×16，中心也通常在里面。这个函数足够 BFS 用，但它不检查"脚的边缘"。

`rect_walkable()`：

```python
def rect_walkable(self, rect):
    if (rect.left < 0 or rect.top < 0
            or rect.right > self.width * TILE
            or rect.bottom > self.height * TILE):
        return False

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
```

- 先做地图边界检查；
- `(rect.right - 1)` / `(rect.bottom - 1)` 是为了处理"矩形右/下边界正好落在格子边界"的情况，避免多算一格；
- 然后检查矩形覆盖的所有格子；
- 最后和所有 `solid_rects` 做 AABB 碰撞。

两者的对比如下：

| | `tile_walkable` | `rect_walkable` |
| --- | --- | --- |
| 输入 | 格子 `(col,row)` | 像素矩形（脚底） |
| 精度 | 格子中心 | 整个矩形 |
| 检查地形 | 是 | 是 |
| 检查 `solid_rects` | 中心点 | 矩形相交 |
| 使用者 | `reachable_tiles()`、`npc_reachable()`、测试 | `Player._can_stand()` |
| 特点 | 粗、快、保守 | 细、准、每帧调用 |

`sprites.Player._can_stand()` 构造脚底矩形（`20×12`，`settings.py:50-51`），然后调用 `town_map.rect_walkable(feet)`；如果还有 NPC，再检查 `feet.colliderect(npc.feet_rect)`。所以玩家能贴着墙滑，BFS 却可能认为那一格"不能站"——这是两套精度不同的正常结果。

### 4.11 第 684–731 行：BFS、NPC 可达和自检

`reachable_tiles()`：

```python
start = self.spawn_tile
if not self.tile_walkable(*start):
    return set()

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
```

- 四邻域 BFS，不走斜线；
- 如果出生点本身不可走，直接返回空集合（随后 `_validate_geometry()` 会先抛异常）；
- `queue.pop(0)` 是 O(n)，但地图只有 1672 格，完全够用；真要优化可以换 `collections.deque`。

`npc_reachable()`：

```python
col, row = self.npc_tiles[npc_id]
reachable = self.reachable_tiles()
candidates = {(col, row)}
for dc, dr in ((1, 0), (-1, 0), (0, 1), (0, -1)):
    candidates.add((col + dc, row + dr))
return bool(candidates & reachable)
```

它允许"站在 NPC 自己那一格，或者上下左右一格"。为什么？因为玩家不需要和 NPC 完全重叠才能说话，`INTERACT_DISTANCE` 是 54 像素；而且 NPC 站位有时在建筑门口，玩家实际能站的往往是旁边一格。

`_validate_geometry()`：

```python
if not self.tile_walkable(*self.spawn_tile):
    raise ValueError("出生点不可走，请检查 game/tilemap.py")

for npc_id, (col, row) in self.npc_tiles.items():
    if not (0 <= col < self.width and 0 <= row < self.height):
        raise ValueError(f"{npc_id} 的站位越界")
    rect = _TILE_RECTS[row][col]
    if any(rect.colliderect(solid) for solid in self.solid_rects):
        raise ValueError(f"{npc_id} 的站位和建筑/船重叠")
```

这是开发期自检：坏地图直接让游戏起不来，而不是带着 bug 继续跑。

但它有一个**覆盖盲区**：它只检查 `solid_rects`（建筑/船/石头），**不检查 `grid` 里的 `TREE/FENCE`，也不检查可达性**。如果 NPC 站在一棵树上，`_validate_geometry()` 不会报错；`tests/test_map.py` 的 BFS 测试可能会报（如果四个邻格都不可达），也可能不报（如果旁边刚好有路）。这是 08 篇最值得知道的一个边界。

`building_for()` 就是一行：

```python
def building_for(self, npc_id: str) -> Building | None:
    return self.buildings.get(npc_id)
```

`world.py` 用它拿 `home_name`；没有建筑时返回 `None`，`world` 会退回 `"渔夫小镇"`。

---

## 5. 关键函数逐个拆

### `TownMap.__init__() -> None`

- **职责**：建立整张地图，顺序是地形 → 建筑 → 船 → 自然 → 预渲染 → 自检。
- **副作用**：创建 `grid`、`solid_rects`、`drawables`、`buildings`、`boats`、`ground_surface`。
- **边界**：需要 `pygame.display.set_mode()` 已经调用过，否则 `_render_ground()` 的 `.convert()` 会报错。
- **失败方式**：`_validate_geometry()` 抛 `ValueError`，游戏直接不启动。

### `_fill(col, row, w, h, code) -> None`

- **输入**：左上角格子、宽高（格子数）、地形字符。
- **副作用**：改写 `self.grid`。
- **边界**：自动裁剪负坐标和越界部分；`w/h <= 0` 时什么都不做。
- **注意**：后刷的覆盖先刷的。`_build_terrain()` 的顺序就是"先大海、再沙滩、再河、再路、再桥"。

### `_is_free_for_decor(col, row) -> bool`

- **输入**：格子坐标。
- **输出**：这一格能不能放树/栅栏/石头。
- **四个条件**：边界内、`GRASS/SAND`、不与 `solid_rects` 相交、不在出生点/NPC 的 3×3 内。
- **不检查**：连通性、与已有树/栅栏的距离（因为树/栅栏不在 `solid_rects` 里，只在地形里；但第 2 条已经排除 `TREE/FENCE` 格）。
- **边界**：越界返回 `False`，不抛异常。

### `_add_tree(col, row, variant) -> None`

- **副作用**：`grid[row][col] = TREE`；往 `drawables` 加一棵树（普通 64×80，或 Stack 版 82×98）。
- **开关**：`(col, row) in STACKED_TREE_TILES`。Stack 版调用 `make_tree_stack()`，并在 `y` 上加 `TREE_STACK_SHIFT`（`-18`）；`base_y` 仍写 `row*TILE + TILE`。
- **碰撞**：只靠 `grid`，**不**进 `solid_rects`；贴图变大不影响 32×32 的碰撞格。
- **边界**：调用前应确保 `_is_free_for_decor()` 为真；本函数自己不检查。

### `_add_rock(col, row, variant, solid=True) -> None`

- **副作用**：可能 `_add_solid(rect)`；往 `drawables` 加石头。
- **碰撞矩形**：`(col*TILE+4, row*TILE+8, 24, 16)`，比 32×24 的图小。
- **边界**：`solid=False` 时只画不碰；当前没有调用方这么用。

### `_render_ground() -> pygame.Surface`

- **输出**：`1408×1216` 的不透明地面大图。
- **副作用**：大量绘制；需要 display surface。
- **边界**：`MAP_COLS/MAP_ROWS` 改了会自动跟着变；docstring 里的 "1496 格" 是旧数字。
- **谁在用**：`world.draw()` 的第一次 blit。

### `tile_at(col, row) -> str`

- **输出**：地形字符；越界返回 `WATER`。
- **边界**：负数、超过宽高都安全。
- **注意**：它不判断建筑/船，只读 `grid`。

### `tile_walkable(col, row) -> bool`

- **输出**：格子中心能不能站。
- **副作用**：无。
- **边界**：越界 `False`。
- **谁在用**：`reachable_tiles()`、`npc_reachable()`、`tests/test_map.py`。

### `rect_walkable(rect) -> bool`

- **输出**：像素矩形能不能放。
- **副作用**：无。
- **边界**：矩形碰到地图外 `False`；覆盖到的任一格是 `WATER/TREE/FENCE` 就 `False`；和任一 `solid_rect` 相交就 `False`。
- **谁在用**：`sprites.Player._can_stand()`，每帧最多调用两次（水平、垂直各一次）。

### `reachable_tiles() -> set[tuple[int, int]]`

- **输出**：从 `spawn_tile` 四邻域 BFS 能到的所有格子。
- **副作用**：每次调用都重新 BFS；测试会为每个 NPC 调一次。
- **边界**：出生点不可走时返回空集合。
- **谁在用**：`npc_reachable()`、F3 的"可走格"计数、`tests/test_map.py`。

### `npc_reachable(npc_id) -> bool`

- **输出**：NPC 自己或上下左右一格是否在可达集合里。
- **边界**：`npc_id` 不在 `npc_tiles` 里会 `KeyError`。
- **谁在用**：`tests/test_map.py`。

### `_validate_geometry() -> None`

- **副作用**：不通过时抛 `ValueError`。
- **检查**：出生点可走；NPC 站位在边界内；NPC 格子矩形不与 `solid_rects` 相交。
- **不检查**：NPC 是否站在 `TREE/FENCE` 上；NPC 是否真的可达。
- **谁在用**：`TownMap.__init__` 最后一行。

### `building_for(npc_id) -> Building | None`

- **输出**：`buildings` 字典里的建筑，没有则 `None`。
- **谁在用**：`world.py` 创建 NPC 时取 `home_name`；`_location_name()` 遍历 `buildings.values()`。

---

## 6. 和其他文件的配合

| 方向 | 文件 | 约定 |
| --- | --- | --- |
| 我调用 | `game/art.py` | `make_building(name, rect.width, rect.height, kind, roof_color)`；`make_boat(...)`；树/栅栏/石头 |
| 我调用 | `settings.py` | `MAP_COLS/MAP_ROWS/TILE`、颜色 |
| 我被调用 | `game/world.py` | `TownMap()`、`spawn_tile`、`npc_tiles`、`building_for`、`drawables`、`ground_surface` |
| 我被调用 | `game/sprites.py` | `rect_walkable(feet)`，每帧移动时 |
| 我被调用 | `tests/test_map.py` | `tile_walkable`、`reachable_tiles`、`npc_reachable`、`solid_rects`、`grid` |
| 数据契约 | `data.py` | `npc_tiles` 的键必须等于 `Character.id`，也等于 `NPC_LOOKS` 的键 |

### 6.1 和 `world.py` 的配合

`world.py` 做四件事：

```python
self.town_map = TownMap()

# 玩家出生点
spawn_col, spawn_row = self.town_map.spawn_tile
self.player = Player(spawn_col*TILE + TILE/2, spawn_row*TILE + TILE - 6)

# NPC：键来自 tilemap.npc_tiles，人设来自 data.py，房子来自 building_for
for character_id, (col, row) in self.town_map.npc_tiles.items():
    character = self.characters[character_id]
    building = self.town_map.building_for(character_id)
    ...

# 绘制：地面取景 → 合并 drawables + NPC + player → 按 base_y 排序
```

注意 `row*TILE + TILE - 6`：NPC 的脚底不是格子中心，而是格子底部往上 6 像素。这样角色看起来站在格子里，而不是浮在中间。

`world._location_name()` 里有一堆硬编码的格子范围：

```python
if 18*TILE <= px <= 21*TILE and py >= 31*TILE:
    return "木栈桥"
if 21*TILE <= px <= 24*TILE and 15*TILE <= py <= 17*TILE:
    return "石桥"
if py >= 28*TILE:
    return "南滩"
...
```

**这些范围和 `_build_terrain()` 是手动同步的。** 如果你把木栈桥从 18–20 列改到 24–26 列，HUD 还会说你在"木栈桥"的地方其实是海。改地图时别忘了搜 `world.py` 里的 `TILE`。

### 6.2 和 `sprites.py` 的配合

`Player._can_stand()` 只做两件事：

```python
if not town_map.rect_walkable(feet):
    return False
return not any(feet.colliderect(npc.feet_rect) for npc in npcs)
```

脚底矩形是 `20×12`（`settings.PLAYER_FEET_WIDTH/HEIGHT`），从角色位置往上偏 2 像素。它不关心 `grid` 细节，只把矩形交给 `rect_walkable()`；地图怎么判断是地图的事。这是很好的分层。

### 6.3 和测试的配合

`tests/test_map.py` 检查：

- 出生点可走；
- 每位 NPC 可达（BFS）；
- 每位 NPC 有建筑；
- NPC 站位不和建筑/船重叠；
- 地形里确实有 `WATER/SAND/GRASS/TREE/FENCE`；
- 水不可走；
- 越界矩形不可走。

Sprite Stack 原型另有 `tests/test_sprite_stack.py` 检查：堆叠画布尺寸、层序与锚点、非法参数、`make_*_stack()` 的缓存，以及 `TownMap` 里“只有海生船屋和 `(16, 17)` 的树用了堆叠贴图，且 `base_y`/碰撞矩形没变”。它和 `tests/test_map.py` 一起守住“换贴图不改玩法”的边界（见 19 篇）。

跑法：

```powershell
.\.venv\Scripts\python -m unittest discover -s tests -v
```

注意 `test_npc_tiles_do_not_overlap_buildings_or_boats` 里用的是硬编码 `pygame.Rect(col * 32, row * 32, 32, 32)`，不是 `TILE`。如果你改 `TILE`，这条测试会和地图脱节；这是测试代码的小债，不是 `tilemap.py` 的 bug。

### 6.4 一个重构思考：把"地图数据"从"建造代码"里拆出来

现在的 `_build_terrain()` 是一串 `_fill()` 调用，读起来像施工顺序，改起来也直观。但它有两个问题：

1. **地图形状和尺寸绑死。** `_fill(8, 16, 2, 13, ROAD)` 里的 13 是按 `MAP_ROWS=38` 算的；改地图高度，这些数字要重新推。
2. **放置是"命令式"的。** 树、栅栏、石头的位置散在三个列表里，没有统一的"地图文件"可以看全貌。

一种更可维护的做法是把地形写成 ASCII：

```python
TERRAIN = """
....TT....##....
...~~~~...##....
...
"""
```

然后写一个 `_load_ascii(TERRAIN)`，逐字符写 `grid`。建筑和 NPC 也可以放进一个 `MAP_OBJECTS` 列表。这样：

- 改地图 = 改文本，不用改 Python 缩进；
- 可以写一个测试，检查 ASCII 的行数/列数；
- 树/栅栏/石头的坐标和地形在同一张图上，不容易错位。

代价是：ASCII 地图在代码里很长，而且 `_fill()` 那种"刷一大块"的表达力会变弱。教学项目里，当前写法更容易讲清"先海、再沙、再河、再路"的顺序；真要重构，建议先抽 `TERRAIN`，保留 `_fill()` 作为辅助。

另一个更小的重构：`reachable_tiles()` 每次调用都重新 BFS，`npc_reachable()` 又为每个 NPC 调一次。可以在 `__init__` 末尾算一次缓存，或者用 `functools.cached_property`。地图是静态的，BFS 结果不会变，缓存很安全。

---

## 7. 怎么调试，以及四个常见坑

### 7.1 F3：看碰撞，不看画

按 `F3` 后，`world._draw_debug()` 会画：

- 红色：`town_map.solid_rects`（建筑、船、石头）；
- 黄色：每个 NPC 的 `feet_rect`；
- 绿色：玩家的 `feet_rect`；
- 左下角：FPS、玩家所在格、`len(reachable_tiles())`。

**树和栅栏不会出现在红框里**，因为它们的碰撞在 `grid` 里，不在 `solid_rects` 里。如果你看到一棵树没有红框，不等于它没有碰撞；试着撞一下，或者直接查 `tile_walkable()`。

同理，F3 的"可走格"是 `reachable_tiles()` 的结果，不是 `rect_walkable()` 的结果。两者精度不同，数字对不上是正常的。

### 7.2 截图模式

```powershell
.\.venv\Scripts\python main.py --screenshot map.png
```

它渲染一帧就退出，适合快速看地形/建筑的位置。注意它不会显示 F3 层；要检查碰撞，还是开窗口按 F3。

### 7.3 用 Python 直接查地图

不需要开窗口也能查（但要先建 dummy display，因为 `_render_ground()` 要 `convert()`）：

```python
import os
os.environ["SDL_VIDEODRIVER"] = "dummy"
import pygame
pygame.init()
pygame.display.set_mode((64, 64))

from game.tilemap import TownMap, TREE, FENCE

town = TownMap()
print("树:", sum(row.count(TREE) for row in town.grid))
print("栅栏:", sum(row.count(FENCE) for row in town.grid))
print("碰撞矩形:", len(town.solid_rects))
print("可走格:", len(town.reachable_tiles()))
print("陈海生可达:", town.npc_reachable("chen_haisheng"))

# 把地形打印成文本
for row in town.grid:
    print("".join(row))
```

想查某一格：

```python
print(town.tile_at(19, 18), town.tile_walkable(19, 18))
```

想查某个脚底矩形：

```python
print(town.rect_walkable(pygame.Rect(600, 580, 20, 12)))
```

### 7.4 四个常见坑

**坑 1：加了新建筑，忘了 `_add_solid()`。**

症状：建筑画出来了，但玩家能直接穿过去；F3 也看不到红框。

原因：`_build_buildings()` 的循环里，`_add_solid(building.rect)` 和 `drawables.append(...)` 是两件独立的事。只加 drawable 只影响画面，不影响碰撞。

修法：新建筑必须同时有 `self._add_solid(building.rect)` 和 `drawables.append(...)`；如果还有 NPC，别忘了 `buildings[npc_id] = building`。

**坑 2：把树放在唯一通道上。**

症状：测试 `test_every_npc_is_reachable` 失败，或者玩家走到某处突然过不去。

原因：`_is_free_for_decor()` 只检查"这一格不是路/水/建筑"，不检查"去掉这一格后路还通不通"。一条 1 格宽的支路，旁边种一棵树就可能夹死。

修法：先跑测试；如果失败，把树挪到路的另一侧，或者加宽路。手工树位 + BFS 测试就是为这个准备的。

**坑 3：改了地形，忘了预渲染顺序。**

症状：`grid` 里明明是水/路，画面上还是草；或者碰撞和画面不一致。

原因：`ground_surface` 是 `__init__` 里一次性画的。你在 `_build_nature()` 之后、或者在运行时改 `grid`，大图不会自动更新。

修法：所有地形改动都放在 `_build_terrain()` 里；如果确实要在之后改，重新调用 `_render_ground()`（并重新赋值 `ground_surface`）。开发期最省事的办法是重启游戏。

**坑 4：NPC 站位和碰撞矩形重叠。**

症状：游戏启动时直接抛 `ValueError: xxx 的站位和建筑/船重叠`。

原因：`npc_tiles` 里的格子落在建筑/船/石头的 `rect` 里。`_validate_geometry()` 会在 `__init__` 最后检查。

修法：把 NPC 挪到建筑门口的空地上，确保它的 32×32 格子和所有 `solid_rects` 不相交；然后跑 `tests/test_map.py` 确认 BFS 也能到。

**Sprite Stack 原型的额外注意点：**

1. **不要只改贴图工厂而不加偏移。** 直接把 82×98 的树放进 `(col*TILE-16, row*TILE-48)`，底边会向上缩 18px，树像浮起来，`base_y` 也不再对应画出来的底边。正确做法是同时应用 `*_STACK_SHIFT`。
2. **不要用贴图高度去改碰撞。** 堆叠贴图右边/上边多出来的部分只是“厚度”，真正占地的仍是 `building.rect` 或树的 32×32 格子。`tests/test_sprite_stack.py` 专门锁住这一点。
3. **换树的位置时记得同步开关。** `STACKED_TREE_TILES` 用的是格子坐标；把树从 `(16, 17)` 挪到别处后，如果不同时改集合，新位置会是普通树，而集合里那一格可能根本没有树。测试只硬断言 `(16, 17)` 是堆叠树，移动树时要一起更新测试。

**额外的源码观察（不是让你现在改，是读代码时别被绊住）：**

1. `_render_ground()` docstring 说"每帧要画 1496 个格子"，但 `44×38=1672`；1496 是 `44×34`，旧地图的行数。数字过时了，逻辑没问题。
2. 栅栏候选 12 个，实际只有 10 个：`(30,27)`、`(31,27)` 落在画室门前的 `ROAD` 上，被 `_is_free_for_decor()` 静默跳过。于是画室小院只剩 `(32,27)` 一根竖栅栏。
3. `tilemap.py` 给画室传的 `roof_color=(78,108,140)` 在 `art.make_building()` 的 studio 分支里没有被使用（studio 硬编码蓝色）。改屋顶颜色时改 `art.py`，不是改这里。
4. `_paint_road()` 只给第 15 行压暗上边缘，竖路/支路没有。纯视觉问题。

---

## 8. 动手改一改

### 练习 1（简单）：加一条从鱼摊通向沙滩的小路

在 `_build_terrain()` 的"门前空地"后面加一行：

```python
self._fill(12, 22, 2, 6, ROAD)   # 鱼摊门前向南，接到沙滩
```

它从 `(12, 22)` 开始，宽 2 格、高 6 格，覆盖 rows 22–27、cols 12–13，正好接上鱼摊门前空地（rows 20–21）和沙滩（row 28）。

改完做三件事：

1. 跑测试：`npc_reachable` 应该仍然全过；
2. 看 F3：新路应该可走，且不会把谁堵死；
3. 检查装饰：树位 `(12, 26)` 现在落在路上，会被 `_is_free_for_decor()` 跳过，树少一棵。这不是 bug，是"改地形会连带改变装饰放置"的正常现象。

思考：如果这条新路把某位 NPC 的唯一入口挤掉了，BFS 测试会怎么报？先改错一次，看看失败信息。

### 练习 2（中等）：加一栋新房子

在 `_build_buildings()` 的 `definitions` 列表里加：

```python
Building(
    name="新小屋",
    npc_id="new_npc",       # 必须和 data.py / npc_tiles 对上
    tile_x=24,
    tile_y=20,
    tile_w=4,
    tile_h=3,
    kind="house",
    roof_color=(120, 96, 72),
),
```

然后按 checklist 同步：

1. 确认 `(24, 20)` 到 `(27, 22)` 没有被水/路/树占用；建筑可以压草，但不要压河；
2. 如果这栋房子属于一个新 NPC，在 `data.py` 里加角色，在 `npc_tiles` 里加 `"new_npc": (x, y)`，并确保站位不在建筑矩形里；
3. `_add_solid()` 和 `drawables.append()` 已经由循环自动处理，不用手写；
4. 跑 `tests/test_map.py`：`test_every_npc_has_building` 会检查每个 `npc_tiles` 的键都有建筑；
5. 开游戏按 F3，确认红框和房子对齐，玩家撞得上去。

思考：如果你只加 `Building`、不加 `npc_tiles`，`test_every_npc_has_building` 会失败吗？不会——它遍历的是 `npc_tiles`，不是 `buildings`。这栋房子会变成"没有 NPC 的装饰建筑"。这算不算问题，取决于你的设计。

想让新房子也有 Sprite Stack 的厚度，只要给它加 `stacked=True`，循环里的 `BUILDING_STACK_SHIFT` 会自动处理放置；不用手改 `drawables` 的坐标。如果新房子改成了 `stacked=True`，记得 `tests/test_sprite_stack.py` 里"只有 `chen_haisheng` 开着 stacked"的断言也要跟着改——测试是在提醒你：原型范围变了。

### 练习 3（进阶）：挪走一棵树，并同步测试

选一棵你想挪的树，比如 `(14, 24)`：

1. 在 `tree_spots` 里把 `(14, 24)` 改成 `(15, 24)`（先确认 `(15, 24)` 是草地/沙滩，且不在 NPC 3×3 内）；
2. 跑测试，确认 BFS 仍然全过；
3. 开 F3 看新位置，确认树没有压到路或建筑；
4. 如果你想加一条"这棵树必须在这里"的测试，可以写：

```python
def test_tree_moved(self) -> None:
    self.assertEqual(self.town.grid[24][15], TREE)
    self.assertNotEqual(self.town.grid[24][14], TREE)
```

然后跑 `python -m unittest discover -s tests -v`。

思考：`tests/test_map.py` 现在只检查"地图里至少有一棵树"，不检查具体位置。这种"宽松测试"的好处是改地图不容易误伤，坏处是挪错位置也不会报警。你应该把哪些位置写成硬断言？哪些留给人工/F3？

额外练习：如果挪的正好是 `(16, 17)` 这棵原型树，别忘了把 `STACKED_TREE_TILES` 和 `tests/test_sprite_stack.py` 里的坐标一起更新；否则厚度会留在旧坐标上。

---

## 9. 自测题

**Q1.** 为什么建筑不能直接画进 `ground_surface`？

<details>
<summary>答案</summary>

`ground_surface` 是静态背景，每帧整块 blit；如果建筑焊在里面，玩家永远画在建筑上面，走到树/建筑后面时不会被挡住。建筑必须在 `drawables` 里，和角色一起按 `base_y` 排序，才能实现"谁在下面谁在前"。

</details>

**Q2.** `base_y` 是什么？为什么排序是从小到大画？

<details>
<summary>答案</summary>

`base_y` 是物件底边/脚底的 y 坐标。从小到大画，后画的 `base_y` 更大、位置更靠下，会盖住先画的；这样站在下方的人会挡住上方物体的底部，符合俯视 2D 的遮挡直觉。

</details>

**Q3.** `tile_walkable()` 和 `rect_walkable()` 有什么区别？各自给谁用？

<details>
<summary>答案</summary>

`tile_walkable` 只看格子中心和地形字符，粗而快，给 BFS/测试用；`rect_walkable` 检查整个脚底矩形覆盖的格子和所有 `solid_rects`，细而准，给玩家移动用。两者精度不同，结论可能略有差异。

</details>

**Q4.** 为什么树的位置是手工列表，而不是 `random` 撒？

<details>
<summary>答案</summary>

`_is_free_for_decor()` 只保证不压路/建筑/NPC，不保证连通性；随机撒树很容易把 1 格宽的支路夹死。手工坐标 + `tests/test_map.py` 的 BFS 是双保险。

</details>

**Q5.** 加一栋新建筑，最少要改哪几处？漏掉 `_add_solid()` 会怎样？

<details>
<summary>答案</summary>

最少要在 `_build_buildings()` 的 `definitions` 里加一个 `Building`；循环会自动 `ensure_surface()`、登记 `buildings`、`_add_solid()`、加 `drawables`。如果漏掉 `_add_solid()`（比如你手写了 drawable 却没登记碰撞），玩家能穿墙，F3 也看不到红框。

</details>

---

## 10. 一页速查

```text
game/tilemap.py 的职责：地形 + 物件 + 碰撞 + 可达性

两层：
  grid[row][col]   字符：. , ~ # = T F
  drawables        建筑/船/树/栅栏/石头/画架，按 base_y 排序
  solid_rects      建筑/船/石头的碰撞矩形（树/栅栏靠 grid）

坐标：
  格子 (col,row) → 像素 (col*TILE, row*TILE)
  TILE=32，地图 44×38 = 1408×1216
  base_y = 底边/脚底；从小到大画，后画盖先画

地形（_build_terrain）：
  海 rows 31..37（留到 38 行给镜头/对话框让位）
  沙滩 rows 28..30
  河 cols 21..23, rows 0..30
  主路 rows 15..16；石桥 cols 21..23
  竖路 cols 18..19, rows 17..30；木栈桥 cols 18..20, rows 31..34
  四条支路 + 鱼摊/画室门前空地

建筑：
  海生船屋 (3,23) 5×3 house，stacked=True（原型）
  小满鱼摊 (13,18) 4×2 stall
  阿木修船棚 (5,7) 5×3 shed
  苏遥画室 (31,22) 5×3 studio
  新增：ensure_surface + buildings + _add_solid + drawables
  Stack：贴图各 +16×16，y 加 BUILDING_STACK_SHIFT=(0,-16)，base_y 仍 rect.bottom

自然：
  41 个树位 → 实际 40（(4,16) 在主路被跳过）
  STACKED_TREE_TILES={(16,17)}：该树 64×80→82×98，y 加 (0,-18)，base_y 不变
  12 个栅栏位 → 实际 10（(30,27),(31,27) 在画室门前路被跳过）
  8 块石头，碰撞 24×16 比图小
  _is_free_for_decor：边界 + GRASS/SAND + 不碰 solid + 离 NPC/出生点 3×3

预渲染：
  ground_surface 只画一次
  random.Random(col*92821 + row*68917) 固定图案
  TREE/FENCE 地面画草，真正的树/栅栏在 drawables
  水岸泡沫：水格四邻居非水时画 2px 浅色线

碰撞：
  tile_at 越界 → WATER
  tile_walkable：格子中心，BFS/测试
  rect_walkable：脚底矩形，玩家移动
  reachable_tiles：出生点四邻域 BFS
  npc_reachable：NPC 自己或上下左右一格
  _validate_geometry：出生点可走 + NPC 不压 solid_rects
  building_for：npc_id → Building | None

调试：
  F3 红=solid_rects 黄=NPC 脚 绿=玩家脚（树/栅栏没有红框）
  --screenshot map.png 看单帧
  改地图后跑：python -m unittest discover -s tests -v
```

上一篇：[`game/art.py`](07-game-art.md)——所有像素图是怎么画出来的。
下一篇：[`game/camera.py`](09-game-camera.md)——镜头怎么跟随、怎么不跑出地图。
