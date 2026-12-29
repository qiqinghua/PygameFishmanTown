# `tests/test_map.py`：给地图装一根保险丝

> 文件位置：`tests/test_map.py` · 73 行 · 难度：★★☆☆☆
>
> 前置阅读：[`08-game-tilemap.md`](08-game-tilemap.md)（`TownMap`、`grid`、`SOLID_TILES`、BFS 可达性）。没读第 8 篇也能跟，但至少要知道"格子坐标"和"像素坐标"的区别。
>
> 读完后你应该能回答：
> - 地图测试到底在防哪种"改坏"？为什么手工摆树也需要测试？
> - 为什么必须用 dummy 视频驱动，还要 `set_mode((64, 64))`？
> - `subTest` 和普通循环断言有什么区别？
> - 想加一条"所有道路连通"的测试，应该从哪里下手？

---

## 0. 一句话定位

**这 7 个测试把"地图还能玩"变成可自动检查的契约：出生点能走、四位 NPC 都走得到、每个 NPC 都有建筑、站位不压碰撞体、关键地形存在、水不能走、越界不能走。**

删掉它会怎样？游戏照样启动、照样画。但你下次改 `tilemap.py` 时，如果一棵树或一段栅栏把通往阿木的唯一小路堵死，你只能靠"走到那里"才发现——而阿木在地图左上角，走过去要一会儿。

---

## 1. 它在整个游戏里的位置

```
game/tilemap.py
  TownMap.__init__()
    ├─ grid[38][44]                 地形字符：. , ~ # = T F
    ├─ spawn_tile = (19, 18)        出生点
    ├─ npc_tiles = {4 位 NPC: 格子}  NPC 站位
    ├─ _build_terrain()             海、沙滩、河、路、桥
    ├─ _build_buildings()           建筑 → solid_rects
    ├─ _build_boats()               船   → solid_rects
    ├─ _build_nature()              树/栅栏写进 grid，石头写进 solid_rects
    ├─ _render_ground().convert()   ← 需要 display surface
    └─ _validate_geometry()         开发期自检，坏了直接抛异常

tests/test_map.py
  ├─ 模块导入前：SDL_VIDEODRIVER=dummy
  ├─ setUpClass()：pygame.init() + set_mode((64, 64))
  ├─ setUp()：每个测试新建一个 TownMap()
  └─ test_*：只读 grid / spawn_tile / npc_tiles / solid_rects
        ├─ tile_walkable()      格子能不能站
        ├─ npc_reachable()      BFS 从出生点能不能走到
        ├─ building_for()       NPC 有没有建筑
        └─ rect_walkable()      像素矩形能不能放
```

测试不启动游戏、不创建 `World`、不画角色。它只构造地图，然后问地图几个问题。

---

## 2. 读之前必须懂的 5 个概念

### 2.1 `unittest` 的三个生命周期钩子

| 钩子 | 什么时候跑 | 本文件用来做什么 |
| --- | --- | --- |
| `setUpClass` | 整个测试类只跑一次 | 初始化 pygame、创建 display surface |
| `setUp` | **每个** `test_*` 之前跑一次 | 新建一个干净的 `TownMap` |
| `tearDown` | 每个 `test_*` 之后跑一次 | 本文件没写；不需要清理文件或全局状态 |

为什么地图要在 `setUp` 里新建，而不是 `setUpClass` 里建一次？因为地图对象有可变状态（`grid`、`solid_rects`、`drawables`）。虽然当前测试只读，但以后你加一个"临时挪走一棵树"的测试，共享对象就会让测试互相污染。**每个测试一个全新对象，是最便宜的隔离。**

### 2.2 dummy 视频驱动

SDL 默认会尝试打开真实窗口。CI、远程服务器、没有显示器的环境会直接失败。

```python
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
```

`dummy` 驱动照常创建"显示 Surface"，所有绘制调用都成功，但不弹真实窗口。**必须在 `import pygame` 之前设置**，因为 SDL 在初始化时读取这个变量。

