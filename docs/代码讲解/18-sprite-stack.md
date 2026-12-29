# `game/sprite_stack.py`：Sprite Stack（精灵堆叠）小原型

> 文件位置：`game/sprite_stack.py` · 254 行 · 难度：★★★☆☆
>
> 前置阅读：[`07-game-art.md`](07-game-art.md)（`Surface`、`SRCALPHA`、`lru_cache`）、[`08-game-tilemap.md`](08-game-tilemap.md)（`Drawable`、`base_y`）、[`12-game-world.md`](12-game-world.md)（按 `base_y` 排序绘制）。
>
> 读完后你应该能回答：
> - 没有 3D 的情况下，一张 2D 贴图怎么"长出厚度"？
> - 为什么合成画布只向右、向上长？放置时为什么要把 y 提前？
> - 为什么堆叠要在启动时做一次，而不是每帧重做？
> - 剪影版 Sprite Stack 的边界在哪里，它做不到什么？

---

## 0. 一句话定位

**`game/sprite_stack.py` 是一个纯几何 + 图像合成的小工具库：它把若干张同尺寸图层（或者一张现成的 2D 图自动生成的剪影层）按固定步长错开、用画家算法压成一张更大的 `SRCALPHA` `Surface`，并给出"合成后大了多少、放置时该偏移多少"的公式。**

它不画树、不画房子，也不知道地图格子、角色或 `base_y`：
- `game/art.py` 负责把树/房子的 2D 原图交给它（`make_tree_stack()` / `make_building_stack()`）；
- `game/tilemap.py` 负责把返回的"一张更大的图"放进 `Drawable`，并加上对应的放置偏移；
- `game/world.py` 仍然按 `base_y` 排序、每个物件仍然只 `blit` 一次。

删掉它会怎样？`game/art.py` 的 import 会直接失败，游戏启动不了。退一步说，即使只删掉两个堆叠包装函数并让地图改回普通贴图，小镇仍然能跑——只是海生船屋和 `(16, 17)` 那棵树会失去厚度，回到纯平面 2D。**它是原型的"可选视觉层"，不是玩法依赖。**

---

## 1. 它在整个游戏里的位置

```text
game/art.py
  ├─ make_tree(variant) ─────── 64×80 普通树
  ├─ make_building(...) ─────── width×height 普通建筑
  │
  ├─ make_tree_stack(variant) ────────┐
  └─ make_building_stack(...) ───────┤
                                     ▼
                        game/sprite_stack.py  ← 本篇
                          ├─ stack_growth(depth, step)          → 画布增大 (dx, dy)
                          ├─ stack_placement_shift(depth, step) → 放置偏移 (0, -dy)
                          ├─ compose_stack([近, ..., 远], step) → 一张合成 Surface
                          ├─ make_silhouette_layer(src, color, shade)
                          └─ extrude_stack(src, depth, step, ...)
                                     │
                                     ▼ 返回一张更大的 SRCALPHA Surface
game/tilemap.py
  ├─ Building.stacked=True（仅海生船屋）
  │    └─ _build_buildings(): y += BUILDING_STACK_SHIFT[1]
  └─ STACKED_TREE_TILES = {(16, 17)}
       └─ _add_tree():       y += TREE_STACK_SHIFT[1]
                  │
                  ▼
game/world.py
  └─ drawables 按 base_y 排序，每个 Drawable 只做一次 target.blit()
```

测试从两个方向使用它：

```text
tests/test_sprite_stack.py
  ├─ SpriteStackGeometryTests：直接测 compose_stack / stack_growth /
  │                            stack_placement_shift / extrude_stack /
  │                            make_silhouette_layer
  └─ SpriteStackArtTests：通过 art.py + tilemap.py 检查接入后的尺寸、
                           缓存、放置偏移、base_y 与碰撞矩形
```

最关键的边界：**`sprite_stack.py` 只依赖 `pygame`，不 import `settings`、`art`、`tilemap`、`world`，也不碰 `characters` / `dialogue_engine`。** 任何拿到 `Surface` 的模块都可以复用它；反过来，它不知道 `TILE` 是 32，也不知道树和房子长什么样。

---

## 2. 读之前必须懂的 6 个概念

### 2.1 画家算法：远的先画，近的后画

一张 `Surface` 没有 z 轴，后 `blit` 的像素会盖住先 `blit` 的像素。想让"正面"盖住"背面"，就必须：

1. 先画最远的一层（`index = N-1`）；
2. 再画次远层；
3. 最后画第 0 层（完整原图）。

这就是 `compose_stack()` 里唯一的循环方向。反过来的话，最远的剪影会压在正面细节上，门窗、招牌、树冠高光都会被糊掉。

### 2.2 alpha 轮廓与 `pygame.mask`

本原型的"厚度"不是重新画侧面，而是用原图的透明度轮廓生成剪影：

```text
原图（SRCALPHA）                     剪影层（同尺寸，SRCALPHA）
  . . . . . .                         . . . . . .
  . . ██ . .                          . . ██ . .      不透明的像素保留成纯色
  . ████ . .        ──────►           . ████ . .      透明的地方仍是透明
  . . ██ . .                          . . ██ . .
```

做法只有三步：
1. `pygame.mask.from_surface(source)` 按 alpha 阈值提取"有像素"的区域；
2. `mask.to_surface(setcolor=(r,g,b,255), unsetcolor=(0,0,0,0))` 把有像素的地方涂成纯色、其余涂成透明；
3. 传入不同的 `shade` 明暗系数，越靠后的层越暗。

