# `game/camera.py`：只保存两个数字的取景框

> 文件位置：`game/camera.py` · 79 行 · 难度：★★☆☆☆
>
> 前置阅读：[`01-main.md`](01-main.md)（`dt` 是什么）、[`08-game-tilemap.md`](08-game-tilemap.md)（地图为什么比窗口大）。
>
> 读完后你应该能回答：
> - 玩家在地图上走，屏幕上的画面为什么反过来"往后退"？
> - 为什么地图比窗口小时，镜头会居中而不是卡在左上角？
> - 镜头坐标明明是小数，为什么画东西前一定要取整？
> - `1 - exp(-8 * dt)` 里的 `8` 改大改小，手感会变成什么样？

---

## 0. 一句话定位

**`Camera` 不画任何东西，它只保存"取景框左上角在地图里的坐标" `(x, y)`，并提供"世界坐标 → 屏幕坐标"的换算。**

删掉它会怎样？`World.draw` 里的地面裁剪、角色定位、调试框全都没有坐标基准，游戏直接报 `AttributeError`。但它的逻辑又极少：整个类只有两个状态、四个公开方法和三个只读属性。

一个常见的误解是"摄像机就是玩家"。不是。玩家 `(x, y)` 会瞬间变化，摄像机 `(x, y)` 是慢慢追上去的——**两者的差值，就是角色在屏幕上的位置。**

---

## 1. 它在整个游戏里的位置

```
main.py 主循环
  └─ World.update(dt, keys)                        world.py:181
       ├─ player.update(...)                        改变 player.x / player.y
       └─ camera.follow(player.x, player.y, dt)     world.py:204
                                                      │
                                                      ▼
                                          camera.x / camera.y
                                          （世界坐标，float）
                                                      │
World.draw(screen)                                    │
  ├─ 地面：ground_surface.blit(...,                     │
  │        Rect(camera.ix, camera.iy, W, H))          world.py:259-264
  ├─ 物件 / NPC / 玩家：item.draw(screen, camera)       │
  │     └─ camera.world_to_screen(self.x, self.y) ─────┘
  ├─ 名字标签：npc.name_anchor(camera)                world.py:299
  └─ F3 调试层：rect.move(-camera.ix, -camera.iy)      world.py:377
```

两个方向要分清：

- **更新阶段**：摄像机读玩家的位置，把自己往前挪一点（`follow`）。
- **绘制阶段**：所有东西读摄像机的 `ix/iy`，把自己换算到屏幕上。

摄像机本身从不接触 `pygame.Surface`，也不 import `Player`。这种"只做坐标变换"的定位，让它能被单独测试，也能被截图模式直接 `snap_to`（`world.py:414`）。

---

## 2. 读之前必须懂的 5 个概念

### 2.1 世界坐标 vs 屏幕坐标

地图是一整张 1408×1216 的大图（`MAP_COLS * TILE` × `MAP_ROWS * TILE`，见 `settings.py:38-39`），但窗口只有 960×640。

- **世界坐标**：以地图左上角为原点。玩家在码头，x 可能就是 900。
- **屏幕坐标**：以窗口左上角为原点，范围永远是 `0..959` / `0..639`。

同一个点在不同时刻可以有两个坐标。摄像机负责在两者之间换算。

### 2.2 取景框公式

把窗口想成一张纸，在世界地图上滑动。纸的左上角坐标是 `(camera.x, camera.y)`，那么：

```
screen_x = world_x - camera.x
screen_y = world_y - camera.y
```

反过来，想让某个点出现在屏幕正中间：

```
camera.x = target_x - SCREEN_WIDTH / 2
camera.y = target_y - SCREEN_HEIGHT / 2
```

`snap_to`（`camera.py:40-44`）和 `follow`（`camera.py:52-53`）算的都是这个"理想位置"，区别只在于是立刻过去还是慢慢过去。

### 2.3 线性插值（lerp）

```python
value += (target - value) * factor
```

`factor` 在 0 到 1 之间：0 表示不动，1 表示瞬间到达，0.2 表示每次只走剩余距离的 20%。这是游戏里最常见的"平滑"写法。

### 2.4 帧率无关的指数平滑