### 2.3 为什么 `set_mode((64, 64))` 是必要的

`TownMap.__init__` 最后会预渲染整张地面大图：

```python
surface = pygame.Surface(
    (self.width * TILE, self.height * TILE)
).convert()
```

`convert()` 的作用是"转换成当前显示格式，之后 blit 更快"。它需要一个已经存在的 display surface；没有就会报：

```text
pygame.error: No video mode has been set
```

所以测试必须 `pygame.display.set_mode(...)`。尺寸随便，`64×64` 只是"够用且最省"，和游戏真正的 `960×640` 无关。

### 2.4 格子坐标与像素坐标

地图有两套坐标：

```text
格子 (col, row)          像素 (x, y)
(8, 28)          →       (8*32, 28*32) = (256, 896)
```

- `grid[row][col]` 用地形字符；
- `solid_rects` 用像素矩形；
- `npc_tiles` 用格子坐标。

测试里经常要来回换算。比如 `test_npc_tiles_do_not_overlap...` 把 NPC 的格子转成 `pygame.Rect(col*32, row*32, 32, 32)`，才能和建筑/船的像素矩形做 `colliderect`。

### 2.5 BFS 可达性

`reachable_tiles()` 从出生点出发，每次向上下左右走一格，能走就加入队列，直到走不动为止。它返回一个"所有能到达的格子"集合。

`npc_reachable(npc_id)` 则判断：NPC 自己站的格子，**或者它上下左右任意一格**，在不在这个集合里。为什么允许邻居？因为 NPC 本身可能站在一个不可走的装饰格上，玩家只需要走到它旁边就能对话。

---

## 3. 代码地图

| 行号 | 内容 | 一句话 |
| --- | --- | --- |
| 1–5 | 模块 docstring | 说明这是"地图设计的保险丝" |
| 7–17 | 导入与环境变量 | 先设 dummy 驱动，再导入 pygame 和 `TownMap` |
| 20–25 | 类 + `setUpClass` | 初始化 pygame，创建 64×64 的假屏幕 |
| 27–28 | `setUp` | 每个测试新建一张地图 |
| 30–31 | `test_spawn_is_walkable` | 出生点必须能站人 |
| 33–37 | `test_every_npc_is_reachable` | 四位 NPC 都必须走得到 |
| 39–42 | `test_every_npc_has_building` | 每位 NPC 都要有对应建筑 |
| 44–49 | `test_npc_tiles_do_not_overlap_buildings_or_boats` | NPC 站位不能压建筑/船/石头 |
| 51–56 | `test_terrain_contains_expected_features` | 水、沙、草、树、栅栏都要真的出现 |
| 58–65 | `test_water_is_not_walkable` | 水格必须被碰撞函数拒绝 |
| 67–69 | `test_rect_walkable_rejects_out_of_bounds` | 负坐标矩形不能走 |
| 72–73 | `unittest.main()` | 允许直接 `python tests/test_map.py` |

---

## 4. 逐段讲解

### 4.1 第 1–5 行：把测试的"目的"写在最上面

```python
"""地图测试：确保路是通的、NPC 不会被建筑或树围死。

这些测试是地图设计的"保险丝"。你以后改 tilemap.py 时，
只要跑一遍测试，就能知道有没有把某条路堵上。
"""
```

"保险丝"这个比喻很准确：它不保证地图好看，只保证**电流还能通过**。测试不是"地图设计器"，它只在你改坏时熔断。

### 4.2 第 7–17 行：环境变量必须抢在 pygame 前面

```python
from __future__ import annotations

import os
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame

from game.tilemap import FENCE, GRASS, SAND, TREE, WATER, TownMap
```

顺序是刻意的：

1. 先 `import os`，设 `SDL_VIDEODRIVER=dummy`；
2. 再 `import pygame`；
3. 最后导入项目模块。

如果反过来，pygame 在导入/初始化时已经选了真实视频驱动，再设环境变量就晚了。**这是"import 顺序也是逻辑"的典型例子。**