### 2.3 几何约定：只向右上长

设层数 `N = depth`，每层偏移 `step = (side, rise)`，原图尺寸 `w × h`：

```text
合成画布宽 = w + (N - 1) * side
合成画布高 = h + (N - 1) * rise

第 index 层在合成画布上的左上角：
    x = index * side
    y = (N - 1 - index) * rise

index = 0      原图，落在 (0,          (N-1)*rise)   ← 左下
index = N-1    最远层，落在 ((N-1)*side, 0)          ← 右上
```

```text
y=0  ┌────────────────┐  ← 第 N-1 层（最远、最暗）
     │    后层剪影    │
     │   ┌──────────┐ │  ← 第 1 层（较近）
     │   │  原图    │ │  ← 第 0 层（最近、完整细节）
     └───┴──────────┴─┘  ← 画布底边 == 原图底边
     ↑                ↑
     原图左缘         向右挤出的厚度
```

画布**左缘和底边**与第 0 层贴合，只向右、向上扩张。因此：
- 放置时不需要改 `x`；
- 只要把 `y` 提前 `(N-1)*rise`，合成图里的第 0 层就回到原来的位置，底边（也就是 `base_y`）完全不变。

这个提前量就是 `stack_placement_shift()` 的返回值：`(0, -(N-1)*rise)`。

### 2.4 像素风的"厚度"：`depth` 和 `step`

`DEFAULT_STACK_STEP = (2, 2)`：每远离正面一层，向右 2 像素、向上 2 像素。

| 参数 | 变大时 | 代价 |
| --- | --- | --- |
| `depth`（层数） | 侧面更厚、剪影层次更多 | 启动时多几次 `blit` 与 mask 生成；画布更高更宽 |
| `step` 的 `side` / `rise` | 每层的错位更明显，厚度更夸张 | 画布按 `(N-1)*step` 增长，可能撑出格子、遮住邻居 |

原型选的值都很克制：
- 树：`depth=10`、`step=(2,2)` → 只多出 `18×18` 像素；
- 房屋：`depth=9`、`step=(2,2)` → 只多出 `16×16` 像素。

两者都只占一个小角落的额外像素，不会把物件变成庞然大物，但已经能看出右上方有一块更暗的"侧面"。

### 2.5 预渲染 + `lru_cache`：启动成本 vs 每帧成本

合成一张图要 `blit` N 次。如果在主循环里每帧对每个物件现场合成：

- 100 个物件 × 10 层 × 60 FPS = 每秒 6 万次 `blit`，还没算每帧新建 `Surface` 和生成 mask 的开销；
- 而运行时其实只需要**一次** `blit`。

所以这里坚持：**启动时合成一次，运行时一张图。** `art.py` 的 `make_tree_stack()` / `make_building_stack()` 用 `lru_cache` 缓存结果；`Drawable` 拿到的永远只是普通 `Surface`。堆叠发生在"造贴图"阶段。

### 2.6 剪影版的边界：它只是"看起来厚一点"

先说清楚它**不是**什么：

- **不是真正的 3D 横截面。** 屋顶和侧墙共用同一种剪影色，木纹、瓦片、窗框不会真的延伸到侧面；
- **不能旋转。** 换视角就得为每个朝向预渲染一张新图，而不是运行时逐层 `rotate()`；
- **没有透视缩放、没有光照模型。** 它只是把同一轮廓按固定方向错开并调暗。

如果想更真实，升级路线是：为每一层手绘不同纹理，或从体素数据逐层切片——那是"手绘/体素 Sprite Stack"，不是这个 254 行原型要解决的事。

---

## 3. 代码地图

| 行号 | 内容 | 一句话 |
| --- | --- | --- |
| 1–48 | 模块 docstring | 三步思路、几何约定、为什么不每帧堆、原型边界 |
| 50–57 | imports + `DEFAULT_STACK_STEP` | 只 import `pygame`；默认步长 `(2, 2)` |
| 60–63 | `_validate_depth()` | 层数必须 ≥ 1 |
| 66–78 | `_validate_step()` | 偏移允许 0 但不允许负数，也不允许 `(0, 0)` |
| 81–89 | `stack_growth()` | 合成画布相对原图增加的 `(宽, 高)` |
| 92–106 | `stack_placement_shift()` | 放置时加到原 `(x, y)` 上的偏移 |
| 109–161 | `compose_stack()` | 核心合成算法：同尺寸多层 → 一张大图 |
| 164–186 | `make_silhouette_layer()` | 按 alpha 轮廓生成纯色剪影 |
| 189–244 | `extrude_stack()` | 用一张原图自动挤出 `depth` 层并合成 |
| 247–254 | `__all__` | 公开导出：5 个函数 + 默认步长常量 |

对照：`game/art.py` 的包装在 51–65 行（常量）、370–390 行（`make_tree_stack`）、593–623 行（`make_building_stack`）；`game/tilemap.py` 的接入在 79–86 行（`STACKED_TREE_TILES`）、117–119 行（`Building.stacked`）、135–147 行（`ensure_surface`）、316–334 行（建筑放置）、429–446 行（树放置）。

---

## 4. 逐段讲解

### 4.1 第 1–48 行：docstring 里的四个约定

模块 docstring 不只是介绍，它把整套契约写在了最前面：