如果 `factor` 固定成 `0.1`，那么 60 FPS 的电脑每秒插值 60 次，30 FPS 只插值 30 次——同样的代码，镜头追随速度差一倍。

数学上，持续 `t` 秒后剩余距离应该是 `exp(-k * t)`。所以单帧（时长 `dt`）应该走掉：

```
factor = 1 - exp(-k * dt)
```

这样不管这一帧多长，乘起来的总效果只和真实时间有关。`8` 就是这里的 `k`。

### 2.5 像素画必须用整数坐标

像素画是"一格一格"的。如果一张图被画在 `x = 100.37`，pygame 最终还得把它落到某个整数像素上；当小数部分在 0.5 附近来回跳时，同一张图会在相邻两个像素之间抖动，看起来像"纹理在爬"。

所以真正的绘制偏移必须是整数。`camera.py` 保留浮点 `x/y` 是为了平滑，但对外提供取整后的 `ix/iy`。

---

## 3. 代码地图

| 行号 | 内容 | 一句话 |
| --- | --- | --- |
| 1–9 | 模块 docstring | 讲清"取景框"和 lerp 的意图 |
| 11–17 | import | `math.exp` + 屏幕尺寸 |
| 20–25 | `Camera.__init__` | 只保存地图尺寸和浮点坐标 |
| 27–38 | `_clamp` | 边界钳制 / 小地图居中 |
| 40–44 | `snap_to` | 立刻对准（初始化、截图） |
| 46–58 | `follow` | 每帧平滑追随 |
| 60–67 | `ix` / `iy` | 取整后的镜头坐标 |
| 69–71 | `world_to_screen` | 单点换算 |
| 73–75 | `apply` | 整个 Rect 换算 |
| 77–79 | `view_rect` | 当前可见的世界矩形 |

---

## 4. 逐段讲解

### 4.1 第 20–25 行：为什么坐标是 `float`

```python
class Camera:
    def __init__(self, map_width: int, map_height: int) -> None:
        self.map_width = map_width
        self.map_height = map_height
        self.x = 0.0
        self.y = 0.0
```

`x/y` 是 `0.0` 而不是 `0`，因为它们要参与插值，会长期处于小数状态。地图尺寸则用整数保存，用来算边界。

注意构造函数**不接收玩家**。摄像机不知道玩家是谁，`follow` 时才由 `World` 把目标坐标传进来。这避免了 `Camera → Player → Camera` 的循环依赖。

### 4.2 第 27–38 行：`_clamp` 的四种情况

```python
def _clamp(self) -> None:
    """镜头不能越过地图边界。地图比窗口小时，居中显示。"""
    max_x = max(0, self.map_width - SCREEN_WIDTH)
    max_y = max(0, self.map_height - SCREEN_HEIGHT)
    if self.map_width <= SCREEN_WIDTH:
        self.x = (self.map_width - SCREEN_WIDTH) / 2
    else:
        self.x = min(max(self.x, 0), max_x)
```

x 轴和 y 轴完全对称，可以只看横向：

| 情况 | 结果 | 屏幕上的效果 |
| --- | --- | --- |
| 地图比窗口宽（正常） | 钳制到 `[0, map_width - 960]` | 走到最左/最右时镜头停住，角色继续走到屏幕边缘 |
| 地图比窗口窄（小地图） | 固定为 `(map_width - 960) / 2`，是**负数** | 整张地图居中，两侧留黑边 |

小地图那一支为什么是负数？假设地图宽 600：

```
(600 - 960) / 2 = -180
```

屏幕坐标 = 世界坐标 − (−180) = 世界坐标 + 180。地图左边 0 就画在屏幕 x=180 处，右边 600 画在 780 处，左右各留 180 像素——正好居中。

`max(0, ...)` 只是为了让"地图比窗口小"时 `max_x` 不为负；真正判断用的是下面那个 `if`。

> **常见坑**：以为 `_clamp` 只处理"别走出去"。它还负责小地图居中。把 `if/else` 改成一句 `self.x = min(max(self.x, 0), max_x)`，小地图就会贴死在左上角，右侧和底部全是黑边。

### 4.3 第 40–44 行 vs 第 46–58 行：瞬移与平滑

