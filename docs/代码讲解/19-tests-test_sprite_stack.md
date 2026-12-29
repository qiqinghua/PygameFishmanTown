# `tests/test_sprite_stack.py`：给 Sprite Stack 原型装一根"几何保险丝"

> 文件位置：`tests/test_sprite_stack.py` · 254 行 · 难度：★★☆☆☆
>
> 前置阅读：[`18-sprite-stack.md`](18-sprite-stack.md)（几何公式与 API）、[`08-game-tilemap.md`](08-game-tilemap.md)（`TownMap`、`Drawable`、`Building`）、[`14-tests-test_map.md`](14-tests-test_map.md)（dummy 驱动与 `set_mode` 的套路）。
>
> 读完后你应该能回答：
> - 这个文件测了什么、**没**测什么？为什么不测"好不好看"？
> - 为什么纯几何测试不建地图，却也要 `pygame.display.set_mode((64, 64))`？
> - `assertIs` 在这里验证的是哪条性质，`assertEqual` 为什么不够？
> - 地图接入测试怎样证明"只换贴图、不改玩法"？

---

## 0. 一句话定位

**这 7 个测试分成两层：前 5 个直接用纯色/小画布测 `game/sprite_stack.py` 的几何与合成顺序，后 2 个通过 `game/art.py` 和 `game/tilemap.py` 验证"原型接入后尺寸、缓存、放置偏移、底边 `base_y` 和碰撞矩形都符合约定"。**

它不评判像素画好不好看，也不测试"这块剪影像不像木墙"——审美没有唯一答案，自动化测试只锁**可计算的契约**：

- 合成画布只向右、向上扩张；
- 第 0 层（原图）落在 `(0, (N-1)*rise)`；
- 放置偏移能把底边按回原位；
- 非法参数显式抛 `ValueError`；
- 地图里只有海生船屋和 `(16, 17)` 的树用了堆叠贴图；
- 变大的贴图没有改变碰撞矩形和 `base_y`。

删掉它会怎样？游戏照样跑，画面也照样有厚度。但下次有人改 `compose_stack()` 的偏移公式、忘了给 `TREE_STACK_SHIFT` 加负号，或者顺手用贴图尺寸改了碰撞矩形，可能要等到"走进海生船屋内部"或"树浮在半空"才被发现。

---

## 1. 它在整个游戏里的位置

```text
game/sprite_stack.py            game/art.py                 game/tilemap.py
  compose_stack()                 make_tree() / make_building()   TownMap()
  make_silhouette_layer()         make_tree_stack()                 ├─ _build_buildings()
  extrude_stack()                 make_building_stack()             │    └─ Building.ensure_surface()
  stack_growth()                  TREE_STACK_DEPTH/SHIFT            │         └─ Drawable(...)
  stack_placement_shift()         BUILDING_STACK_DEPTH/SHIFT        └─ _add_tree()
        │                                  │                                  │
        └──────────────────────────────────┴──────────────────────────────────┘
                                           ▼
                              tests/test_sprite_stack.py
        ┌──────────────────────────────────┴──────────────────────────────────┐
        ▼                                                                     ▼
SpriteStackGeometryTests（5 个）                              SpriteStackArtTests（2 个）
  67–86   compose_stack 锚点与绘制顺序                            177–199  缓存 + 尺寸 + shift
  88–110  placement_shift 保持底边                                 201–250  TownMap 接入后底边/碰撞不变
  112–138 extrude_stack 只向上/向右长
  140–152 剪影跟随 alpha 形状
  154–166 非法参数抛 ValueError
```

测试只通过公开接口使用源码：`compose_stack`、`extrude_stack`、`stack_growth` 等来自 `game.sprite_stack`；`make_tree`、`make_building`、`make_*_stack`、常量来自 `game.art`；`TownMap`、`TILE` 来自 `game.tilemap`。它不读私有状态，也不 mock 任何函数。

---

## 2. 读之前必须懂的 5 个概念

### 2.1 两类测试：几何 vs 接入

| 层 | 类 | 关注点 | 构造方式 |
| --- | --- | --- | --- |
| 纯几何 | `SpriteStackGeometryTests`（67–166 行） | 坐标、尺寸、颜色、绘制顺序、异常 | 用 `_solid_layer()` 做纯色小方块，不建 `TownMap` |
| 美术 + 地图接入 | `SpriteStackArtTests`（177–250 行） | 缓存、真实贴图尺寸、`TownMap` 中的偏移/底边/碰撞 | 调 `make_tree_stack()` / `make_building_stack()`，构造一次 `TownMap()` |

分开的好处：几何测试失败时，你立刻知道问题在 `sprite_stack.py` 的公式，而不是"地图里某棵树放歪了"；接入测试失败时，说明公式可能没错，是 `art.py` 或 `tilemap.py` 的接线出了问题。

### 2.2 dummy 驱动与 display surface

和 `tests/test_map.py` 完全一样的套路：

```python
import os
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import pygame

pygame.init()
pygame.display.set_mode((64, 64))
```