| docstring 段落 | 对应实现 |
| --- | --- |
| 三步思路 | `extrude_stack` / `make_silhouette_layer` / `compose_stack` |
| 几何约定 | `stack_growth` / `stack_placement_shift` |
| 为什么不在主循环里每帧堆 | `art.py` 的 `lru_cache` + `Drawable.draw()` 单次 `blit` |
| 原型边界 | `extrude_stack` 只做剪影，不做旋转/透视/纹理 |

读这个文件时，如果只记一段，就记"几何约定"：**原图第 0 层在合成画布的 `(0, (N-1)*rise)`；画布只向右上扩张；所以放置时 y 提前 `(N-1)*rise`，底边不动。**

### 4.2 第 54–78 行：默认步长与参数校验

```python
DEFAULT_STACK_STEP: tuple[int, int] = (2, 2)

def _validate_depth(depth: int) -> None:
    if depth < 1:
        raise ValueError("Sprite Stack 至少需要 1 层")

def _validate_step(step: tuple[int, int]) -> tuple[int, int]:
    side, rise = step
    if side < 0 or rise < 0:
        raise ValueError("step 的横向/纵向偏移不能为负数")
    if side == 0 and rise == 0:
        raise ValueError("step 不能是 (0, 0)，否则各层完全重叠")
    return side, rise
```

为什么规则是这样？

- **`depth < 1` 报错**：0 层什么都不画，负数更没有意义，早点抛 `ValueError` 比返回一张 0 尺寸的图更容易定位；
- **允许 `side == 0` 或 `rise == 0`**：只向上堆（`(0, 2)`）或只向右错切（`(2, 0)`）都是合法的风格选择；
- **不允许负数**：负的 `side/rise` 会让画布向左/向下扩张，直接破坏"左缘和底边不动"的约定，放置公式也要跟着变复杂；
- **不允许 `(0, 0)`**：所有层完全重合，堆了等于没堆，却还要生成 `depth-1` 张没用的剪影——这是明显的调用错误，应该报错而不是静默接受。

注意 `_validate_step` 返回规范化后的 `(side, rise)`，调用方可以直接解包使用。

### 4.3 第 81–106 行：两个几何函数

```python
def stack_growth(depth, step=DEFAULT_STACK_STEP):
    _validate_depth(depth)
    side, rise = _validate_step(step)
    return (depth - 1) * side, (depth - 1) * rise

def stack_placement_shift(depth, step=DEFAULT_STACK_STEP):
    _validate_depth(depth)
    _, rise = _validate_step(step)
    return 0, -(depth - 1) * rise
```

把原型的数字代进去：

| 物件 | 原尺寸 | `depth` | `growth` | 合成尺寸 | `shift` |
| --- | --- | ---: | --- | --- | --- |
| 树 | 64×80 | 10 | `(18, 18)` | 82×98 | `(0, -18)` |
| 海生船屋 | 160×96 | 9 | `(16, 16)` | 176×112 | `(0, -16)` |

验算树：`depth=10` 表示 1 层原图 + 9 层剪影，所以增长是 `(10-1)*2 = 18`。原图高 80，合成图高 98；放置时 `y` 从原来的位置减去 18，于是 `y + 98` 仍等于原来的 `y + 80`，也就是原来的底边。

**为什么 `shift` 的 x 是 0？** 因为合成画布向右扩张时，第 0 层的左缘仍然贴着画布左缘（`x=0`）。只有 y 方向需要补偿：画布向上扩张了，第 0 层被放到了画布内部的下方。

一个常见误解："贴图变高了，所以 `base_y` 也要跟着加 18。" 错。`base_y` 是逻辑上的底边位置，不是贴图高度；`tilemap.py` 仍然写 `base_y=row*TILE + TILE`，变的只是贴图左上角的 `y`。

### 4.4 第 109–161 行：`compose_stack()` 核心算法

```python
def compose_stack(layers, step=DEFAULT_STACK_STEP):
    layers = list(layers)
    if not layers:
        raise ValueError("compose_stack 至少需要一层")
    side, rise = _validate_step(step)
    growth_x, growth_y = stack_growth(len(layers), step)

    width, height = layers[0].get_size()
    for index, layer in enumerate(layers):
        if layer.get_size() != (width, height):
            raise ValueError(...)

    canvas = pygame.Surface(
        (width + growth_x, height + growth_y),
        pygame.SRCALPHA,
    )

    count = len(layers)
    for index in range(count - 1, -1, -1):
        canvas.blit(layers[index], (index * side, (count - 1 - index) * rise))
    return canvas
```

逐句看：

1. **`layers = list(layers)`**：允许调用方传元组、生成器，同时避免后面多次遍历时把一次性迭代器耗尽；
2. **空列表报错**：没有第 0 层就没有 `layers[0].get_size()`，必须在取尺寸前拦住；
3. **取出 `side, rise` 并校验 `step`**：这两个值后面算每层位置时直接要用；`stack_growth` 内部也会再校验一次 `depth`/`step`，重复但无害；
4. **所有层必须同尺寸**：如果不同尺寸，偏移后像素对不齐，剪影会错位；显式报出"第几层和谁不一致"比让 `blit` 悄悄裁切好；
5. **画布必须 `SRCALPHA`**：否则透明区域会变成不透明黑色，贴到地图上就是一个大黑框；
6. **输入顺序是"近 → 远"**：`layers[0]` 是正面原图，`layers[-1]` 是最远层；
7. **绘制顺序是"远 → 近"**：`range(count - 1, -1, -1)`；
8. **位置公式**：第 `index` 层放在 `(index * side, (count - 1 - index) * rise)`。