```python
def snap_to(self, target_x: float, target_y: float) -> None:
    """立刻把镜头对准目标（初始化时用）。"""
    self.x = target_x - SCREEN_WIDTH / 2
    self.y = target_y - SCREEN_HEIGHT / 2
    self._clamp()
```

```python
def follow(self, target_x: float, target_y: float, dt: float) -> None:
    desired_x = target_x - SCREEN_WIDTH / 2
    desired_y = target_y - SCREEN_HEIGHT / 2
    factor = 1.0 - math.exp(-8.0 * dt)
    self.x += (desired_x - self.x) * factor
    self.y += (desired_y - self.y) * factor
    self._clamp()
```

两者算的 `desired` 完全一样，差别是赋值方式：

- `snap_to`：`self.x = desired`，一步到位。用在两处——`World.__init__` 创建好玩家后（`world.py:75`），以及截图模式（`world.py:414`）。否则第一帧镜头会从 `(0,0)` 慢慢飘过去，截图里玩家可能不在画面中。
- `follow`：只走剩余距离的一部分。用在每帧 `update` 末尾（`world.py:204`）。

顺序很重要：`World.update` 先更新玩家，再 `camera.follow`，所以摄像机追的是**这一帧的新位置**。如果反过来，镜头会永远慢一帧。

### 4.4 第 55 行：`1 - exp(-8 * dt)` 到底好在哪

先把 `8` 放一边，只看结构。设目标静止，剩余距离为 `D`，一帧后：

```
D_new = D * exp(-8 * dt)
```

连续走 `t` 秒（不管切成多少帧），剩余距离都是 `D * exp(-8t)`。这就是"帧率无关"：30 FPS 和 144 FPS 的玩家，看到镜头在同一时刻到达同一位置。

固定 `0.1` 会怎样？

| 帧率 | 每秒因子 | 0.5 秒后剩余 |
| --- | --- | --- |
| 30 FPS | `0.9^15 ≈ 0.206` | 20.6% |
| 60 FPS | `0.9^30 ≈ 0.042` | 4.2% |
| 144 FPS | `0.9^72 ≈ 0.0005` | 0.05% |

同一台机器掉帧，镜头的手感就变了。指数写法把这层耦合去掉了。

`8` 是手感参数，单位是"每秒"。它对应的时间常数是 `1/8 = 0.125` 秒：大约 0.125 秒走完 63%，0.375 秒走完 95%。玩家以 165 px/s 匀速走时，镜头会稳定落后：

```
165 / 8 ≈ 20.6 像素
```

也就是角色大致固定在屏幕中心偏前 20 像素的位置——这就是"跟随感"的来源。`8` 越大越贴脸（像钉死），越小越"拖沓"。

> **为什么不在 `follow` 里再乘 `dt`？**
> 不用。`factor` 里已经含了 `dt`，再乘一次会变成"速度乘时间再乘时间"，帧率一低镜头几乎不动。

### 4.5 第 60–79 行：三个换算工具和取整

```python
@property
def ix(self) -> int:
    """取整后的镜头坐标。像素画必须用整数偏移，否则纹理会抖动。"""
    return round(self.x)

@property
def iy(self) -> int:
    return round(self.y)

def world_to_screen(self, x: float, y: float) -> tuple[int, int]:
    return round(x - self.x), round(y - self.y)

def apply(self, rect: pygame.Rect) -> pygame.Rect:
    return rect.move(-self.ix, -self.iy)

@property
def view_rect(self) -> pygame.Rect:
    return pygame.Rect(self.ix, self.iy, SCREEN_WIDTH, SCREEN_HEIGHT)
```

四个东西各有用途：

| 名字 | 输入 | 输出 | 本作在哪用 |
| --- | --- | --- | --- |
| `ix/iy` | 无 | 整数镜头坐标 | 地面裁剪 `world.py:260`、调试框 `world.py:377` |
| `world_to_screen` | 世界坐标点 | 整数屏幕坐标 | 角色绘制 `sprites.py:122`、名字锚点 `sprites.py:134` |
| `apply` | 世界 Rect | 平移后的 Rect | 目前没有调用者，留给需要整块平移的代码 |
| `view_rect` | 无 | 可见世界区域 | 目前没有调用者，可用于视锥裁剪 |