为什么几何测试也要 `set_mode`？两个类都在 `setUpClass` 里调用 `pygame.init()` 和 `pygame.display.set_mode((64, 64))`：
- `TownMap()` 预渲染地面时会调用 `Surface.convert()`，它要求存在 display surface，否则报 `No video mode has been set`；
- 几何测试本身只用 `SRCALPHA` 画布，不需要 `convert()`，但统一环境可以避免"这个类能跑、那个类不能跑"的差异；
- `set_mode((64, 64))` 的尺寸无关紧要：测试不显示、不截图，只需要显示模式存在。

`SDL_VIDEODRIVER` 必须在 `import pygame` 之前设置，因为 SDL 在初始化时读取它。测试不调用 `pygame.quit()`，原因和 `test_map.py` 一样：pygame 是进程级全局状态，提前退出会影响同进程里的其他测试模块。

### 2.3 `get_at()` 读像素与 `SRCALPHA`

`Surface.get_at((x, y))` 返回 `pygame.Color`，可以转成元组比较：

```python
self.assertEqual(tuple(stacked.get_at((1, 2))), (255, 0, 0, 255))
self.assertEqual(stacked.get_at((3, 3)).a, 0)
```

坐标原点是左上角，x 向右、y 向下。比较 RGBA 元组能同时验证"颜色"和"透明度"；只比 RGB 容易漏掉"本该透明却变成不透明黑"的问题。

`stacked.get_flags() & pygame.SRCALPHA` 用来确认合成图带有逐像素 alpha 标志；没有它，透明区域在 `blit` 时可能变成黑色。

### 2.4 `assertIs` vs `assertEqual`：如何证明缓存

- `assertEqual(a, b)`：比较值是否相等；两张各自新建、像素一样的 `Surface` 也能通过；
- `assertIs(a, b)`：比较**是不是同一个对象**。

`lru_cache` 的核心承诺就是"同参数第二次调用返回第一次的那个对象"，所以 `test_stacked_art_is_cached_and_larger` 里写的是：

```python
stacked_tree = make_tree_stack(0)
self.assertIs(stacked_tree, make_tree_stack(0))
```

如果误删了 `@lru_cache`，每次调用都会返回一张新 `Surface`：`assertEqual` 可能照样通过，但 `assertIs` 会失败。

### 2.5 为什么用纯色方块而不是真实贴图测几何

真实树图有高光、阴影、透明边缘和抗锯齿，像素颜色随美术调整而变；如果几何测试直接断言"树图的 `(10, 20)` 是某某绿色"，美术一改测试就红，但它想验证的其实只是"层怎么叠"。

所以几何测试全部用 `_solid_layer(size, color)` 造纯色块：

```python
def _solid_layer(size, color):
    layer = pygame.Surface(size, pygame.SRCALPHA)
    layer.fill(color)
    return layer
```

纯色层的每个像素都确定、不随美术变化；只有 `make_silhouette_layer` 那条测试故意用带透明区域的画布，验证"透明的地方剪影也透明"。

---

## 3. 代码地图

| 行号 | 内容 | 一句话 |
| --- | --- | --- |
| 1–17 | 模块 docstring | 两层测试、要锁的契约、为什么用 dummy + 64×64 |
| 19–27 | 环境变量 + `import pygame` | `SDL_VIDEODRIVER=dummy` 必须在 pygame 之前 |
| 29–47 | 从 `game.art` / `game.sprite_stack` / `game.tilemap` 导入 | 只依赖公开 API |
| 50–54 | `_solid_layer()` | 造纯色 `SRCALPHA` 测试图层 |
| 57–166 | `SpriteStackGeometryTests` | 5 个纯几何/边界测试 |
| 60–65 | `setUpClass` | `pygame.init()` + `set_mode((64, 64))` |
| 67–86 | `test_compose_stack_anchor_and_draw_order` | 锚点、绘制顺序、重叠、透明角 |
| 88–110 | `test_placement_shift_keeps_bottom_edge` | 偏移后底边与原图一致 |
| 112–138 | `test_extrude_stack_grows_up_and_right_only` | 尺寸、alpha、原色、最远层颜色、`depth=1` 副本 |
| 140–152 | `test_silhouette_follows_alpha_shape` | mask 只覆盖不透明区域并按 `shade` 调暗 |
| 154–166 | `test_invalid_stack_arguments_raise_value_error` | 5 种非法参数都抛 `ValueError` |
| 169–250 | `SpriteStackArtTests` | 2 个缓存与地图接入测试 |
| 172–175 | `setUpClass` | 同上，初始化 pygame 与 display |
| 177–199 | `test_stacked_art_is_cached_and_larger` | 树/房子的 `assertIs`、尺寸增长、shift 等于 `(0, -growth_y)` |
| 201–250 | `test_town_map_uses_stacked_prototype_without_changing_footprint` | 仅海生船屋 stacked；树 `(16, 17)` 堆叠；底边/碰撞不变 |
| 253–254 | `if __name__ == "__main__": unittest.main()` | 允许直接运行本文件 |