拿 `test_compose_stack_anchor_and_draw_order` 的三层纯色块手算一遍：三层都是 `2×2`，`step=(1,1)`，`N=3` → 画布 `(2+2) × (2+2) = 4×4`：

| 层 | 颜色 | 在画布上的左上角 | 覆盖区域（左上角起 2×2） |
| --- | --- | --- | --- |
| 0（红，最近） | `(255,0,0,255)` | `(0, 2)` | `(0..1, 2..3)` |
| 1（绿） | `(0,255,0,255)` | `(1, 1)` | `(1..2, 1..2)` |
| 2（蓝，最远） | `(0,0,255,255)` | `(2, 0)` | `(2..3, 0..1)` |

绘制顺序是蓝 → 绿 → 红。于是：
- `(0, 2)` 只有红 → 红；
- `(1, 1)` 只有绿 → 绿；
- `(2, 0)` 只有蓝 → 蓝；
- `(1, 2)` 同时被绿（先画）和红（后画）覆盖 → **红**，证明近层盖住远层；
- `(3, 3)` 没有任何层覆盖 → alpha 为 0，保持透明。

### 4.5 第 164–186 行：`make_silhouette_layer()`

```python
def make_silhouette_layer(source, color, shade=1.0):
    red = max(0, min(255, round(color[0] * shade)))
    green = max(0, min(255, round(color[1] * shade)))
    blue = max(0, min(255, round(color[2] * shade)))
    mask = pygame.mask.from_surface(source)
    return mask.to_surface(
        setcolor=(red, green, blue, 255),
        unsetcolor=(0, 0, 0, 0),
    )
```

要点：

- **`shade` 是乘法明暗**：`shade=0.5` 时 `(100, 50, 20)` 变成 `(50, 25, 10)`；`round` 后还做了 `[0, 255]` 钳制，防止 `shade > 1` 或浮点误差溢出；
- **`mask.from_surface(source)` 默认阈值是 127**：alpha 大于 127 的像素算"有像素"，否则算透明。`test_silhouette_follows_alpha_shape` 用一个 `6×6` 画布、只在 `(2,2)` 起画 `2×2` 不透明块来验证：结果只有那 4 个像素有颜色，`(0,0)` 和 `(4,4)` 的 alpha 是 0；
- **`to_surface` 不传 `surface` 参数**时会新建一张画布；`setcolor` 和 `unsetcolor` 都带 alpha（`(r,g,b,255)` 与 `(0,0,0,0)`），所以结果天然是 `SRCALPHA`，尺寸和 `source` 相同；
- **如果 `source` 没有 alpha 通道**，整张图都会被当成不透明，剪影就是一个实心矩形。这也是为什么 `art.py` 里所有会被堆叠的图都用 `SRCALPHA`。

### 4.6 第 189–244 行：`extrude_stack()` 把一张图自动挤出多层

```python
def extrude_stack(source, depth=9, step=DEFAULT_STACK_STEP, *,
                  base_color=None, near_shade=0.80, far_shade=0.46):
    _validate_depth(depth)
    _validate_step(step)

    if depth == 1:
        return source.copy()

    if base_color is None:
        base_color = pygame.transform.average_color(source, consider_alpha=True)[:3]

    layers = [source]
    for index in range(1, depth):
        t = index / (depth - 1)
        shade = near_shade + (far_shade - near_shade) * t
        layers.append(make_silhouette_layer(source, base_color, shade))

    return compose_stack(layers, step)
```

流程：

1. **`depth == 1` 直接返回副本**：没有后层，不需要合成；用 `copy()` 是为了不让调用方拿到原对象后误改共享缓存；
2. **`base_color` 缺省时取平均色**：`pygame.transform.average_color(source, consider_alpha=True)` 会忽略透明像素（按 alpha 加权），返回 RGBA，取 `[:3]` 就是 RGB。树是绿色为主、房子是墙和屋顶的混合色，于是剪影自然带着各自的主色调；
3. **第 0 层是原图引用**：不复制、不改色，完整保留门窗、招牌、树冠高光；
4. **第 `1..depth-1` 层是剪影**：`t` 从 `(1/(depth-1))` 线性增到 `1`；`shade` 从 `near_shade` 线性过渡到 `far_shade`，所以紧挨正面的剪影较亮、最远的较暗；
5. **最后 `compose_stack(layers, step)`**：`layers[0]` 是正面，`layers[-1]` 是最远层，和 `compose_stack` 的输入约定一致。

拿一组接近房屋的参数算一下：`depth=9`、`base_color=(100,100,100)`、`near_shade=0.80`、`far_shade=0.46` 时，最远层 `shade=0.46`，通道值 `round(100*0.46)=46`；如果像测试那样用 `depth=4`、`base_color=(100,100,100)`、`near=0.8`、`far=0.4`，最远层就是 `(40, 40, 40, 255)`。

`art.py` 里的两组参数：

| 包装函数 | `depth` | `near_shade` → `far_shade` | 原尺寸 → 合成尺寸 | `shift` |
| --- | ---: | --- | --- | --- |
| `make_tree_stack` | 10 | 0.82 → 0.46 | 64×80 → 82×98 | `(0, -18)` |
| `make_building_stack` | 9 | 0.80 → 0.46 | 160×96 → 176×112 | `(0, -16)` |