用 `setdefault` 而不是 `=`：如果开发者自己在环境里指定了别的驱动（比如想在有显示器时用真窗口调试），就尊重环境，不强行覆盖。

### 4.3 第 20–25 行：`setUpClass` 只做"让 pygame 能画"

```python
class TownMapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        pygame.init()
        # 地图预渲染需要 convert()，convert 需要一个 display surface。
        pygame.display.set_mode((64, 64))
```

`setUpClass` 用 `@classmethod`，第一个参数是类而不是实例。它只跑一次，适合做"贵且无状态"的初始化。

`pygame.init()` 初始化显示、字体、事件等子系统；`set_mode((64, 64))` 创建一个最小的 display surface。**不需要 960×640，因为测试不截图、不显示，只需要 `convert()` 有目标格式。**

> 这里没有写 `tearDownClass` 去 `pygame.quit()`。pygame 的显示是进程级全局状态，同一进程里可能还有别的测试模块要用；提前 quit 会让测试顺序变得重要。进程结束时操作系统会回收，不写反而更安全。

### 4.4 第 27–28 行：每个测试一张新地图

```python
def setUp(self) -> None:
    self.town = TownMap()
```

`TownMap()` 会完整跑一遍：铺地形 → 放建筑 → 放船 → 种树/栅栏 → 预渲染地面 → 自检。大约几十毫秒，7 个测试重复 7 次，总耗时不到 1 秒，完全可以接受。

如果以后地图更大、构造更慢，可以改成 `setUpClass` 共享一张只读地图；但那时要非常小心，别让某个测试修改它。

### 4.5 第 30–31 行：出生点必须能走

```python
def test_spawn_is_walkable(self) -> None:
    self.assertTrue(self.town.tile_walkable(*self.town.spawn_tile))
```

`*self.town.spawn_tile` 把 `(19, 18)` 拆成两个参数，等价于 `tile_walkable(19, 18)`。

`tile_walkable` 做三件事：

1. 越界返回 `False`；
2. 地形是 `WATER / TREE / FENCE` 返回 `False`；
3. 格子中心落在任何 `solid_rect` 里返回 `False`。

如果出生点被挪进河里、树里、建筑里，这个测试失败。**但要注意：`TownMap.__init__` 里的 `_validate_geometry()` 已经会先抛异常。** 所以真把出生点改坏，你会看到 `setUp` 报错，而不是这个测试单独失败。这个测试是第二道防线：万一以后有人删掉构造期自检，它还在。

### 4.6 第 33–37 行：每位 NPC 都必须走得到

```python
def test_every_npc_is_reachable(self) -> None:
    for npc_id in self.town.npc_tiles:
        with self.subTest(npc=npc_id):
            self.assertTrue(self.town.npc_reachable(npc_id))
```

这是整篇最重要的测试。它防的回归是：**你新加了一棵树、一段栅栏、一艘船，恰好把通往某个 NPC 的唯一通道堵死。**

`npc_reachable` 每次调用都会重新跑一遍 BFS。4 位 NPC 就是 4 遍，地图才 1672 格，性能无所谓；如果你以后加到几十位 NPC，可以改成只算一次 `reachable_tiles()`，再逐个判断。

`subTest` 的作用见 4.3 之后的专门小节。

### 4.7 第 39–42 行：每位 NPC 都要有建筑

```python
def test_every_npc_has_building(self) -> None:
    for npc_id in self.town.npc_tiles:
        with self.subTest(npc=npc_id):
            self.assertIsNotNone(self.town.building_for(npc_id))
```

`building_for` 的实现只有一行：

```python
def building_for(self, npc_id: str) -> Building | None:
    return self.buildings.get(npc_id)
```

所以这个测试防的是：

- `npc_tiles` 里的 id 和 `_build_buildings()` 里的 `npc_id` 拼写不一致；
- 某个建筑被误删；
- 新增 NPC 时忘了加建筑。

它的局限：**只检查"存在"，不检查"离得近"或"门朝哪"**。建筑可以在地图另一头，测试仍然通过。想更严格，可以断言建筑矩形和 NPC 站位的距离在若干格以内。