---

## 4. 逐段讲解

### 4.1 第 19–54 行：环境准备与导入

```python
import os
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame
```

`setdefault` 的意思是"用户/CI 已经设置过就尊重它，没设置才用 dummy"——如果某个开发环境想用真实驱动跑测试，也不会被强行覆盖。但**必须在 `import pygame` 之前**：一旦 pygame 初始化了显示子系统，再改这个变量就晚了。

导入列表直接暴露了被测对象：

```python
from game.art import (
    BUILDING_STACK_DEPTH, BUILDING_STACK_SHIFT,
    TREE_STACK_DEPTH, TREE_STACK_SHIFT,
    make_building, make_building_stack,
    make_tree, make_tree_stack,
)
from game.sprite_stack import (
    DEFAULT_STACK_STEP, compose_stack, extrude_stack,
    make_silhouette_layer, stack_growth, stack_placement_shift,
)
from game.tilemap import TILE, TownMap
```

注意导入的是 `TILE` 而不是写死 32：练习里如果改 `TILE`，测试会跟着变，不会产生"源码改成 24、测试还按 32 算"的假失败。

### 4.2 第 60–65 行与 172–175 行：两个 `setUpClass`

```python
@classmethod
def setUpClass(cls) -> None:
    pygame.init()
    pygame.display.set_mode((64, 64))
```

两个测试类各写了一遍。为什么不用模块级代码？因为 `setUpClass` 由 `unittest` 调度，只有真的跑到这个类时才会初始化；而且两个类都在 `test_sprite_stack.py` 里，重复写两遍的代价很小，换来每个类可以独立阅读。

两个类都没有 `setUp`：几何测试不需要共享的可变对象（每个测试自己用 `_solid_layer` 造图层），美术测试只在需要时调用工厂/构造 `TownMap`。这比 `test_map.py` 里"每个测试新建一张地图"更轻，因为这里只有最后一条测试需要地图。

### 4.3 第 67–86 行：锚点、绘制顺序与透明角

```python
red = _solid_layer((2, 2), (255, 0, 0, 255))
green = _solid_layer((2, 2), (0, 255, 0, 255))
blue = _solid_layer((2, 2), (0, 0, 255, 255))

stacked = compose_stack([red, green, blue], step=(1, 1))
```

三层 `2×2`、`step=(1,1)`、`N=3` → 画布 `4×4`。五个断言分别防不同的回归：

| 断言 | 像素坐标 | 期望 | 防的回归 |
| --- | --- | --- | --- |
| 尺寸 | — | `(4, 4)` | 画布增量算错（比如忘了 `+宽`） |
| 第 0 层锚点 | `(0, 2)` | 红 | 第 0 层没落在左下，或 y 公式写反 |
| 第 1 层 | `(1, 1)` | 绿 | 层偏移量/方向错 |
| 第 2 层（最远） | `(2, 0)` | 蓝 | 最远层没落在右上 |
| 重叠处 | `(1, 2)` | 红 | 绘制顺序反了（近层没盖住远层） |
| 未覆盖角 | `(3, 3)` alpha=0 | 透明 | 画布忘了 `SRCALPHA`，或多余填充 |

这里最值得学的是 `(1, 2)`：它同时被绿层（index 1，先画）和红层（index 0，后画）覆盖，断言为红才能证明"远先近后"。如果 `compose_stack` 的循环方向写反，这一条会立刻失败。

### 4.4 第 88–110 行：偏移保持底边

这个测试用一组非对称参数，避免"默认 `(2,2)` 碰巧也能过"：

```python
depth = 5
step = (2, 3)
layer = _solid_layer((4, 4), (10, 20, 30, 255))
stacked = compose_stack([layer] * depth, step=step)
```

- `stack_growth(5, (2, 3))` → `(5-1)*2, (5-1)*3 = (8, 12)`；
- `stack_placement_shift(5, (2, 3))` → `(0, -12)`；
- 合成图高度 = `4 + 12 = 16`。

然后模拟世界坐标：假设原图左上角在 `(100, 200)`，原图底边是 `204`：

```python
placed_y = original_top + shift_y      # 200 - 12 = 188
placed_y + stacked.get_height()        # 188 + 16 = 204 == original_bottom
placed_y + 12                          # 188 + 12 = 200 == original_top（第 0 层回到原位）
```

最后一条断言把"第 0 层在合成图里的 y 偏移 `(N-1)*rise`"和"放置偏移 `-(N-1)*rise`"互相抵消的关系钉死了。只测尺寸不测这个抵消，很容易写出"尺寸对了但贴图整体上移"的 bug。

### 4.5 第 112–138 行：`extrude_stack` 的尺寸、颜色与副本

```python
source = _solid_layer((8, 6), (10, 20, 30, 255))
stacked = extrude_stack(
    source, depth=4, step=(2, 1),
    base_color=(100, 100, 100), near_shade=0.8, far_shade=0.4,
)
```