树的 `near_shade` 稍亮（0.82），因为它想保留一点叶片层次感；房子的最靠近侧墙稍暗（0.80），更接近"背光墙面"的观感。这些都是美术口味，不是物理公式。

### 4.7 为什么运行时没有堆叠开销

回看数据流：

```text
启动/TownMap() 构造时：
  make_tree_stack(variant)      → extrude_stack() → 10 次 blit → 缓存 1 张 82×98 Surface
  make_building_stack(...)      → extrude_stack() → 9 次 blit  → 缓存 1 张 176×112 Surface
  _add_tree()/_build_buildings() → 把这张 Surface 放进 Drawable，记录 base_y

每一帧 world.draw()：
  for item in drawables:
      item.draw(screen, camera)  → 一次 target.blit(surface, (x - camera.ix, y - camera.iy))
```

所以：
- **合成成本**只在第一次调用某个 `(variant)` / `(name,width,height,kind,roof_color)` 时发生；
- 相同参数再次调用直接命中 `lru_cache`，返回**同一个** `Surface` 对象（测试里用 `assertIs` 验这一点）；
- 主循环不知道、也不关心这张图是普通 2D 还是堆叠合成的；
- 也正因为返回的是共享缓存对象，**调用方绝不能在它上面继续画**（例如加高亮、画名字）——要改就用 `copy()`。

为什么不在 `Drawable.draw()` 里做？因为 `draw()` 每帧对每个物件调用一次；把 N 次 `blit` 放进这里是性能灾难。为什么不做运行时旋转？同理，而且旋转还会破坏像素对齐。

### 4.8 一个可选的升级方向：从"剪影"到"真分层"

当前 `extrude_stack()` 只接受一张 `source`，自动生成纯色剪影。如果以后想做"侧面有纹理"的版本，可以从 `compose_stack()` 这个更底层的 API 入手：

```python
layers = [front_surface] + [hand_drawn_side_layer_i for i in ...]  # 近 → 远
stacked = compose_stack(layers, step=(2, 2))
```

`compose_stack()` 完全不关心层是怎么来的：纯色剪影、手绘图层、体素切片都可以。需要补的只是：
- 每层手绘素材从哪来（美术/生成工具）；
- 缓存键要包含"朝向/动作/帧"；
- 如果要按视角旋转，得为每个朝向各预渲染一张。

代价是内存与启动时间成倍增长。对教学原型来说，当前剪影版已经足够展示"叠层 + 预渲染 + 底边锚定"的完整管线；**先把管线跑通，再决定要不要为美术细节加成本**。

---

## 5. 关键函数逐个拆

| 函数 | 签名 | 返回 | 边界 / 失败 | 谁在用 |
| --- | --- | --- | --- | --- |
| `_validate_depth` | `(depth: int) -> None` | 无 | `depth < 1` → `ValueError` | `stack_growth` / `stack_placement_shift` / `extrude_stack`（`compose_stack` 经 `stack_growth` 间接调用） |
| `_validate_step` | `(step: tuple[int,int]) -> tuple[int,int]` | `(side, rise)` | 负数或 `(0,0)` → `ValueError`；长度不对时解包自身报 `ValueError` | 内部所有几何/合成函数 |
| `stack_growth` | `(depth, step=DEFAULT_STACK_STEP) -> tuple[int,int]` | 画布增量 `(dx, dy)` | 同 `_validate_depth/_validate_step` | `compose_stack()`、`tests/test_sprite_stack.py` |
| `stack_placement_shift` | `(depth, step=DEFAULT_STACK_STEP) -> tuple[int,int]` | `(0, -dy)` | 同上 | `art.py` 计算 `TREE_STACK_SHIFT` / `BUILDING_STACK_SHIFT` |
| `compose_stack` | `(layers: list[Surface], step=DEFAULT_STACK_STEP) -> Surface` | 新的 `SRCALPHA` 合成图 | 空列表、尺寸不一致、非法 `step` → `ValueError` | `extrude_stack`；测试直接调用；自定义分层 |
| `make_silhouette_layer` | `(source, color, shade=1.0) -> Surface` | 同尺寸 `SRCALPHA` 纯色剪影 | 通道值会被钳制到 `[0,255]`；无 alpha 的源会整张不透明 | `extrude_stack` |
| `extrude_stack` | `(source, depth=9, step=DEFAULT_STACK_STEP, *, base_color=None, near_shade=0.80, far_shade=0.46) -> Surface` | 预渲染合成图；`depth=1` 时返回副本 | 非法 `depth`/`step` → `ValueError` | `art.make_tree_stack` / `art.make_building_stack` |

几个容易忽略的点：

- **`compose_stack` 不验证每层是否有 alpha**：它只检查尺寸。传普通不透明 `Surface` 也能合成，但透明区域就没了；这是调用方的责任。
- **`extrude_stack` 的 `base_color` 必须是可哈希的三元组**（如果以后直接把它塞进缓存键）；当前 `art.py` 的包装不暴露这个参数，所以缓存键里没有它。
- **`extrude_stack` 的 `near_shade` / `far_shade` 可以是任意浮点**：大于 1 会被 `make_silhouette_layer` 的钳制截到 255，负值会被截到 0；不会抛错，但结果可能不是想要的明暗。
- **`depth=1` 返回 `source.copy()`**：测试里用 `assertIsNot(single, source)` 防止"直接返回原对象"的回归；如果直接返回原对象，调用方修改结果就会污染 `source`。

---

## 6. 和其他文件的配合