### 4.8 第 44–49 行：NPC 站位不能压碰撞体

```python
def test_npc_tiles_do_not_overlap_buildings_or_boats(self) -> None:
    for npc_id, (col, row) in self.town.npc_tiles.items():
        rect = pygame.Rect(col * 32, row * 32, 32, 32)
        for solid in self.town.solid_rects:
            with self.subTest(npc=npc_id):
                self.assertFalse(rect.colliderect(solid))
```

它把 NPC 的格子转成 32×32 的像素矩形，然后和每个 `solid_rect` 做碰撞检测。`solid_rects` 里目前有建筑、船、石头的矩形；树和栅栏是靠 `grid` 里的字符挡人的，不在这个列表里。

两个值得注意的点：

1. **测试名只提了 buildings / boats，但 `solid_rects` 里其实还有石头。** 名字比实际范围窄一点，不影响正确性。
2. **它没有检查 NPC 是否站在水里或树里。** 当前四位 NPC 分别站在路（`#`）和沙（`,`）上，所以没问题；但如果你把某位 NPC 挪到水格，只要它旁边有一格可走，`test_every_npc_is_reachable` 仍可能通过，这个测试也查不出来。这是一个真实的覆盖缺口，后面的练习会补。

和出生点一样，`_validate_geometry()` 也检查了 NPC 与 `solid_rects` 的重叠，所以这里同样是"第二道防线"。

### 4.9 第 51–56 行：关键地形必须真的存在

```python
codes = {code for row in self.town.grid for code in row}
for code in (WATER, SAND, GRASS, TREE, FENCE):
    with self.subTest(code=code):
        self.assertIn(code, codes)
```

集合推导把二维 `grid` 压成一个字符集合，然后逐个检查。它防的是：**你重构地形生成逻辑，结果海没了、沙滩没了、树全被删了。**

注意注释和实际断言有一点偏差：

```python
# 海、河、沙滩、路、桥、树、栅栏都应该真的出现在地图里。
```

注释提到了"路、桥"，但元组里只有 `WATER, SAND, GRASS, TREE, FENCE`，没有 `ROAD` 和 `BRIDGE`。这不是 bug，只是测试比注释窄：路和桥的存在由其他测试间接保证（NPC 站在路上、BFS 要过桥）。如果你想严格对齐注释，把 `ROAD, BRIDGE` 加进元组即可。

### 4.10 第 58–65 行：水不能走

```python
for row_index, row in enumerate(self.town.grid):
    for col_index, code in enumerate(row):
        if code == WATER:
            self.assertFalse(self.town.tile_walkable(col_index, row_index))
            return
self.fail("地图里没有水")
```

它按行优先找到**第一格水**，断言 `tile_walkable` 返回 `False`，然后立刻 `return`。

为什么要有 `self.fail("地图里没有水")`？因为如果地图生成逻辑坏了、水全没了，循环一次都不执行，测试会"什么都没断言"地通过。**没有断言也算通过，是测试里最隐蔽的假阳性。** 显式 `fail` 把"没有水"也变成失败。

局限：只测第一格水。如果某次改动让大部分水可走、但第一格仍然是不可走，这个测试抓不到。更严格的做法是遍历所有水格。

### 4.11 第 67–69 行：越界矩形不能走

```python
def test_rect_walkable_rejects_out_of_bounds(self) -> None:
    rect = pygame.Rect(-10, -10, 20, 12)
    self.assertFalse(self.town.rect_walkable(rect))
```

这个矩形左上角在 `(-10, -10)`，右下角在 `(10, 2)`，有一部分在地图外。

`rect_walkable` 开头有显式边界检查：

```python
if (
    rect.left < 0
    or rect.top < 0
    or rect.right > self.width * TILE
    or rect.bottom > self.height * TILE
):
    return False
```

如果删掉这段，Python 的负数整除会让 `-10 // 32 == -1`，然后 `self.grid[-1]` 取到最后一行——**越界坐标被"绕回"地图另一头**，碰撞检测可能错误地返回 `True`，玩家就能走出地图。这个测试守的就是这段边界检查。