逐项验证：

1. **尺寸**：`8 + 3*2 = 14`、`6 + 3*1 = 9` → `(14, 9)`；
2. **alpha 标志**：`stacked.get_flags() & pygame.SRCALPHA` 为真；
3. **第 0 层保留原色**：`(0, 3)` 和 `(7, 8)` 是 `(10, 20, 30, 255)`。这两个点分别对应原图的左上 `(0, 0 + 3)` 和右下 `(7, 5 + 3)`，避开与后层的重叠区；
4. **最远层颜色**：`index=3` 的左上角是 `(3*2, 0) = (6, 0)`，剪影色 `round(100 * 0.4) = 40` → `(40, 40, 40, 255)`；
5. **`depth=1` 是副本**：`single = extrude_stack(source, depth=1)`，`assertIsNot(single, source)` 且尺寸不变。若实现里直接 `return source`，调用方修改 `single` 就会污染 `source`（以及未来可能的缓存）。

### 4.6 第 140–152 行：剪影跟随 alpha 形状

```python
source = pygame.Surface((6, 6), pygame.SRCALPHA)
source.fill((0, 0, 0, 0))
pygame.draw.rect(source, (120, 60, 30, 255), (2, 2, 2, 2))

layer = make_silhouette_layer(source, (100, 50, 20), shade=0.5)
```

原图只有 `(2..3, 2..3)` 这四个像素不透明。`assert` 检查：

- 尺寸仍是 `6×6`；
- `(0, 0)` 和 `(4, 4)` 的 alpha 都是 0——剪影不会把透明区域涂上颜色；
- `(2, 2)` 是 `(50, 25, 10, 255)`——`round(100*0.5), round(50*0.5), round(20*0.5)`。

这条测试守的是 `extrude_stack` 依赖的关键性质：**剪影形状来自原图轮廓**。如果哪天有人把 `mask.from_surface` 换成 `surface.copy()` 或对背景做了填充，树周围会出现难看的纯色方框，这里会失败。

### 4.7 第 154–166 行：非法参数显式报错

```python
with self.assertRaises(ValueError):
    compose_stack([])
with self.assertRaises(ValueError):
    compose_stack([layer, _solid_layer((3, 2), (1, 2, 3, 255))])
with self.assertRaises(ValueError):
    extrude_stack(layer, depth=0)
with self.assertRaises(ValueError):
    stack_placement_shift(5, (0, 0))
with self.assertRaises(ValueError):
    stack_placement_shift(5, (-1, 2))
```

5 个用例对应 5 条校验：

| 用例 | 触发的校验 | 为什么必须报错 |
| --- | --- | --- |
| `compose_stack([])` | 空列表 | 没有第 0 层，无法取尺寸 |
| 尺寸不一致 `(2,2)` vs `(3,2)` | 同尺寸检查 | 层会错位，不能悄悄裁切 |
| `depth=0` | `_validate_depth` | 没意义，且会算出负的 growth |
| `step=(0, 0)` | `_validate_step` | 所有层重叠，堆了白堆 |
| `step=(-1, 2)` | `_validate_step` | 破坏"只向右上长"的底边约定 |

这里只测了 `stack_placement_shift` 的非法 step，没有单独测 `stack_growth`/`extrude_stack` 的每一种参数组合：它们共用 `_validate_depth` / `_validate_step`，逻辑已经被覆盖。如果以后有人复制粘贴校验逻辑而不是复用，可以考虑补上参数化/`subTest` 版本的测试。

### 4.8 第 177–199 行：缓存、尺寸、shift 常量

```python
plain_tree = make_tree(0)
stacked_tree = make_tree_stack(0)
tree_growth = stack_growth(TREE_STACK_DEPTH, DEFAULT_STACK_STEP)

self.assertIs(stacked_tree, make_tree_stack(0))
self.assertEqual(
    stacked_tree.get_size(),
    (plain_tree.get_width() + tree_growth[0], plain_tree.get_height() + tree_growth[1]),
)
self.assertEqual(TREE_STACK_SHIFT, (0, -tree_growth[1]))
```

房屋完全对称：

```python
plain_house = make_building("海生船屋", 160, 96, "house", (146, 80, 66))
stacked_house = make_building_stack("海生船屋", 160, 96, "house", (146, 80, 66))
```

值得注意的写法：

- **期望值不是写死的 82×98 / 176×112**，而是用 `plain_tree.get_size() + stack_growth(TREE_STACK_DEPTH, DEFAULT_STACK_STEP)` 推导。好处是改 `depth`（比如练习里的 6 层）时测试仍然按公式对齐；坏处是如果 `TREE_STACK_DEPTH` 被误改、`make_tree_stack` 又没跟着改，两条路径可能一起错——所以后面地图测试里还硬编码了一次树图尺寸 `(64 + growth[0], 80 + growth[1])` 的基准来源；
- **`assertIs` 验证缓存**，第二次调用必须返回同一个对象；
- **`TREE_STACK_SHIFT == (0, -growth_y)`** 和 **`BUILDING_STACK_SHIFT == (0, -growth_y)`** 把 `art.py` 的常量与 `sprite_stack.py` 的公式绑定：如果只改 `depth` 忘了重算 shift（而 shift 又是手写的），这里会立刻失败。当前 `art.py` 是用 `stack_placement_shift()` 现算的，所以不会出现这种不一致，但测试仍然把契约写了出来。