| 方向 | 文件 | 约定 |
| --- | --- | --- |
| 我依赖 | `pygame` | `Surface`、`SRCALPHA`、`mask`、`blit`、`transform.average_color` |
| 我被调用 | `game/art.py` | `extrude_stack()` 生成合成图；`stack_placement_shift()` 在模块导入时算出 `TREE_STACK_SHIFT` / `BUILDING_STACK_SHIFT` |
| 我间接被调用 | `game/tilemap.py` | `Building.ensure_surface()` 在 `stacked=True` 时选 `make_building_stack`；`_add_tree()` 对 `STACKED_TREE_TILES` 选 `make_tree_stack`，并加 `*_STACK_SHIFT` |
| 我间接被调用 | `game/world.py` | 按 `base_y` 排序，调用 `Drawable.draw()` 单次 `blit`；不知道也不关心是否堆叠 |
| 我被测试 | `tests/test_sprite_stack.py` | 几何、边界、缓存、接入后的底边/碰撞不变 |
| 我不依赖 | `settings` / `data` / `characters` / `dialogue_engine` | 保持纯 pygame 工具库，不 import pygame 之外的业务模块 |

三条必须同时满足的契约：

1. **几何一致**：`depth`、`step` 与 `stack_growth()` / `stack_placement_shift()` 用同一组公式；调用 `compose_stack()` 时传入 `step` 后，放置偏移必须用同样的 `step` 计算。
2. **底边锚定**：堆叠版贴图的放置 y 要加 `shift_y`，而 `base_y` 保持原值；**碰撞矩形绝不能用变大的贴图尺寸去改**。
3. **共享缓存只读**：`lru_cache` 返回同一张 `Surface`；不要在 `make_tree_stack()` / `make_building_stack()` 的结果上继续画。

一个完整调用链：

```text
TownMap._build_buildings()
  └─ Building(海生船屋, ..., stacked=True).ensure_surface()
       └─ make_building_stack("海生船屋", 160, 96, "house", (146, 80, 66))
            ├─ make_building(...)                → 160×96 SRCALPHA
            └─ extrude_stack(src, depth=9, ...)  → 176×112 SRCALPHA
                 ├─ average_color(src, consider_alpha=True)[:3]
                 ├─ make_silhouette_layer(...) × 8
                 └─ compose_stack([原图, 剪影×8], (2, 2))
  └─ _add_solid(building.rect)                   → 仍登记 160×96 的碰撞矩形
  └─ Drawable(surface=合成图, x=rect.x, y=rect.y-16,
              base_y=rect.bottom, solid_rect=rect)

TownMap._add_tree(16, 17, variant)
  ├─ stacked = (16, 17) in STACKED_TREE_TILES  → True
  ├─ make_tree_stack(variant)                  → 82×98 SRCALPHA
  ├─ Drawable(surface=合成树, x=col*TILE-16, y=row*TILE-48-18,
  │            base_y=row*TILE+TILE, solid_rect=_TILE_RECTS[row][col])
  └─ grid[row][col] = TREE                       → 碰撞仍是一个 32×32 格子
```

---

## 7. 怎么调试 / 怎么验证

### 7.1 先跑针对性的测试

```powershell
cd C:\Users\qqh\PygameFishmanTown
.\.venv\Scripts\python -m unittest discover -s tests -p "test_sprite_stack.py" -v
```

应该看到 `Ran 7 tests ... OK`。再跑全量：

```powershell
.\.venv\Scripts\python -m unittest discover -s tests -v
```

当前全量是 36 个测试；新增的 7 个不碰网络、不依赖显示器。

### 7.2 在 Python 里直接看尺寸和偏移

```python
import os
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import pygame

pygame.init()
from game.art import (
    TREE_STACK_DEPTH, TREE_STACK_SHIFT,
    BUILDING_STACK_DEPTH, BUILDING_STACK_SHIFT,
    make_tree, make_tree_stack,
)
from game.sprite_stack import DEFAULT_STACK_STEP, stack_growth, stack_placement_shift

src = make_tree(0)
out = make_tree_stack(0)
print("普通树:", src.get_size(), "堆叠树:", out.get_size())
print("growth:", stack_growth(TREE_STACK_DEPTH, DEFAULT_STACK_STEP))
print("shift:", TREE_STACK_SHIFT, stack_placement_shift(TREE_STACK_DEPTH, DEFAULT_STACK_STEP))
print("building growth/shift:", stack_growth(BUILDING_STACK_DEPTH), BUILDING_STACK_SHIFT)
print("has SRCALPHA:", bool(out.get_flags() & pygame.SRCALPHA))
```

预期输出：普通树 `(64, 80)`、堆叠树 `(82, 98)`、growth `(18, 18)`、shift `(0, -18)`、建筑的 growth/shift 为 `(16, 16)` / `(0, -16)`、`has SRCALPHA` 为 `True`。

### 7.3 在游戏里看效果

```powershell
.\.venv\Scripts\python main.py
```

- 出生点附近 `(16, 17)` 的树就是堆叠树，紧挨着它的普通树可以作对比：堆叠树的右上方会多出一圈更暗的轮廓；
- 往左下走到海生船屋，房屋顶部和右侧会看到暗色"厚度"；
- 按 `F3`：海生船屋的红色碰撞框仍是原来的 5×3 格，树的碰撞仍是原来的 32×32 格，没有因为贴图变大而变大；
- 也可以截图对比：

```powershell
.\.venv\Scripts\python main.py --screenshot screenshots\world.png
```

### 7.4 常见坑