它只测了左上越界，没有测右下越界。可以再补一个 `Rect(width*TILE - 10, height*TILE - 10, 40, 40)`。

### 4.12 第 72–73 行：允许直接运行

```python
if __name__ == "__main__":
    unittest.main()
```

这样 `python tests/test_map.py` 也能跑。不过更推荐从仓库根目录用 `-m unittest`，因为导入路径更稳定。

### 4.13 三个常见坑

**坑 1：把 `SDL_VIDEODRIVER` 设在 `import pygame` 之后。**

CI 上没有显示器，SDL 会尝试打开真实窗口并失败，报错信息通常和地图逻辑毫无关系，很容易误判。环境变量必须在导入前设。

**坑 2：删掉 `set_mode((64, 64))`，觉得"测试又不画图"。**

`TownMap()` 里的 `convert()` 需要 display surface，删掉就会在 `setUp` 阶段报 `No video mode has been set`，7 个测试全部 error。测试不显示，不代表不需要显示表面。

**坑 3：硬编码 `32`，而不是用 `settings.TILE`。**

`test_npc_tiles_do_not_overlap...` 里写的是：

```python
rect = pygame.Rect(col * 32, row * 32, 32, 32)
```

如果哪天你把 `TILE` 从 32 改成 24，地图、碰撞、绘制都会跟着变，但这个测试仍然按 32 算，可能产生**假失败或假通过**。正确写法是 `from settings import TILE`，然后用 `TILE`。这是本文件里最值得顺手修的一处。

---

## 5. 七个测试逐个拆：各自在防什么

### 5.1 `test_spawn_is_walkable`

| 项目 | 内容 |
| --- | --- |
| 防的回归 | 出生点被挪到水里、树里、建筑里，玩家一开局就卡住 |
| 怎么构造 | 读 `spawn_tile`，调 `tile_walkable` |
| 失败说明 | `spawn_tile` 或地形/碰撞体改了 |
| 局限 | 构造期 `_validate_geometry` 已经先检查，通常是 `setUp` 先报错 |

### 5.2 `test_every_npc_is_reachable`

| 项目 | 内容 |
| --- | --- |
| 防的回归 | 新增树/栅栏/船/建筑，把通往某位 NPC 的唯一路径堵死 |
| 怎么构造 | 对每个 `npc_id` 调 `npc_reachable`，内部从出生点 BFS |
| 失败说明 | 某位 NPC 被围死；错误信息会带 `npc=...` |
| 局限 | 只认上下左右四邻接；贴着墙的对角线窄缝不算通；只检查"能到旁边"，不检查路好不好走 |

### 5.3 `test_every_npc_has_building`

| 项目 | 内容 |
| --- | --- |
| 防的回归 | NPC 的 id 和建筑定义对不上；建筑被误删 |
| 怎么构造 | `building_for(npc_id)` 不为 `None` |
| 失败说明 | `buildings` 字典里没有这个 key |
| 局限 | 不检查建筑位置、朝向、距离 |

### 5.4 `test_npc_tiles_do_not_overlap_buildings_or_boats`

| 项目 | 内容 |
| --- | --- |
| 防的回归 | NPC 站在建筑/船/石头的碰撞矩形里，玩家走不到它旁边，或者人物和建筑穿模 |
| 怎么构造 | 格子转 32×32 矩形，和每个 `solid_rect` 做 `colliderect` |
| 失败说明 | NPC 站位与某个 solid 重叠 |
| 局限 | 不检查水/树/栅栏地形；硬编码 32；失败信息只带 npc，不带具体 solid |

### 5.5 `test_terrain_contains_expected_features`

| 项目 | 内容 |
| --- | --- |
| 防的回归 | 重构地形生成后，海、沙滩、草、树、栅栏某一种消失 |
| 怎么构造 | 把 `grid` 压成字符集合，逐个 `assertIn` |
| 失败说明 | 某种地形代码不再出现 |
| 局限 | 只检查"存在"，不检查数量、位置、比例；没检查 `ROAD` / `BRIDGE` |