### 4.9 第 201–250 行：地图接入测试

这是全文件最长、也最像"验收测试"的一条：

```python
town = TownMap()

house = town.building_for("chen_haisheng")
assert house is not None
self.assertTrue(house.stacked)
stacked_ids = [npc_id for npc_id, building in town.buildings.items() if building.stacked]
self.assertEqual(stacked_ids, ["chen_haisheng"])
```

**建筑部分**验证五件事：

1. 海生船屋 `stacked=True`，且 `town.buildings` 里**只有**它开着 `stacked`（固定原型范围，防止误把其他三栋也改掉）；
2. 通过 `item.solid_rect == house.rect` 从 `drawables` 里找到对应条目——因为 `rect` 每次访问都会新建一个 `Rect`，`==` 比较的是坐标和尺寸（pygame `Rect` 的相等语义是值相等），不是对象身份；
3. 贴图尺寸 = `(rect.width + growth_x, rect.height + growth_y)`，即 `160+16=176`、`96+16=112`；
4. `base_y == house.rect.bottom`，且 `y == house.rect.y + BUILDING_STACK_SHIFT[1]`；
5. `y + surface.get_height() == house.rect.bottom`，并且 `house.rect.size == (5*TILE, 3*TILE)`。

第 5 条是核心：**贴图变高 16px，但放置 y 提前 16px，底边分毫不差；碰撞矩形仍是 5×3 格。**

**树的部分**同理：

```python
tree_rect = pygame.Rect(16 * TILE, 17 * TILE, TILE, TILE)
tree_drawable = next(item for item in town.drawables if item.solid_rect == tree_rect)
```

- 用 `solid_rect == tree_rect` 找到 `(16, 17)` 这棵树（注意树的 `solid_rect` 是整格 `_TILE_RECTS[row][col]`，虽然它不进 `solid_rects` 列表，但 `Drawable` 上仍存着这个格子矩形）；
- 贴图尺寸 = `64+18=82`、`80+18=98`；
- `base_y == 17*TILE + TILE`；
- `y == 17*TILE - 48 + TREE_STACK_SHIFT[1]`，即 `-48 - 18 = -66`；
- `y + surface.get_height() == 17*TILE + TILE`。

为什么这棵树用 `next(...)` 而不是按坐标硬查某个下标？因为 `drawables` 的顺序受 `_build_nature()` 的排列和随机跳过规则影响；用 `solid_rect` 匹配更稳，也不依赖"它是第几个 drawable"。

一点小瑕疵：`tree_drawable` 找到后并没有断言"**其他**树没有使用堆叠贴图"，建筑部分也只断言了 `stacked` 布尔值，没有检查其他建筑的贴图尺寸。当前原型范围靠 `STACKED_TREE_TILES` 和 `stacked_ids` 间接约束，练习 2 会让你补上更严格的检查。

---

## 5. 七个测试逐个拆

| # | 测试 | 防的回归 | 关键断言 | 局限 |
| --- | --- | --- | --- | --- |
| 1 | `test_compose_stack_anchor_and_draw_order` | 锚点/层序/透明角错 | 4×4 画布、红绿蓝位置、重叠处红、`(3,3)` alpha=0 | 只用一个 `3` 层、`(1,1)` 步长；没测非方形层 |
| 2 | `test_placement_shift_keeps_bottom_edge` | 底边锚定公式错 | growth `(8,12)`、shift `(0,-12)`、`placed_y + height == 204` | 纯数学验证，没验证 `x` 方向（`side` 不影响 shift） |
| 3 | `test_extrude_stack_grows_up_and_right_only` | 尺寸/alpha/原色/明暗方向/副本错 | 14×9、SRCALPHA、原色像素、最远层 `(40,40,40)`、`assertIsNot` | 只用纯色源；没测默认 `base_color` 的 average 路径 |
| 4 | `test_silhouette_follows_alpha_shape` | 剪影把背景涂实/颜色系数错 | 透明点 alpha=0、不透明点 `(50,25,10)` | 只测一个 shade 和一个 alpha 值；没测 alpha 阈值边界（如 127/128） |
| 5 | `test_invalid_stack_arguments_raise_value_error` | 非法参数静默生成错误图 | 5 个 `assertRaises(ValueError)` | 没逐个覆盖 `stack_growth`/`extrude_stack` 的每种参数组合 |
| 6 | `test_stacked_art_is_cached_and_larger` | 缓存被删/尺寸或 shift 脱节 | `assertIs`、尺寸 = 普通 + growth、`shift == (0,-growth_y)` | 期望值由同一套常量推导；没验真实像素差异 |
| 7 | `test_town_map_uses_stacked_prototype_without_changing_footprint` | 原型接入后底边错位/碰撞变大/开关范围变宽 | 仅海生船屋 stacked、贴图尺寸、`y+height == base_y`、`rect.size == 5TILE×3TILE`、树 `(16,17)` 尺寸/底边 | 未断言其他树/建筑的贴图尺寸；依赖当前建筑/树位置硬编码 |