`round` 而不是 `int`：`int(-0.6)` 是 `0`，`round(-0.6)` 是 `-1`。镜头在小地图居中是负数，用 `int` 会朝 0 截断，导致上下/左右不对称地差 1 像素。`round` 是四舍六入五成双，至少方向一致。

**细节不一致**：`world_to_screen` 是"先减后取整"，`apply` 是"先取整再减"。对同一个世界坐标，两者最多差 1 像素。现在角色走 `world_to_screen`、地面走 `ix`，所以理论上角色和地面可能有一像素的相对抖动。实践中因为角色本身也是整数步进，看不出来；但如果你以后做"角色站在可移动平台上"，要统一成一种。

### 4.6 三个容易踩的坑

> **常见坑 1：把 `follow` 放进 `draw`。**
> 绘制函数应该是只读的。每帧 `draw` 可能被调用多次（比如截图、调试），镜头就会追多次。更新只放在 `update` 里（`world.py:204`）。

> **常见坑 2：忘了 `_clamp` 的顺序。**
> 必须先插值、再钳制。如果先钳制再插值，镜头会在边界处"先停住又被拉出去"，产生一帧的过冲。

> **常见坑 3：直接 `int(camera.x)` 去画。**
> 小数部分 0.5 附近来回跳时，纹理整张图会左右抖一像素。所有最终落到 `blit` 的偏移都应该是 `ix/iy` 或 `world_to_screen` 的返回值。

> **重构思考**：`apply` 和 `view_rect` 目前是"设计了但没用"的 API。`world.py` 里有三处手写 `rect.move(-camera.ix, -camera.iy)`（358、366、372 行），完全可以改成 `camera.apply(rect)`。这样"世界→屏幕"的规则只有一处实现。是否值得改？如果只有三处，收益一般；但如果以后加小地图、雷达、鼠标拾取，统一入口会省很多事。

---

## 5. 关键函数逐个拆

### `Camera(map_width, map_height)`

- **参数**：地图像素尺寸。`World` 传的是 `MAP_COLS * TILE, MAP_ROWS * TILE`（`world.py:74`）。
- **初始状态**：`x = y = 0.0`，即取景框在地图左上角。
- **副作用**：无。
- **边界**：尺寸传 0 也不会崩，`_clamp` 会把镜头居中到负坐标。

### `_clamp() -> None`

- **输入**：`self.x/y`、地图尺寸、屏幕尺寸。
- **输出**：无返回值，直接改 `self.x/y`。
- **副作用**：会覆盖调用者刚算出的值。
- **边界**：地图恰好等于窗口时走 `<=` 分支，结果是 `0`，等价于不滚动。

### `snap_to(target_x, target_y) -> None`

- **参数**：世界坐标中的目标点（通常是玩家脚底）。
- **行为**：把目标放到屏幕正中，然后钳制。
- **边界**：目标在地图角落时，玩家不会在屏幕正中，而是在靠边的位置——这是正确的，因为镜头不能越界。

### `follow(target_x, target_y, dt) -> None`

- **参数**：目标点、这一帧的秒数。
- **行为**：朝理想位置插值 `1 - exp(-8dt)`，再钳制。
- **边界**：`dt = 0` 时 `factor = 0`，完全不动的；`dt` 很大时 `factor → 1`，退化成 `snap_to`。主循环已把 `dt` 限制在 0.05（`main.py:122`），所以不会真的瞬移。
- **不负责**：读取键盘、判断玩家是否在移动。玩家停下时镜头仍会继续收敛到目标。

### `ix` / `iy`（property）

- **返回**：`round(self.x)` / `round(self.y)`，`int`。
- **注意**：每次访问都重新 `round`，不是缓存值。访问频率是每帧几次，开销可以忽略。

### `world_to_screen(x, y) -> tuple[int, int]`

- **参数**：任意世界坐标（浮点）。
- **返回**：屏幕坐标，已取整。
- **边界**：结果可能为负或超过窗口，调用者自己决定要不要画（例如名字标签在 `world.py:300` 做了范围检查）。

### `apply(rect) -> pygame.Rect`

- **参数**：世界坐标的 `Rect`。
- **返回**：新 `Rect`，原对象不改（`Rect.move` 返回新对象）。
- **边界**：只适用于整数 `Rect`；浮点位置请用 `world_to_screen`。