### 5.6 `test_water_is_not_walkable`

| 项目 | 内容 |
| --- | --- |
| 防的回归 | `SOLID_TILES` 漏掉 `WATER`，玩家能走进海里 |
| 怎么构造 | 找第一格水，断言 `tile_walkable` 为 `False` |
| 失败说明 | 水格变成可走，或地图里没有水 |
| 局限 | 只测第一格水；没有遍历全部水格 |

### 5.7 `test_rect_walkable_rejects_out_of_bounds`

| 项目 | 内容 |
| --- | --- |
| 防的回归 | 删掉 `rect_walkable` 的边界检查，负数坐标被 Python 负索引"绕回"地图 |
| 怎么构造 | `Rect(-10, -10, 20, 12)`，断言不可走 |
| 失败说明 | 越界矩形被判定为可走 |
| 局限 | 只测左上越界，没测右下越界 |

### 5.8 `subTest` 到底解决了什么

没有 `subTest` 时：

```python
for npc_id in self.town.npc_tiles:
    self.assertTrue(self.town.npc_reachable(npc_id))
```

第一个 NPC 失败，循环立刻中断，你只知道"有一个 NPC 不可达"，不知道另外三个怎么样，也不知道是哪一个。错误信息里只有 `assertTrue(False)`。

有 `subTest` 时：

```python
for npc_id in self.town.npc_tiles:
    with self.subTest(npc=npc_id):
        self.assertTrue(self.town.npc_reachable(npc_id))
```

每个 NPC 是一个子测试。失败不会中断循环，报告会写成：

```text
FAIL: test_every_npc_is_reachable (tests.test_map.TownMapTests.test_every_npc_is_reachable) (npc='amu')
```

**一次跑完，一次看全，还告诉你具体是哪个。** 数据驱动的循环断言都应该这样写。

---

## 6. 和其他文件的配合

| 方向 | 文件 | 约定 |
| --- | --- | --- |
| 我依赖 | `game/tilemap.py` | `TownMap`、`spawn_tile`、`npc_tiles`、`grid`、`solid_rects`、`tile_walkable`、`rect_walkable`、`npc_reachable`、`building_for`、`buildings` |
| 我依赖 | `settings.py` | 间接依赖 `TILE=32`、`MAP_COLS=44`、`MAP_ROWS=38` |
| 我依赖 | pygame | 只用于 `Rect` 和 display surface，不画游戏画面 |
| 我协同 | `tests/test_sprite_stack.py` | 新文件，守 Sprite Stack 接入后底边/碰撞不变；不重复可达性测试（见 19 篇） |
| 我被谁跑 | 开发者 / CI | `python -m unittest discover -s tests` |
| 我不碰 | `game/world.py` | 测试不创建 `World`，不需要角色、对话、UI |

测试和 `tilemap.py` 里的 `_validate_geometry()` 是"双保险"：

- `_validate_geometry` 在**每次构造地图时**运行，坏了立刻抛异常，开发期反馈最快；
- `tests/test_map.py` 在**跑测试时**运行，覆盖更宽的契约（可达性、地形种类、越界矩形）。

两者有重叠，但目的不同：一个保运行，一个保回归。

---

## 7. 怎么跑

在仓库根目录：

```powershell
cd C:\Users\qqh\PygameFishmanTown

# 跑全部测试
.\.venv\Scripts\python -m unittest discover -s tests -v

# 只跑地图测试
.\.venv\Scripts\python -m unittest tests.test_map -v

# 只跑某一个用例
.\.venv\Scripts\python -m unittest tests.test_map.TownMapTests.test_every_npc_is_reachable -v
```

输出里每个点代表一个通过的测试；`-v` 会打印完整名字。当前全量 36 个测试全部通过不到 1 秒（`test_sprite_stack.py` 贡献了新增的 7 个），其中本文件的地图测试 7 个约 0.65 秒；具体耗时视机器而定。只跑 Sprite Stack 的测试可用 `tests.test_sprite_stack`（见 19 篇）。