---

## 6. 和其他文件的配合

| 方向 | 文件 | 约定 |
| --- | --- | --- |
| 被测 | `game/sprite_stack.py` | `compose_stack`、`extrude_stack`、`make_silhouette_layer`、`stack_growth`、`stack_placement_shift`、`DEFAULT_STACK_STEP` |
| 被测 | `game/art.py` | `make_tree` / `make_building`（普通版）、`make_*_stack`（堆叠版）、`*_STACK_DEPTH` / `*_STACK_SHIFT` |
| 被测 | `game/tilemap.py` | `TownMap()`、`TILE`、`town.buildings`、`town.drawables`、`town.building_for()`、`Building.stacked` |
| 依赖 | `settings.py` | 通过 `tilemap` 间接拿到 `TILE`（测试自己直接 `from game.tilemap import TILE`） |
| 不依赖 | `tests/test_map.py` | 两个文件各自初始化 pygame；全量运行时共享同一个进程的 pygame 状态，所以都不调用 `pygame.quit()` |
| 不依赖 | 网络 / `llm.py` / `dialogue_engine.py` / `data.py` | 纯渲染与地图测试，没有 API Key 也能跑 |

和 `test_map.py` 的分工：

- `test_map.py` 守"地图还能玩"：出生点、可达性、碰撞、地形；
- `test_sprite_stack.py` 守"换贴图不改玩法"：只有堆叠相关的尺寸/偏移/开关，不重复 BFS 和可达性测试。

一条隐含约定：**测试只读 `TownMap()` 的结果，不修改 `drawables`、不修改缓存的 `Surface`。** 如果某个测试要验证"给缓存图加高亮会怎样"，应该 `copy()` 后再画，否则后面的测试会看到被污染的图（而且同一个 `lru_cache` 跨测试类共享）。

---

## 7. 怎么调试 / 怎么验证

### 7.1 只跑这个文件

```powershell
cd C:\Users\qqh\PygameFishmanTown
.\.venv\Scripts\python -m unittest discover -s tests -p "test_sprite_stack.py" -v
```

当前预期：`Ran 7 tests in ...s`、`OK`。也可以：

```powershell
.\.venv\Scripts\python -m unittest tests.test_sprite_stack -v
```

（`tests/` 在当前 Python 3.12 下可作为命名空间包被 `-m unittest tests.test_sprite_stack` 找到；`discover -p` 的写法不依赖这一点，更稳。）

### 7.2 跑单个测试

```powershell
.\.venv\Scripts\python -m unittest tests.test_sprite_stack.SpriteStackGeometryTests.test_compose_stack_anchor_and_draw_order -v
```

### 7.3 跑全量并确认总数

```powershell
.\.venv\Scripts\python -m unittest discover -s tests -v
```

当前全量是 **36 个测试**（`test_sprite_stack.py` 7 个 + 原有 29 个）。如果只看到 29 个，检查是不是用了 `-p "test_map.py"` 之类的过滤，或者新文件没有被 `discover` 找到。

### 7.4 像素断言失败怎么排查

如果 `get_at()` 的断言失败，按顺序检查：

1. **坐标是不是左上角原点？** `(0, 3)` 是合成画布顶部往下 3 像素，不是左下角起点；
2. **层的输入顺序是不是"近 → 远"？** `compose_stack` 的 `layers[0]` 是正面，`layers[-1]` 是最远；
3. **期望颜色有没有算上 `round`？** `shade` 乘法后是 `round()`，不是截断；
4. **是否忘了 `SRCALPHA`？** 如果 `(3,3)` 的 alpha 不是 0，先看画布构造有没有传 `pygame.SRCALPHA`；
5. **`base_color` 是否走了默认的 average 路径？** 几何测试显式传 `base_color`，就是为了避免受真实树/房子平均色变化影响。

### 7.5 常见坑

1. **忘了在 `import pygame` 前设置 `SDL_VIDEODRIVER`。** CI/无显示器环境会直接初始化失败，或者在本地"能跑"、上 CI "挂掉"。
2. **只跑几何测试就说"接入没问题"。** 几何全绿只能说明 `sprite_stack.py` 的公式对；如果 `tilemap.py` 忘了加 `TREE_STACK_SHIFT`，第 7 条才会失败。
3. **把 `assertIs` 改成 `assertEqual` 来"修"缓存测试。** 这等于把测试要守的性质删了；应检查 `@lru_cache` 是否被删、参数是否可哈希、调用参数是否完全一致。
4. **测试里按写死的数字改期望值。** 比如把 `82×98` 写成常量而不通过 `stack_growth(TREE_STACK_DEPTH, DEFAULT_STACK_STEP)` 推导，改层数时很容易只改一处。
5. **修改了 `STACKED_TREE_TILES` 或 `stacked=True` 却只改文档。** 第 7 条测试只认 `(16, 17)` 和海生船屋；扩大原型范围时它失败是在提醒你同步测试与说明。