1. **只换工厂、忘了加 `*_STACK_SHIFT`。** 堆叠树会看起来向上浮了 18 像素，`base_y` 与画面底边错位；建筑同理浮 16 像素。排查：打印 `drawable.y + drawable.surface.get_height()` 与 `drawable.base_y`，两者必须相等。
2. **拿贴图尺寸去改碰撞。** 堆叠只是视觉厚度；海生船屋的 `solid_rect` 仍是 `5*TILE × 3*TILE`，树的碰撞仍是一个格子。改了碰撞，玩家会被"空气"卡住。
3. **在缓存的 `Surface` 上继续画。** `make_tree_stack()` / `make_building_stack()` 共享返回对象；要画名字、描边、高亮，先 `.copy()`，否则所有引用同一对象的物件都会一起变。
4. **传了没有 alpha 的图给 `extrude_stack`。** 剪影层会变成整张不透明的矩形；检查源图是否用了 `pygame.SRCALPHA`，`out.get_flags() & pygame.SRCALPHA` 应为真。
5. **改了 `depth` / `step` 却只改了一半。** `art.py` 的 `*_STACK_SHIFT` 是由 `depth` 和 `DEFAULT_STACK_STEP` 算出来的；如果自定义 `step` 只传给 `extrude_stack()`，没同步算 shift，底边就会对不上。测试会通过"尺寸 + 偏移 + 底边"一起断言来抓住这种不一致。
6. **期待 3D 旋转或侧面纹理。** 剪影版没有这些；它只证明管线，不负责最终美术品质。

---

## 8. 动手改一改

### 练习 1（简单）：把树的层数从 10 改成 6

只改 `game/art.py` 第 56 行：

```python
TREE_STACK_DEPTH = 6
```

先在纸上预测：`growth = (6-1)*(2,2) = (10,10)`，合成树应为 `74×90`，`TREE_STACK_SHIFT` 自动变成 `(0, -10)`。然后运行：

```powershell
.\.venv\Scripts\python -m unittest discover -s tests -p "test_sprite_stack.py" -v
.\.venv\Scripts\python main.py
```

观察树是不是变"薄"了。思考：为什么测试不用改数字也能过？（因为测试用 `stack_growth(TREE_STACK_DEPTH, DEFAULT_STACK_STEP)` 动态计算期望值，而不是写死 82×98；这正是在守"公式一致"这条契约。）改完恢复为 10。

### 练习 2（中等）：给树换一个非默认步长，观察哪里会坏

在 `make_tree_stack()` 里把 `extrude_stack(...)` 改成 `step=(3, 1)`，但先**不要**改 `TREE_STACK_SHIFT` 的计算。运行 `test_sprite_stack.py`，预测并确认哪些断言失败：

- `test_stacked_art_is_cached_and_larger`：合成树的尺寸变成 `91×89`，但测试按 `stack_growth(10, (2,2))` 期望 `82×98`，失败；
- `test_town_map_uses_stacked_prototype_without_changing_footprint`：`y + surface.height` 不再等于 `base_y`，失败。

正确的修法是：在 `art.py` 里定义一个 `TREE_STACK_STEP = (3, 1)`，同时传给 `extrude_stack(..., step=TREE_STACK_STEP)` 和 `stack_placement_shift(TREE_STACK_DEPTH, TREE_STACK_STEP)`。算一算新的尺寸与偏移：`64+9*3=91`、`80+9*1=89`、`shift=(0,-9)`。如果只改 `make_tree_stack` 里的局部 `step`，就会制造"工厂和偏移不一致"的真实 bug——这正是练习想让你踩一次的坑。做完恢复默认。

### 练习 3（进阶）：用 `compose_stack()` 手拼一个"两层不同颜色"的版本

不用 `extrude_stack()` 的自动平均色，而是用更底层的 API：以 `make_tree(0)` 为原图，用 `make_silhouette_layer(source, (40, 90, 50), 0.9)` 和 `make_silhouette_layer(source, (20, 50, 80), 0.6)` 各做一张剪影，然后：

```python
stacked = compose_stack([source, near_layer, far_layer], step=(2, 2))
```

验证尺寸是 `68×84`（3 层比原图只多 `(4,4)`；如果要 10 层可以再补 7 层，尺寸回到 `82×98`），并检查最远层覆盖的地方确实是偏蓝的暗色、近层绿色盖在远层之上。

然后思考升级到"每层手绘纹理"需要改什么 API：`extrude_stack()` 目前只接受一张 `source`，而 `compose_stack()` 已经接受任意图层列表；缓存键要不要加"朝向"？如果每个物件 60 帧都要动画，还应该每帧合成吗？

---

## 9. 自测题

**Q1.** `depth=10`、`step=(2, 2)`、原图 `64×80` 时，合成图尺寸和放置偏移分别是多少？`base_y` 要不要改？

<details>
<summary>答案</summary>

合成图：宽 `64 + 9*2 = 82`，高 `80 + 9*2 = 98`，即 `82×98`。放置偏移：`(0, -18)`（x 不变，y 提前 18）。`base_y` 不用改，仍是原来的格子底边；`tilemap.py` 中仍写 `base_y=row*TILE + TILE`，而 `y + 合成图高` 恰好等于同一个底边。

</details>

**Q2.** 为什么 `stack_placement_shift()` 的 x 是 0，而 y 是负数？

<details>
<summary>答案</summary>