如果想看"测试失败长什么样"，可以临时把某位 NPC 的站位改到河里：

```python
"amu": (9, 13),   # 改成 (0, 37) 之类的水格
```

然后跑测试，观察：

- 是构造期 `_validate_geometry` 先抛，还是测试先失败？
- 失败信息有没有指出是 `amu`？
- 改回去后是否恢复绿色？

**故意改坏再修好，是理解测试边界最快的方式。**

---

## 8. 动手改一改

### 练习 1（简单）：把"船不能压住 NPC"写成独立测试

当前 `test_npc_tiles_do_not_overlap_buildings_or_boats` 已经通过 `solid_rects` 间接覆盖了船，但测试名和失败信息不够直白。写一个意图明确的版本：

```python
def test_boats_do_not_cover_npc_tiles(self) -> None:
    for boat in self.town.boats:
        for npc_id, (col, row) in self.town.npc_tiles.items():
            with self.subTest(npc=npc_id, boat=boat.name):
                self.assertFalse(
                    boat.rect.colliderect(pygame.Rect(col * 32, row * 32, 32, 32))
                )
```

跑一遍，应该通过。然后故意把 `_build_boats()` 里某艘船的 `tile_y` 改到 NPC 站位上，确认失败信息里能同时看到 `npc=` 和 `boat=`。

顺手把两处硬编码的 `32` 换成 `settings.TILE`。

### 练习 2（中等）：加一条"所有道路连通"的测试

思路：BFS 已经能算出从出生点可达的格子；把所有 `ROAD` 格子收集起来，断言它们都在可达集合里。

```python
from game.tilemap import ROAD

def test_all_roads_are_connected(self) -> None:
    reachable = self.town.reachable_tiles()
    roads = {
        (col, row)
        for row, line in enumerate(self.town.grid)
        for col, code in enumerate(line)
        if code == ROAD
    }
    missing = roads - reachable
    self.assertFalse(missing, f"这些道路格走不到：{sorted(missing)[:10]}")
```

跑之前先预测：地图里有没有"装饰性的、故意不连通的断路"？如果有，这个测试会失败。那时你要做决定：删掉孤立的路，还是把断言改成"主路连通"。

这个练习的真正价值不是写代码，而是**让你意识到"测试会强迫你把地图意图说清楚"**。

### 练习 3（进阶）：新增建筑后仍有可达性

分两步：

1. **先制造一次失败。** 在 `_build_buildings()` 里临时加一栋横跨道路的建筑，例如放在阿木棚屋南边的必经小路上。跑 `test_every_npc_is_reachable`，确认它失败并指出 `amu`。
2. **再正式加一栋不堵路的建筑。** 把它挪到路边，跑全部测试，确认仍然通过。

做完后回答两个问题：

- 如果新建筑只是"贴着路"，但没压到任何可走格，BFS 会把它算作障碍吗？（不会，BFS 只看 `grid` 和 `solid_rects` 的格子中心。）
- 如果建筑压住了路格，但玩家可以从旁边草地绕过去，测试会失败吗？（不会，BFS 只关心"能不能到"，不关心"是不是走大路"。）

### 改完之后：一个重构方向

现在测试必须初始化 pygame、创建 display surface，只因为 `TownMap.__init__` 会预渲染地面。可以把"地图几何"和"地图渲染"拆开：

```python
class TownMap:
    def __init__(self, *, render: bool = True) -> None:
        ...
        if render:
            self.ground_surface = self._render_ground()
```

测试里用 `TownMap(render=False)`，就只需要 `pygame.Rect`，不再需要 `set_mode`。更进一步，可以把 `grid / spawn_tile / npc_tiles / solid_rects` 抽成一个纯数据的 `TownLayout`，`TownMap` 只负责画它。这样：

- 地图测试跑得更快，也不依赖 SDL；
- 未来做地图编辑器时，可以直接复用 `TownLayout`；
- 渲染层的 bug 和几何层的 bug 更容易分开定位。