### `view_rect`（property）

- **返回**：`Rect(ix, iy, SCREEN_WIDTH, SCREEN_HEIGHT)`，单位是世界坐标。
- **用途**：判断某个物件是否在屏幕内、做视锥裁剪、小地图取景。

---

## 6. 和其他文件怎么配合

| 方向 | 文件 | 约定 |
| --- | --- | --- |
| 我依赖 | `settings.py` | `SCREEN_WIDTH / SCREEN_HEIGHT`，窗口尺寸变了自动生效 |
| 我被创建 | `game/world.py:74` | 传地图像素尺寸 |
| 我被调用 | `game/world.py:75, 414` | `snap_to` 初始化 / 截图 |
| 我被调用 | `game/world.py:204` | 每帧 `follow` |
| 我被读取 | `game/world.py:259-264` | 地面只 blit 可见区域 |
| 我被读取 | `game/world.py:377-391` | F3 调试框平移 |
| 我服务 | `game/sprites.py:122, 134` | `Actor.draw` / `name_anchor` 调 `world_to_screen` |

**接口契约**：`Actor.draw(target, camera)` 只要求 `camera` 有 `world_to_screen`。如果你写一个假的 camera（比如固定不动的测试替身），只要实现这一个方法，角色就能画。

---

## 7. 怎么调试

| 想看什么 | 怎么做 |
| --- | --- |
| 镜头当前在哪 | 临时在 `World.update` 末尾 `print(round(camera.x), round(camera.y))` |
| 镜头是否抖动 | 按 `F3`，看红/黄/绿框是否跟着地面一起抖；或录屏逐帧看 |
| 玩家为什么贴边 | 走到地图最右，看 `camera.x` 是否停在 `1408-960=448` |
| 小地图居中是否生效 | 临时把 `MAP_COLS/MAP_ROWS` 调小（只改本地实验分支），看两侧黑边是否对称 |
| 截图里玩家不在中间 | 检查 `prepare_screenshot` 是否调了 `snap_to`（`world.py:414`） |

一个安全的观察方法：在 `follow` 里只打印"变化超过 0.5 像素"的帧，避免每秒 60 行刷屏。

```python
old = self.x
self.x += (desired_x - self.x) * factor
if abs(self.x - old) > 0.5:
    print("camera", round(self.x, 1), round(self.y, 1))
```

---

## 8. 动手改一改

### 练习 1（简单）：改 `8`，感受跟随

把 `camera.py:55` 的 `8.0` 依次改成 `2.0`、`30.0`，各跑 30 秒。

```python
factor = 1.0 - math.exp(-2.0 * dt)    # 很拖，像镜头被绳子拉着
factor = 1.0 - math.exp(-30.0 * dt)   # 几乎钉死，快速转身会有点晕
```

预测：哪个值会让角色更靠近屏幕中心？哪个值在玩家急停时还会"滑"一段？

### 练习 2（中等）：让窗口比地图大

最安全的办法是不改游戏，直接用一段脚本观察：

```python
from game.camera import Camera

c = Camera(600, 400)          # 比 960×640 的窗口小
c.snap_to(300, 200)           # 目标在假想地图正中
print(c.x, c.y)               # 期望 (-180, -120)
print(c.view_rect)            # Rect(-180, -120, 960, 640)
```

负的 `view_rect.x/y` 就是"地图居中、四周留背景"的证据。

想肉眼看到效果，可以临时把 `settings.py` 的 `SCREEN_WIDTH/SCREEN_HEIGHT` 调成 `1500×1300`（比 1408×1216 的地图大），再跑一次。注意两点：

1. 这么大的窗口可能超出你的显示器，截图模式（`--screenshot`）更容易看全；
2. **不要反过来把 `MAP_COLS/MAP_ROWS` 改小**——`tilemap.py` 里有大量写死的建筑/船只格子坐标（例如 `tile_x=31`、`tile_y=30`），地图一缩小就会越界崩溃，`tests/test_map.py` 也会失败。地图尺寸不是单独一个数字，它和地形布局是一套的。

### 练习 3（进阶）：加一个"死区"

现在镜头永远把玩家放在正中。想要"玩家在屏幕中间一小块区域走动时镜头不动"，可以给 `follow` 加死区：