`compose_stack()` 把第 0 层（原图）放在合成画布的 `(0, (N-1)*rise)`：左缘仍贴着画布左缘，但画布向上多长了 `(N-1)*rise`，原图因此位于画布内部的下方。要让它回到原来的世界坐标位置，合成图左上角就必须比原图左上角向上提 `(N-1)*rise`，也就是 y 加一个负数；x 方向画布只向右长，左缘没动，所以 x 偏移为 0。这样画布底边仍然等于原图底边。

</details>

**Q3.** `compose_stack()` 为什么从 `layers[-1]` 画到 `layers[0]`？如果反过来会怎样？

<details>
<summary>答案</summary>

输入约定是"近 → 远"（`layers[0]` 是完整原图，`layers[-1]` 是最远剪影）。画家算法要求先画远的、再画近的，近层才能盖住远层。如果反过来从近到远画，最远的剪影最后画，会盖住原图右上方的一部分细节（门窗、高光等），测试里 `(1, 2)` 的预期颜色也会从红变绿。

</details>

**Q4.** 为什么不在 `Drawable.draw()` 里每帧调用 `extrude_stack()`？预渲染 + 缓存省下了什么？

<details>
<summary>答案</summary>

`Drawable.draw()` 每帧对每个物件执行一次。若每个物件现场合成 10 层，100 个物件 × 10 层 × 60 FPS = 每秒 6 万次 `blit`，还要每秒重新生成 mask 和分配新 `Surface`。预渲染 + `lru_cache` 让合成只在启动/首次调用时发生一次，运行时每个物件仍只有一次 `target.blit()`，而且同参数返回同一个对象、不重复占内存。

</details>

**Q5.** 剪影版 Sprite Stack 做不到什么？如果要"侧面有木纹/瓦片"，下一步可以怎么做？

<details>
<summary>答案</summary>

它用同一张原图的 alpha 轮廓和平均色生成所有后层剪影，所以：没有独立纹理（屋顶和侧墙同色）、不能旋转、没有透视缩放和光照模型，也不是 3D 模型。要更真实，可以为每一层手绘不同的侧面纹理，或从体素数据切片生成每层图像；`compose_stack()` 接受任意同尺寸图层列表，已经为这种升级留好了底层接口。代价是素材、启动合成时间和内存都会增加，并且需要把朝向/帧加入缓存键。

</details>

---

## 10. 一页速查

```text
game/sprite_stack.py（254 行）：
  纯 pygame 工具库，不 import settings/art/tilemap/world
  只做三件事：算几何、生成剪影、合成一张大图

核心公式（N = depth，step = (side, rise)，原图 w×h）：
  合成尺寸 = (w + (N-1)*side, h + (N-1)*rise)
  第 i 层左上角 = (i*side, (N-1-i)*rise)      i=0 是正面原图
  放置偏移 shift = (0, -(N-1)*rise)
  画布只向右、向上长 → 左缘不动，底边靠 y 偏移保持

API：
  stack_growth(depth, step=DEFAULT_STACK_STEP) -> (dx, dy)
  stack_placement_shift(depth, step=DEFAULT_STACK_STEP) -> (0, -dy)
  compose_stack(layers, step=DEFAULT_STACK_STEP) -> Surface
      layers 近→远、同尺寸；从远往近 blit
  make_silhouette_layer(source, color, shade=1.0) -> Surface
      mask.from_surface（alpha>127）+ to_surface
  extrude_stack(source, depth=9, step=(2,2), *,
                base_color=None, near_shade=0.80, far_shade=0.46) -> Surface
      depth=1 返回 source.copy()
      base_color 缺省用 average_color(consider_alpha=True)[:3]
      剪影明暗从 near_shade 线性变到 far_shade

原型参数（game/art.py）：
  树：TREE_STACK_DEPTH=10，near 0.82 → far 0.46
      64×80 → 82×98，TREE_STACK_SHIFT=(0,-18)
  海生船屋：BUILDING_STACK_DEPTH=9，near 0.80 → far 0.46
      160×96 → 176×112，BUILDING_STACK_SHIFT=(0,-16)
  两者都用 DEFAULT_STACK_STEP=(2,2)

接入（game/tilemap.py）：
  Building.stacked=True（仅 chen_haisheng）
    → ensure_surface() 选 make_building_stack
    → Drawable.y += BUILDING_STACK_SHIFT[1]；base_y 仍 rect.bottom
  STACKED_TREE_TILES={(16,17)}
    → _add_tree() 选 make_tree_stack；y += TREE_STACK_SHIFT[1]
    → base_y 仍 row*TILE+TILE；碰撞仍是原矩形/格子
  world.draw() 不变：按 base_y 排序，每个 Drawable 一次 blit

边界与坑：
  depth>=1；step 非负且不能 (0,0) → 否则 ValueError
  空 layers / 尺寸不一致 → ValueError
  lru_cache 返回共享 Surface，别在上面继续画
  源图必须 SRCALPHA，否则剪影是整张不透明矩形
  别用贴图尺寸改碰撞盒；别忘加 shift
  剪影没有侧面纹理、不能旋转、没有透视/光照

跑：
  .\.venv\Scripts\python -m unittest discover -s tests -p "test_sprite_stack.py" -v
  .\.venv\Scripts\python -m unittest discover -s tests -v
```

---

上一篇：[`17-package-init.md`](17-package-init.md) · 下一篇：[`19-tests-test_sprite_stack.md`](19-tests-test_sprite_stack.md)——怎么用测试锁住这套几何与接入。