---

## 8. 动手改一改

### 练习 1（简单）：给 `depth=1` 补一条边界测试

在 `SpriteStackGeometryTests` 里加一个方法，验证：

```python
def test_single_layer_growth_and_shift_are_zero(self) -> None:
    self.assertEqual(stack_growth(1, (2, 2)), (0, 0))
    self.assertEqual(stack_placement_shift(1, (2, 2)), (0, 0))
    layer = _solid_layer((3, 3), (1, 2, 3, 255))
    self.assertEqual(compose_stack([layer], (2, 2)).get_size(), (3, 3))
```

再预测 `extrude_stack(layer, depth=1)` 的尺寸（`3×3`）和对象身份（副本，不是 `layer` 本身）。跑测试确认。思考：`compose_stack([layer], step=(0, 0))` 会怎样？（仍会抛 `ValueError`，因为 `step=(0,0)` 对任何层数都是非法参数；这合理吗？）

### 练习 2（中等）：补全"其他建筑/树仍是普通贴图"的断言

当前 `test_town_map_uses_stacked_prototype_without_changing_footprint` 只检查了海生船屋是 `stacked`，没有逐个检查其他三栋建筑的贴图尺寸。补上：

```python
for npc_id in ("lin_xiaoman", "amu", "su_yao"):
    building = town.building_for(npc_id)
    self.assertIsNotNone(building)
    self.assertFalse(building.stacked)
    drawable = next(d for d in town.drawables if d.solid_rect == building.rect)
    self.assertEqual(drawable.surface.get_size(), (building.rect.width, building.rect.height))
```

再找一棵**不在** `STACKED_TREE_TILES` 里的树，断言它的贴图尺寸是 `64×80`（提示：可以遍历 `town.drawables`，用 `item.solid_rect` 的尺寸是 `TILE×TILE` 且 `item.surface` 是树图来筛选；或者从 `_build_nature` 的手工列表里挑另一棵树的位置）。想想为什么加入这条断言能让"只给 `(16,17)` 开堆叠"从"文档约定"变成"测试契约"。

### 练习 3（进阶）：写一个不依赖硬编码坐标的不变量测试

当前第 7 条测试硬编码了 `(16, 17)` 和海生船屋。试着加一条更通用的不变量：

> 对 `town.drawables` 里每一个 `solid_rect` 恰好是 `TILE×TILE` 且 `base_y == solid_rect.bottom` 的物件（也就是树），如果它用的是堆叠贴图，那么 `y + surface.get_height() == base_y`。

先想清楚怎么从 `drawable` 区分树和其他 32×32 物件（提示：船和建筑不是 `TILE×TILE` 的 `solid_rect`；可以只看 `STACKED_TREE_TILES` 对应的那些格子），再决定是遍历 `STACKED_TREE_TILES` 还是遍历 `drawables`。讨论：为什么"遍历所有堆叠树并检查底边"比"只检查 `(16,17)`"更耐用，但它仍然需要知道 `STACKED_TREE_TILES` 里有哪些坐标？

---

## 9. 自测题

**Q1.** 这个文件一共有几个测试、几个测试类？为什么把几何和接入分成两个类？

<details>
<summary>答案</summary>

7 个测试，2 个类：`SpriteStackGeometryTests` 有 5 个（锚点/顺序、placement shift、extrude、剪影、非法参数），`SpriteStackArtTests` 有 2 个（缓存与尺寸、`TownMap` 接入）。分开是为了让失败定位更直接：几何类失败说明 `game/sprite_stack.py` 的公式或合成逻辑有问题；美术类失败说明 `art.py` 包装或 `tilemap.py` 接入有问题（比如忘了加 shift、开关范围变了、缓存被删）。两类都只需要 dummy 驱动，但职责和被测对象不同。

</details>

**Q2.** `assertIs(stacked_tree, make_tree_stack(0))` 和 `assertEqual(...)` 有什么区别？为什么缓存测试必须用前者？

<details>
<summary>答案</summary>

`assertEqual` 比较值（例如尺寸、像素内容），两次调用各自返回一张新建的 `Surface` 也可能通过；`assertIs` 比较身份，只有第二次调用真的返回第一次那个对象时才通过。`lru_cache` 的承诺正是"同参数返回同一对象"，用 `assertIs` 才能真正检测它有没有被删掉或失效。如果改用 `assertEqual` 比较两张 `Surface`，pygame 的 `Surface` 甚至不支持直接按像素值相等，测试会变得别扭或失去意义。

</details>