```python
def follow(self, target_x, target_y, dt, deadzone: float = 0.0) -> None:
    center_x = self.x + SCREEN_WIDTH / 2
    center_y = self.y + SCREEN_HEIGHT / 2
    if abs(target_x - center_x) <= deadzone:
        desired_x = self.x          # 横向不追
    else:
        # 只追超出死区的那部分，避免"一出死区就跳一下"
        desired_x = target_x - SCREEN_WIDTH / 2
        if target_x > center_x:
            desired_x -= deadzone
        else:
            desired_x += deadzone
    ...  # y 同理，然后照旧插值 + _clamp
```

调用处改成 `camera.follow(self.player.x, self.player.y, dt, deadzone=40)`。思考：死区边缘会不会出现"镜头突然开始动"的突变？怎样用平滑曲线消除？

---

## 9. 自测题

**Q1.** 玩家世界坐标 `x=500`，`camera.x=120.4`，屏幕上画在哪个 x？如果 `camera.ix` 是 120，两者差多少？

<details>
<summary>答案</summary>

`world_to_screen` 算 `round(500 - 120.4) = round(379.6) = 380`。用 `ix` 算是 `500 - 120 = 380`，这里恰好一样。一般情况下两者最多差 1 像素，因为一个先减后取整、一个先取整后减。

</details>

**Q2.** 地图 1408 宽、窗口 960 宽，`camera.x` 的合法范围是多少？玩家走到最右边时，角色在屏幕的哪个位置？

<details>
<summary>答案</summary>

范围是 `[0, 1408-960] = [0, 448]`。玩家在最右边（世界 x≈1408）时，镜头停在 448，角色出现在屏幕 `1408-448=960` 附近，也就是右边缘。镜头不越界，角色可以走到边上。

</details>

**Q3.** 为什么 `factor` 用 `1 - exp(-8dt)`，而不是固定 `0.1`？

<details>
<summary>答案</summary>

固定 0.1 时，每秒插值次数随帧率变化，30 FPS 和 144 FPS 的跟随速度不同。指数形式保证"经过 t 秒后剩余距离是 `exp(-8t)`"，与帧数无关。`8` 只决定手感，不决定帧率适配。

</details>

**Q4.** 地图比窗口小时，`_clamp` 算出的 `camera.x` 为什么是负数？举一个数验证。

<details>
<summary>答案</summary>

地图宽 600、窗口 960，`(600-960)/2 = -180`。屏幕坐标 = 世界 − (−180) = 世界 + 180。地图左边缘画在 180，右边缘画在 780，左右各留 180，正好居中。

</details>

**Q5.** 如果我把 `follow` 里的 `self._clamp()` 删掉，玩家走到地图角落时画面会怎样？

<details>
<summary>答案</summary>

镜头会继续朝"把玩家放正中"的目标移动，越过地图边界，画面里出现地图外的空白/背景色。角色仍会在屏幕中央，但取景框已经不在有效地图内。`_clamp` 就是防止这件事。

</details>

---

## 10. 一页速查

```text
Camera 只保存：地图尺寸 (map_width, map_height) + 镜头左上角 (x, y) 浮点

核心公式：
  screen = world - camera
  desired = target - screen_size / 2

两个入口：
  snap_to(target)          立刻对准，用于初始化 / 截图
  follow(target, dt)       每帧平滑，用于正常游玩

平滑：
  factor = 1 - exp(-8 * dt)   帧率无关
  8 越大越贴脸，8 越小越拖
  时间常数 1/8 = 0.125s；165px/s 时稳态落后约 20px

边界：
  地图 >= 窗口：clamp 到 [0, map - window]
  地图 <  窗口：固定 (map - window)/2（负数，居中）

对外：
  ix / iy                  取整后的镜头坐标（画图必须用）
  world_to_screen(x, y)    单点换算
  apply(rect)              整块 Rect 平移（当前未使用）
  view_rect                可见世界矩形（当前未使用）

最常见错误：
  在 draw 里 follow / 忘了 clamp / 用 int 代替 round
```

上一篇：[`08-game-tilemap.md`](08-game-tilemap.md)——地图、碰撞和可达性。
下一篇：[`10-game-sprites.md`](10-game-sprites.md)——角色怎么在镜头里走动。