代价是多一层抽象，代码量增加。对现在这个规模，是否值得取决于你接下来要改地图的频率。

---

## 9. 自测题

**Q1.** 为什么 `SDL_VIDEODRIVER=dummy` 必须写在 `import pygame` 之前？

<details>
<summary>答案</summary>

SDL 在初始化时读取这个环境变量来决定用哪个视频驱动。如果 pygame 已经导入并初始化，驱动已经选定，再改环境变量就不生效了。CI 上没有真实显示器，选错驱动会直接失败。

</details>

**Q2.** 测试根本不画游戏画面，为什么还要 `pygame.display.set_mode((64, 64))`？

<details>
<summary>答案</summary>

因为 `TownMap.__init__` 会预渲染地面大图，其中调用了 `Surface.convert()`。`convert()` 需要当前 display surface 来确定像素格式，没有就会报 `No video mode has been set`。尺寸不重要，存在即可。

</details>

**Q3.** `subTest` 和普通 `for + assert` 的区别是什么？

<details>
<summary>答案</summary>

普通循环里第一个断言失败就抛异常，循环中断，后面的数据不再检查。`subTest` 把每次迭代登记成子测试，失败后继续跑，最后统一报告，并带上你给的标签（如 `npc='amu'`）。适合"同一规则套在多组数据上"的场景。

</details>

**Q4.** 这个文件里哪些测试其实和 `TownMap._validate_geometry()` 重复？为什么还保留？

<details>
<summary>答案</summary>

`test_spawn_is_walkable` 和 `test_npc_tiles_do_not_overlap_buildings_or_boats` 与构造期自检重复。保留的原因：构造期自检可能被删掉或绕过；测试是独立的安全网，而且测试还能覆盖自检没检查的东西（虽然目前这两项还没覆盖地形）。另外测试失败比构造异常更容易定位到具体契约。

</details>

**Q5.** 如果地图里某位 NPC 站在水格上，但旁边一格是路，现有测试能发现吗？

<details>
<summary>答案</summary>

大概率不能。`test_every_npc_is_reachable` 允许 NPC 自己或上下左右任意一格可达，旁边是路就通过；`test_npc_tiles_do_not_overlap...` 只检查 `solid_rects`，水不在其中；`_validate_geometry` 也只检查 `solid_rects`。要发现它，需要新增 `assertNotIn(self.town.tile_at(*tile), SOLID_TILES)` 或直接 `assertTrue(tile_walkable(*tile))`。

</details>

---

## 10. 一页速查

```text
tests/test_map.py 的职责：
  用 7 个测试保证"地图还能玩"，不测试画面好不好看

初始化顺序：
  SDL_VIDEODRIVER=dummy → import pygame → pygame.init()
  → set_mode(64,64)（只为 convert）
  → 每个测试 TownMap()

七个契约：
  spawn 可走
  每个 NPC 可达（BFS，subTest 标 npc）
  每个 NPC 有建筑
  NPC 站位不压 solid_rects
  地形含水/沙/草/树/栅栏
  水不可走
  越界矩形不可走

关键 API：
  tile_walkable(col,row)    格子
  rect_walkable(rect)       像素
  reachable_tiles()         BFS 集合
  npc_reachable(id)         自己或四邻接可达
  building_for(id)          建筑或 None

跑：
  .\.venv\Scripts\python -m unittest discover -s tests -v
  .\.venv\Scripts\python -m unittest tests.test_map -v
  .\.venv\Scripts\python -m unittest tests.test_sprite_stack -v

坑：
  - 环境变量晚于 import pygame
  - 忘了 set_mode，convert 报错
  - 硬编码 32 而不是 TILE
  - 只测第一格水 / 只测左上越界，覆盖不全
```

---

上一篇：[`13-game-platform_input.md`](13-game-platform_input.md) · 下一篇：[`15-tests-test_dialogue.md`](15-tests-test_dialogue.md)——怎么证明对话没有乱花钱。