**Q3.** 几何测试不构造 `TownMap`，为什么 `setUpClass` 里仍然要 `pygame.display.set_mode((64, 64))`？

<details>
<summary>答案</summary>

严格说，纯几何测试用 `SRCALPHA` 画布和 `compose_stack`/`extrude_stack` 并不需要 display surface；但同一个文件里的 `SpriteStackArtTests` 会构造 `TownMap()`，它预渲染地面时调用 `Surface.convert()`，而 `convert()` 要求已有显示模式。两个类都调用 `set_mode` 是为了统一初始化环境（且还未初始化显示模式时，一些 pygame 绘制/字体/转换函数的行为可能不同）。`set_mode` 本身只需要 `pygame.init()`；`SDL_VIDEODRIVER=dummy` 让它在无显示器环境也能成功。

</details>

**Q4.** 如果 `compose_stack()` 的绘制循环从"远 → 近"改成"近 → 远"，哪些断言会失败？为什么？

<details>
<summary>答案</summary>

`test_compose_stack_anchor_and_draw_order` 里 `(1, 2)` 的断言会失败：这个像素同时被 index 1 的绿层和 index 0 的红层覆盖。正确顺序（蓝→绿→红）下红色最后画，像素是红；如果反过来（红→绿→蓝），绿色会盖住红色，随后蓝色也可能在别处盖住；`(1,2)` 会变成绿（或取决于循环实现的其他颜色），而不是红。锚点/尺寸断言可能仍然通过，这正说明需要专门的重叠像素断言来锁绘制顺序。

</details>

**Q5.** 地图接入测试里为什么要断言 `house.rect.size == (5 * TILE, 3 * TILE)` 和 `house_drawable.y + surface.get_height() == house.rect.bottom`？它们分别防什么？

<details>
<summary>答案</summary>

- `rect.size == 5*TILE × 3*TILE` 防"用变大的贴图尺寸去改碰撞矩形"：如果以后有人把 `tile_w/tile_h` 按贴图大小改掉，`solid_rect`、`_add_solid`、玩家碰撞、`Building` 尺寸都会跟着变大，玩家会被看不到的"厚度"卡住；
- `y + surface.get_height() == rect.bottom` 防"只换贴图忘了加 `BUILDING_STACK_SHIFT`"：堆叠图比 rect 高 16px，不加偏移时顶边虽然对齐 `rect.y`，但底边会停在 `rect.bottom - 16`，画面上的房子会浮起来，`base_y` 与视觉底边错位，排序也会显得不自然。

</details>

---

## 10. 一页速查

```text
tests/test_sprite_stack.py（254 行，7 个测试）：
  SpriteStackGeometryTests（5 个，纯几何/边界）
    1. compose_stack 锚点 + 绘制顺序（2×2 红绿蓝，step=(1,1)，画布 4×4）
       (0,2)=红 (1,1)=绿 (2,0)=蓝 (1,2)=红（重叠处） (3,3) alpha=0
    2. placement shift 保持底边（depth=5, step=(2,3), 4×4 层）
       growth=(8,12), shift=(0,-12), placed_y + 合成高 == 原底边
    3. extrude_stack 尺寸/alpha/原色/最远层颜色/depth=1 副本
       8×6, depth=4, step=(2,1) → 14×9；最远层 (6,0) = (40,40,40,255)
    4. 剪影只覆盖不透明像素（6×6 中 2×2 块，shade=0.5）
       (2,2) = (50,25,10,255)，(0,0)/(4,4) alpha=0
    5. 非法参数 ValueError：空列表、尺寸不一致、depth=0、
       step=(0,0)、step=(-1,2)

  SpriteStackArtTests（2 个，缓存 + 地图接入）
    6. make_tree_stack / make_building_stack：assertIs 缓存、
       尺寸 = 普通图 + stack_growth、*_STACK_SHIFT == (0, -growth_y)
    7. TownMap：只有 chen_haisheng 的 Building.stacked 为 True；
       海生船屋 176×112、y=rect.y-16、base_y=rect.bottom、rect 仍 5×3 格；
       (16,17) 树 82×98、y=17*TILE-48-18、base_y=17*TILE+TILE

环境：
  SDL_VIDEODRIVER=dummy 必须在 import pygame 前
  两个类都 setUpClass: pygame.init() + set_mode((64, 64))
  不调用 pygame.quit()（pygame 进程级状态）

跑：
  .\.venv\Scripts\python -m unittest discover -s tests -p "test_sprite_stack.py" -v
  .\.venv\Scripts\python -m unittest tests.test_sprite_stack -v
  .\.venv\Scripts\python -m unittest discover -s tests -v   # 全量 36 个

坑：
  - 几何测试用纯色块，不要依赖真实美术像素
  - assertIs 才能验证 lru_cache
  - 接入测试必须查 y+height == base_y 且 rect 不变
  - 不要改缓存的 Surface；不要只测几何就以为接入没问题
```

---

上一篇：[`18-sprite-stack.md`](18-sprite-stack.md) · 回到目录：[`README.md`](README.md)
