# `game/sprites.py`：脚底一个盒子，决定谁能站在哪

> 文件位置：`game/sprites.py` · 245 行 · 难度：★★★☆☆
>
> 前置阅读：[`07-game-art.md`](07-game-art.md)（`make_character_frames` 从哪来）、[`08-game-tilemap.md`](08-game-tilemap.md)（`rect_walkable` 怎么判）、[`09-game-camera.md`](09-game-camera.md)（`world_to_screen`）。
>
> 读完后你应该能回答：
> - 为什么 32×48 的精灵，真正参与碰撞的只有 20×12 的一块？
> - 斜着走为什么不会变成 1.414 倍速？先横后竖的碰撞为什么能"贴墙滑"？
> - 角色的 `(x, y)` 到底指身上哪个点？画图时为什么要往上偏 46 像素？
> - NPC 明明不移动，为什么每帧还要调 `update_animation`？

---

## 0. 一句话定位

**`sprites.py` 定义"会站在地图上的人"：位置用脚底中心表示，碰撞只用脚下一小块矩形，动画在站立帧和两个迈步帧之间切换，绘制时把精灵往上偏移让脚落地。**

它不读地图文件，也不决定 NPC 说什么。它只回答两个问题：

1. 给我一个想去的脚底位置，这里能不能站？（`_can_stand`）
2. 给我一块画布和摄像机，我长什么样？（`draw`）

删掉它会怎样？`world.py` 无法创建玩家和 NPC，游戏起不来；`ui.py` 的对话框也拿不到 `npc.frames` 作为缺少立绘时的回退头像。

---

## 1. 它在整个游戏里的位置

```
data.py / tilemap.py                 game/art.py
  角色 id、NPC 站位                    make_character_frames(look_id)
        │                                   │
        ▼                                   ▼
World.__init__  ──────────────►  Player(x, y) / NPC(...)
  world.py:54-72                        │  self.frames = {方向: [3 帧]}
                                        │
World.update(dt, keys)                  │
  ├─ player.update(dt, keys, map, npcs) ─┤ 读键盘、归一化、轴分离碰撞
  │                                      ├─ _can_stand → map.rect_walkable
  │                                      │              + npc.feet_rect
  └─ npc.update(dt, player, near) ───────┘ 转头 / 复位
                                        │
World.draw(screen)                      │
  ├─ drawables.sort(key=base_y)  world.py:273
  └─ item.draw(screen, camera) ─────────┘
        ├─ camera.world_to_screen(x, y)
        ├─ blit 影子 (28×10)
        └─ blit 精灵 (32×48)
```

关键点：**玩家和 NPC 是同一个基类 `Actor` 的两个子类。** 排序、绘制、朝向、动画都在基类里；子类只负责"怎么动"。

---

## 2. 读之前必须懂的 6 个概念

### 2.1 精灵坐标 ≠ 碰撞盒坐标

精灵是画出来的图（32×48），碰撞盒是逻辑上的矩形（20×12）。两者可以完全不同大小、不同位置。本作故意让碰撞盒只覆盖脚，原因见 2.2。

### 2.2 为什么只碰脚

如果整个 32×48 都参与碰撞：

- 角色从树枝下走过，头顶碰到树冠就被挡住；
- 站在建筑门口时，上半身会顶住门框；
- 上下相邻的两个 NPC 会隔空相撞。

只碰脚之后，上半身可以自由叠在树/建筑前后，视觉上自然得多。代价是"头可以插进墙里"——但因为有 y 排序和地图物件的遮挡，正常视角下看不出来。

### 2.3 脚底中心坐标

本作约定 `(x, y)` 是**脚底中心**：

```
        (x, y-48) 精灵左上
        ┌────────┐
        │        │  32×48
        │        │
        └────────┘
             ●  (x, y) 脚底中心
```

好处：

- `base_y = y` 直接就是排序基准，不用再算 `y + height`；
- 换一个更高/更矮的角色，脚的位置不变，只改绘制偏移；
- 摄像机对准 `(x, y)` 时，画面中心大致在角色脚下，不是头顶。

### 2.4 轴分离碰撞

想往右下走时，不直接尝试 `(x+dx, y+dy)`，而是：

1. 先试 `(x+dx, y)`，能站就更新 x；
2. 再试 `(x, y+dy)`，能站就更新 y。

如果右边是墙、下面是路，第 1 步被拒绝、第 2 步成功——角色沿着墙"滑"下去。这就是几乎所有 2D 游戏都用的"贴墙滑"。

### 2.5 归一化

同时按右和下，`dx=1, dy=1`，长度是 `√2 ≈ 1.414`。如果直接乘速度，斜走会快 41%。所以先除以长度，让 `(dx, dy)` 变成单位向量。

### 2.6 动画时间 vs 帧号

`anim_time` 是一直累加的秒数，`frame` 是由它算出来的 0/1/2。**不要直接写"每帧 frame += 1"**，否则帧率一变，腿的倒腾速度就变了。

---

## 3. 代码地图

| 行号 | 内容 | 一句话 |
| --- | --- | --- |
| 1–20 | 模块 docstring | 画了"精灵大、碰撞小"的示意图 |
| 22–33 | import | `math`、pygame、art、settings |
| 35–36 | `WALK_FRAME_TIME` | 迈一步 0.14 秒 |
| 38–44 | `_DIRECTION_VECTORS` | 四方向单位向量（当前未被使用） |
| 47–68 | `Actor.__init__` | 名字、外观、脚底坐标、动画状态 |
| 74–84 | `feet_rect` | 20×12 碰撞盒 |
| 86–89 | `base_y` | y 排序基准 |
| 91–92 | `distance_to` | 两个脚底中心的距离 |
| 94–101 | `face_towards` | 比较 \|dx\|/\|dy\| 决定朝向 |
| 107–114 | `update_animation` | 按时间切 1/2 帧 |
| 120–130 | `draw` | 影子 + 精灵 |
| 132–135 | `name_anchor` | 名字标签的屏幕锚点 |
| 138–216 | `Player` | 键盘输入 + 移动 + 碰撞 |
| 158–196 | `Player.update` | 读键、归一化、轴分离 |
| 198–216 | `Player._can_stand` | 地图 + NPC 双重检查 |
| 219–245 | `NPC` | 不移动，只转头 |

---

## 4. 逐段讲解

### 4.1 第 47–68 行：`Actor` 保存了什么

```python
class Actor:
    """玩家和 NPC 的共同基类：位置、朝向、动画帧、绘制。"""

    def __init__(
        self,
        name: str,
        look_id: str,
        x: float,
        y: float,
        *,
        speed: float = 0.0,
    ) -> None:
        self.name = name
        self.look_id = look_id
        self.x = float(x)
        self.y = float(y)
        self.speed = float(speed)
        self.direction = "down"
        self.moving = False
        self.anim_time = 0.0
        self.frame = 0
        self.frames = make_character_frames(look_id)
```

逐项看：

| 字段 | 含义 | 谁在用 |
| --- | --- | --- |
| `name` | 显示名（"你"、NPC 的中文名） | 名字标签、对话框 |
| `look_id` | 外观 id（`"player"` 或角色 id） | 传给 `art` 选调色板 |
| `x, y` | 脚底中心，世界坐标 | 碰撞、绘制、摄像机 |
| `speed` | 每秒像素；NPC 为 0 | 只有 `Player.update` 用 |
| `direction` | `down/up/left/right` | 选哪一组帧 |
| `moving` | 这一帧是否在走 | 决定动画推进还是归零 |
| `anim_time` | 走了多少秒 | 算 `frame` |
| `frame` | 0=站立，1/2=迈步 | 取帧 |
| `frames` | `{方向: [Surface, Surface, Surface]}` | 地图绘制；缺少大立绘时的回退头像 |

`speed` 用 keyword-only（`*` 后面），避免 `Actor("a", "b", 1, 2, 3)` 这种看不出第五个参数是什么的调用。

`frames` 来自 `art.make_character_frames`，那个函数带 `@lru_cache`（`art.py:288`），所以同 `look_id` 的所有角色**共享同一组 Surface**。这意味着：你绝对不能对 `self.frames[...]` 做 `fill()`、`set_alpha()` 之类的原地修改，否则所有同外观角色一起变。只读、只 `blit` 是安全的。

### 4.2 第 74–84 行：`feet_rect` 的真实数字

```python
@property
def feet_rect(self) -> pygame.Rect:
    """以脚底中心构造碰撞矩形。"""
    return pygame.Rect(
        round(self.x - PLAYER_FEET_WIDTH / 2),
        round(self.y - PLAYER_FEET_HEIGHT + 2),
        PLAYER_FEET_WIDTH,
        PLAYER_FEET_HEIGHT,
    )
```

代入 `PLAYER_FEET_WIDTH = 20`、`PLAYER_FEET_HEIGHT = 12`（`settings.py:50-51`）：

| 边 | 值 |
| --- | --- |
| left | `x - 10` |
| right | `x + 10` |
| top | `y - 12 + 2 = y - 10` |
| bottom | `y - 10 + 12 = y + 2` |

所以碰撞盒是 `20×12`，横向正好以脚底为中心，纵向从脚上方 10 像素延伸到脚下方 2 像素。

**为什么 `+2`？** 让盒子的底边比脚底点低 2 像素。这样：

- 角色站在地块边缘时，盒子会稍微"压住"下一格，不会因为浮点误差在边界反复横跳；
- 影子（底边也是 `y+2`）和碰撞盒底边对齐，视觉上"脚踩实了"。

代价是角色实际能站的区域比看上去小 2 像素。这是手感取舍，不是 bug。

> **注意**：NPC 也用这两个常量。`PLAYER_FEET_*` 这个名字有误导性——它其实是"所有 Actor 的脚"。如果以后要做体型不同的 NPC，应该把尺寸变成 `Actor.__init__` 的参数，而不是共用全局常量。

### 4.3 第 86–92 行：排序与距离

```python
@property
def base_y(self) -> float:
    """y 排序用的基准线：脚底越靠下，越晚绘制（越靠前）。"""
    return self.y

def distance_to(self, other: "Actor") -> float:
    return math.hypot(self.x - other.x, self.y - other.y)
```

`base_y` 返回脚底 y。`World.draw` 把所有可绘制物按 `base_y` 从小到大排序（`world.py:273`），后画的盖住先画的。脚更靠下 = 离镜头更近 = 应该盖住别人。

`distance_to` 用的是**脚底中心**的直线距离，不是碰撞盒距离。`World` 用它判断 `<= INTERACT_DISTANCE`（54，见 `settings.py:54`）能不能按 E。因为双方都用脚底，站在 NPC 正上方/下方时距离也合理。

### 4.4 第 94–101 行：`face_towards` 的主轴判断

```python
def face_towards(self, other: "Actor") -> None:
    """让 NPC 面向玩家。比较 dx/dy 绝对值，取更明显的那个轴。"""
    dx = other.x - self.x
    dy = other.y - self.y
    if abs(dx) > abs(dy):
        self.direction = "right" if dx > 0 else "left"
    else:
        self.direction = "down" if dy > 0 else "up"
```

玩家在 NPC 右上方时，`dx` 和 `dy` 一正一负。比较绝对值，谁大就朝谁——不会出现"斜着看"这种本作没有的朝向。

边界情况：

- `abs(dx) == abs(dy)`（正好 45°）时走 `else`，即纵向优先。
- `dx == dy == 0`（完全重合）时 `dy > 0` 为假，NPC 会朝上。实际游戏里玩家不可能站进 NPC 的脚（碰撞会拦住），所以不会触发。

### 4.5 第 107–114 行：动画的 1/2 循环

```python
def update_animation(self, dt: float) -> None:
    if self.moving:
        self.anim_time += dt
        # 0/1/2 循环：站立 -> 迈左脚 -> 迈右脚 -> 站立……
        self.frame = 1 + int(self.anim_time / WALK_FRAME_TIME) % 2
    else:
        self.anim_time = 0.0
        self.frame = 0
```

`WALK_FRAME_TIME = 0.14`（第 36 行），所以：

| `anim_time` | `int(t/0.14)` | `% 2` | `frame` |
| --- | --- | --- | --- |
| 0 – 0.139 | 0 | 0 | 1（迈左脚） |
| 0.14 – 0.279 | 1 | 1 | 2（迈右脚） |
| 0.28 – 0.419 | 2 | 0 | 1 |
| 0.42 – 0.559 | 3 | 1 | 2 |

**注释说"0/1/2 循环：站立 → 迈左脚 → 迈右脚 → 站立"，但代码在 `moving` 为真时永远不会回到 0。** 实际是 `1, 2, 1, 2, ...` 两帧交替；0（站立）只在停下时出现。注释和代码不一致，读的时候以代码为准。这样设计其实没问题：走路时一直迈步，停下才站立。

为什么要 `1 +`？因为 `frames[direction]` 是 `[站立, 迈左脚, 迈右脚]`，下标 0 是站立。`1 + 0/1` 正好取后两帧。

为什么要 `int(...) % 2` 而不是 `frame = (frame + 1) % 2`？因为后者和帧率绑定。按累计时间算是帧率无关的：60 FPS 和 30 FPS 走 1 秒，腿都切换 `1/0.14 ≈ 7.1` 次。

`moving` 为假时把 `anim_time` 清零，下次起步从第 1 帧开始，不会"接着上次的步子"。

### 4.6 第 120–135 行：绘制偏移的来历

```python
def draw(self, target: pygame.Surface, camera) -> None:
    screen_x, screen_y = camera.world_to_screen(self.x, self.y)

    # 影子：固定 28x10，稍微比脚宽一点，看起来更自然。
    shadow = make_shadow(28, 10)
    target.blit(shadow, (screen_x - 14, screen_y - 8))

    # 精灵 32x48，脚底对齐 (screen_x, screen_y)。
    image = self.frames[self.direction][self.frame]
    target.blit(image, (screen_x - 16, screen_y - 46))
```

三个偏移要一起看：

```
screen_y - 46 ┌────────┐ 精灵顶（32×48）
              │        │
              │        │
              └────────┘ screen_y + 2  精灵底
screen_y - 8  ┌────────┐ 影子顶（28×10）
              └────────┘ screen_y + 2  影子底
                  ● screen_y            脚底中心
```

- 精灵 `32×48`，水平居中：`screen_x - 16`。垂直让底边落在 `screen_y + 2`：`screen_y - 46 + 48 = screen_y + 2`。
- 影子 `28×10`，水平居中：`screen_x - 14`；底边同样 `screen_y - 8 + 10 = screen_y + 2`。
- 两者底边对齐，且都比脚底点低 2 像素，和 `feet_rect.bottom` 一致。

**为什么精灵底边不是正好 `screen_y`，而是 `+2`？** 因为脚底点上面还有鞋的厚度，脚底点取在"鞋底再往下一点点"更符合透视；同时和碰撞盒的 `+2` 统一。你改其中一个，其他两个要一起改，否则脚会浮空或陷进地里。

`name_anchor`（132–135 行）返回 `screen_y - 54`：精灵顶在 `-46`，名字再高 8 像素，正好悬在头顶。

> **性能细节**：`make_shadow(28, 10)` 每帧、每个角色都新建一个 Surface（`art.py:130` 没有 `lru_cache`）。5 个角色 × 60 FPS = 每秒 300 个 28×10 的 Surface。量不大，但完全没必要。见第 8 节练习 1。

### 4.7 第 158–196 行：`Player.update` 的五个步骤

```python
dx = 0.0
dy = 0.0
if keys[pygame.K_LEFT] or keys[pygame.K_a]:
    dx -= 1.0
...
self.moving = dx != 0 or dy != 0
if not self.moving:
    self.update_animation(dt)
    return
```

**第一步：读输入。** 用 `pygame.key.get_pressed()` 的电平状态（一直按着就一直走），不是事件。左右同时按时 `dx` 先减后加，回到 0，角色不动——这是合理的行为。

**第二步：不动就早退。** 提前 `return` 前仍要调 `update_animation(dt)`，让 `moving=False` 生效、`frame` 归零。这是一个容易漏的点：如果直接 `return`，上一帧的迈步帧会僵在那里。

```python
length = math.hypot(dx, dy)
dx /= length
dy /= length
```

**第三步：归一化。** 只有真的在动才会走到这里，所以 `length` 不会是 0（`dx/dy` 至少一个非零，组合后 `hypot` ≥ 1）。斜向从 `(1,1)` 变成 `(0.707, 0.707)`，速度回到 1 倍。

```python
if abs(dx) > 0:
    self.direction = "right" if dx > 0 else "left"
elif abs(dy) > 0:
    self.direction = "down" if dy > 0 else "up"
```

**第四步：定朝向。** 只要按了左右（哪怕同时按了上下），`dx` 就是 ±0.707，`abs(dx) > 0` 成立，优先水平朝向。只有纯上下时才看 `dy`。这符合"斜走时看侧面"的像素游戏习惯。

```python
step_x = dx * self.speed * dt
step_y = dy * self.speed * dt

if self._can_stand(self.x + step_x, self.y, town_map, npcs):
    self.x += step_x
if self._can_stand(self.x, self.y + step_y, town_map, npcs):
    self.y += step_y
```

**第五步：轴分离移动。** 注意第二个 `_can_stand` 用的是**可能已经更新过的 `self.x`**。如果横向成功、纵向失败，角色就只横移；如果横向失败、纵向成功，就沿墙滑。两次都失败则原地不动。

单帧最大位移：`165 × 0.05 = 8.25` 像素（`dt` 上限在 `main.py:122`），小于脚宽 20、也小于格子 32，所以不会一帧穿过一堵墙。如果有人把 `PLAYER_SPEED` 调到 1000，这个前提就破了——见练习 3。

### 4.8 第 198–216 行：`_can_stand` 的两道门

```python
def _can_stand(self, x, y, town_map, npcs) -> bool:
    """给定一个新脚底位置，判断能不能站过去。"""
    feet = pygame.Rect(
        round(x - PLAYER_FEET_WIDTH / 2),
        round(y - PLAYER_FEET_HEIGHT + 2),
        PLAYER_FEET_WIDTH,
        PLAYER_FEET_HEIGHT,
    )
    if not town_map.rect_walkable(feet):
        return False
    return not any(feet.colliderect(npc.feet_rect) for npc in npcs)
```

这里把 `feet_rect` 的构造逻辑又写了一遍。为什么不复用 `self.feet_rect`？因为要测的是**假设位置** `(x, y)`，不是当前位置。这是合理的重复，但也是一个重构点：可以抽一个 `_feet_at(x, y)` 的静态方法。

两道门：

1. `town_map.rect_walkable(feet)`：地图边界、不可走格子、建筑/树/石头的 `solid_rects`（`tilemap.py:610-635`）。
2. 任意 NPC 的脚与自己的脚相交 → 不能站。

**为什么不检查玩家自己？** `npcs` 列表里只有 NPC，玩家不在里面。NPC 也不会反过来检查玩家（它根本不移动），所以不会出现"互相推"的循环。

**为什么 NPC 不进 `_can_stand` 的移动逻辑？** 因为 NPC 的 `speed=0`，`update` 只转头。如果以后让 NPC 走动，它也需要同样的 `_can_stand`，否则会穿墙、叠人。

### 4.9 第 236–242 行：`NPC.update`

```python
def update(self, dt: float, player: Player, near: bool) -> None:
    if near:
        self.face_towards(player)
    else:
        self.direction = self.default_direction
    self.moving = False
    self.update_animation(dt)
```

`near` 由 `World` 算好传进来（`world.py:200`），NPC 自己不算距离——避免每个 NPC 都遍历一遍玩家。

- 玩家在 54 像素内：转头看玩家。即使对话框打开、玩家被冻结，这个逻辑仍然执行（`world.py:199-201`），所以对话时 NPC 会看着你。
- 玩家走远：恢复 `default_direction`，本作固定是 `"down"`（第 234 行）。所以小镇居民平时都朝下看。
- `moving = False`：NPC 不走，动画停在站立帧。

`__repr__`（244–245 行）只影响调试打印，例如 `NPC(陈海生, 海生船屋)`。

### 4.10 三个常见坑

> **常见坑 1：直接改 `self.x/self.y`。**
> 例如写 `self.x += 5` 做冲刺、击退、传送。这会绕过 `_can_stand`，角色直接进墙、进海、叠到 NPC 身上。任何位置变化都应该走"算目标 → 检查 → 提交"的流程，或者至少传送后检查一次。

> **常见坑 2：把每帧位移写成固定像素。**
> `self.x += 5` 在 60 FPS 是 300 px/s，在 30 FPS 是 150 px/s。正确写法是 `speed * dt`。同理，动画也别写 `frame += 1`。

> **常见坑 3：把 `PLAYER_FEET_HEIGHT` 改大。**
> 从 12 改成 20，碰撞盒的顶边会从 `y-10` 变成 `y-18`（向上长 8 像素），底边仍然是 `y+2`。看起来只是"更稳"，实际上很多门口、桥面、栅栏缺口的可通过宽度是按 12 调的，改完会出现"明明看着能过却过不去"。改脚尺寸后必须按 F3 走一圈，重点测试桥、门、码头。

> **重构思考**：`_DIRECTION_VECTORS`（38–44 行）定义了四个方向向量，但整个文件没有任何地方用它——`face_towards` 用的是 if/else，`Player.update` 用的是直接加减。这是一段死代码。要么删掉，要么让 `face_towards` 真正用它（例如算点积选最近方向），不要留一个"看起来很重要但没人用"的常量误导读者。

---

## 5. 关键函数逐个拆

### `Actor(name, look_id, x, y, *, speed=0.0)`

- **参数**：显示名、外观 id、脚底世界坐标、每秒速度。
- **副作用**：调用 `make_character_frames(look_id)`；有缓存，重复创建同外观角色很便宜。
- **初始状态**：朝下、站立、`frame=0`。
- **边界**：`look_id` 不存在时 `art` 会退回玩家调色板（`art.py:298`），不会崩。

### `feet_rect`（property）

- **返回**：新的 `pygame.Rect`，每次访问都重新构造。
- **边界**：`x/y` 是浮点时用 `round`；如果 `x` 恰好在 `.5`，`round` 是银行家舍入，可能和直觉差 1 像素。
- **注意**：返回的是新对象，改它不会改角色位置。

### `base_y`（property）

- **返回**：`self.y`。
- **用途**：排序。相同 `base_y` 时顺序取决于列表顺序；`World` 里玩家最后 append（`world.py:271`），所以并列时玩家画在最上面。

### `distance_to(other)`

- **返回**：`math.hypot(dx, dy)`，浮点。
- **边界**：只比脚底中心，不考虑体型；两个高矮不同的角色"距离相同"时，视觉上可能并不一样近。

### `face_towards(other)`

- **副作用**：改 `self.direction`。
- **边界**：45° 时纵向优先；完全重合时朝上。
- **不负责**：动画帧。朝向变了，下一帧 `draw` 自然取新方向的那组图。

### `update_animation(dt)`

- **参数**：这一帧的秒数。
- **副作用**：改 `anim_time` 和 `frame`。
- **边界**：`moving=False` 时把 `anim_time` 清零；`dt` 很大时 `frame` 仍然只在 1/2 之间跳，不会越界。

### `draw(target, camera)`

- **参数**：目标 Surface、任何有 `world_to_screen` 的摄像机。
- **副作用**：往 `target` 上 blit 两次（影子、精灵）。
- **不负责**：排序、裁剪、名字标签。排序在 `World.draw`，名字在 `world.py:298-308`。
- **边界**：角色在屏幕外时仍然会 blit（只是画到看不见的地方）；没有做视锥裁剪。

### `name_anchor(camera)`

- **返回**：`(screen_x, screen_y - 54)`。
- **用途**：`World._draw_name_tag` 用它定位（`world.py:299`）。
- **边界**：返回的是锚点，不是矩形；调用者自己 `get_rect(center=...)`。

### `Player.update(dt, keys, town_map, npcs)`

- **参数**：`keys` 是 `pygame.key.get_pressed()` 的返回值；`town_map` 只要有 `rect_walkable`；`npcs` 只要有 `feet_rect`。
- **副作用**：改 `x/y/direction/moving/anim_time/frame`。
- **边界**：无输入时早退；斜向归一化；轴分离。
- **不负责**：摄像机、对话框、NPC 距离。

### `Player._can_stand(x, y, town_map, npcs)`

- **参数**：假设的脚底坐标。
- **返回**：`bool`。
- **副作用**：无（纯查询）。
- **边界**：地图边界由 `rect_walkable` 处理；NPC 只查脚，不查身体。

### `NPC(character_id, name, x, y, *, home_name)`

- **参数**：角色 id（也是外观 id）、显示名、脚底坐标、住处名。
- **额外字段**：`character_id`（对话引擎用）、`home_name`（对话框显示）、`default_direction`。
- **边界**：`home_name` 为空时对话框会显示" · 某某的地盘"，略怪但不会崩。

### `NPC.update(dt, player, near)`

- **副作用**：改 `direction/moving/frame`。
- **边界**：`near` 由外部决定；`dt` 只影响动画（而 NPC 不走，所以实际只用于归零）。

---

## 6. 和其他文件怎么配合

| 方向 | 文件 | 约定 |
| --- | --- | --- |
| 我依赖 | `game/art.py` | `make_character_frames(look_id)` 返回 `{方向: [3 帧]}`；`make_shadow(w, h)` |
| 我依赖 | `settings.py` | `PLAYER_SPEED`、`PLAYER_FEET_WIDTH/HEIGHT` |
| 我被创建 | `game/world.py:54-72` | 玩家和 NPC 的脚底坐标由格子中心算出 |
| 我被更新 | `game/world.py:193-201` | 对话打开时冻结玩家，但 NPC 仍转头 |
| 我调用地图 | `game/tilemap.py:610` | `rect_walkable(feet)` |
| 我被排序 | `game/world.py:269-273` | 按 `base_y` |
| 我被绘制 | `game/world.py:275-277` | `item.draw(screen, camera)` |
| 我服务 UI | `game/ui.py:603-610` | 缺少大立绘时，对话框回退头像取 `npc.frames["down"][0]` |

**坐标契约**：世界坐标、脚底中心、y 向下增大。`World` 创建角色时写的是：

```python
col * TILE + TILE / 2,      # 格子横向中心
row * TILE + TILE - 6,      # 格子底部往上 6 像素
```

也就是说角色脚底站在格子底边上方 6 像素，不是格子正中。这个 `-6` 看起来是为了让脚踩在格子内部、不压住下一格的边界线。

---

## 7. 怎么调试

| 想看什么 | 怎么做 |
| --- | --- |
| 碰撞盒长什么样 | 按 `F3`：绿色是玩家脚，黄色是 NPC 脚，红色是不可走物件（`world.py:372-392`） |
| 为什么过不去 | 在 `_can_stand` 里打印 `feet` 和 `town_map.rect_walkable(feet)` |
| 动画卡住 | 打印 `moving / anim_time / frame`；重点看早退分支有没有调 `update_animation` |
| 斜走是不是变快 | 沿直线走 3 秒，量像素距离，应该约 `165×3=495`，不是 700 |
| 排序对不对 | 走到 NPC 上方/下方，看谁遮住谁；`base_y` 大的应该在前 |
| 脚有没有浮空 | 截图放大看鞋底和影子底边是否对齐（都应在 `screen_y+2`） |

一个很方便的临时日志：

```python
# Player.update 末尾
print(f"pos=({self.x:.1f},{self.y:.1f}) dir={self.direction} "
      f"frame={self.frame} moving={self.moving}")
```

只在按键状态变化时打印，否则会刷屏。

---

## 8. 动手改一改

### 练习 1（简单）：缓存影子

`Actor.draw` 每帧都调 `make_shadow(28, 10)`。把它挪到 `__init__` 里：

```python
# Actor.__init__ 末尾
self.shadow = make_shadow(28, 10)

# draw 里
target.blit(self.shadow, (screen_x - 14, screen_y - 8))
```

改完画面应该完全一样，但每帧少创建 5 个 Surface。可以用 `pygame.time.get_ticks()` 或任务管理器粗略对比 CPU。思考：为什么 `make_shadow` 不加 `lru_cache` 也能解决？（因为尺寸固定，一个实例一份就够。）

### 练习 2（中等）：加 Shift 疾跑

在 `Player.update` 里读 Shift，速度乘 1.6：

```python
sprinting = keys[pygame.K_LSHIFT] or keys[pygame.K_RSHIFT]
speed = self.speed * (1.6 if sprinting else 1.0)
step_x = dx * speed * dt
step_y = dy * speed * dt
```

跑起来后你会发现：腿的倒腾频率没变，角色却"滑"得更快。为什么？因为 `update_animation` 只看 `anim_time`，不知道速度。试着让动画也跟着加速：

```python
self.anim_time += dt * (speed / self.speed)   # 需要把 speed 传给动画函数
```

或者更简单：疾跑时临时把 `WALK_FRAME_TIME` 乘 0.7。思考哪种做法在"速度随时变化"时更自然。

### 练习 3（进阶）：给高速移动加子步

现在"不会穿墙"依赖 `speed * dt < 脚宽`。如果速度调到 1000，单帧 16.7 像素，可能一帧跨过 20 像素的墙。把一次移动拆成若干小步：

```python
def _move_axis(self, dx, dy, town_map, npcs) -> None:
    distance = math.hypot(dx, dy)
    steps = max(1, int(distance / 4) + 1)      # 每步最多约 4 像素
    sx, sy = dx / steps, dy / steps
    for _ in range(steps):
        if not self._can_stand(self.x + sx, self.y + sy, town_map, npcs):
            break
        self.x += sx
        self.y += sy

# update 里用两次 _move_axis 代替两次 _can_stand
```

先只改纵向，确认贴墙滑仍然正常；再把横向也换掉。注意：子步会让"斜向归一化"和"轴分离"的交互变复杂——先横后竖还是每步都横竖？两种都试，观察手感差异。

---

## 9. 自测题

**Q1.** 玩家 `x=320.0, y=480.0`，`feet_rect` 的四条边各是多少？

<details>
<summary>答案</summary>

`left=310`，`right=330`，`top=470`，`bottom=482`。即 `Rect(310, 470, 20, 12)`。底边比脚底点低 2 像素。

</details>

**Q2.** 为什么不直接用 32×48 的精灵矩形做碰撞？

<details>
<summary>答案</summary>

因为头肩会碰到树枝、门框，导致"看着能过却过不去"；上下相邻的角色也会隔空相撞。只让脚参与碰撞，上半身可以自由叠在物件前后，视觉更自然。

</details>

**Q3.** 同时按右和下，不归一化的话速度是多少倍？归一化后 `dx/dy` 各是多少？

<details>
<summary>答案</summary>

不归一化 `(1,1)` 长度是 `√2≈1.414`，快 41%。归一化后各是 `1/√2≈0.707`，合速度回到 1 倍。

</details>

**Q4.** 先横后竖的碰撞，为什么能"贴墙滑"？如果先竖后横会怎样？

<details>
<summary>答案</summary>

横向被墙拒绝时，纵向仍然单独尝试，所以角色能沿墙上下移动。先竖后横只是交换优先级：贴水平墙时能左右滑，贴垂直墙时结果类似；差异主要体现在拐角和斜向输入时"先被哪面墙挡住"。

</details>

**Q5.** NPC 不移动，为什么每帧还要 `update_animation(dt)`？

<details>
<summary>答案</summary>

为了在"刚停下"或"刚走远"时把 `moving` 置为 False、`frame` 归零。NPC 的 `moving` 永远是 False，所以这个调用实际上只是保证站立帧；如果以后给 NPC 加走路，这套逻辑可以直接复用。

</details>

---

## 10. 一页速查

```text
坐标：x, y = 脚底中心；y 向下增大

碰撞盒 feet_rect：
  20×12
  left = x-10, right = x+10
  top  = y-10, bottom = y+2

精灵绘制：
  影子 28×10  → (screen_x-14, screen_y-8)
  精灵 32×48  → (screen_x-16, screen_y-46)
  两者底边都在 screen_y+2
  名字锚点    → (screen_x, screen_y-54)

动画：
  WALK_FRAME_TIME = 0.14
  moving: frame = 1 + int(anim_time/0.14) % 2   → 1,2,1,2...
  stop:   frame = 0, anim_time = 0

移动（Player.update）：
  读 WASD/方向键 → moving
  归一化 (dx,dy) → 斜向不加速
  朝向优先水平
  先横后竖，各自 _can_stand
    ├─ map.rect_walkable(feet)
    └─ 不与任何 npc.feet_rect 相交

排序：base_y = y，小的先画

记住：
  别直接改 x/y 绕过碰撞
  别写固定像素/帧
  改脚尺寸要重测门、桥、码头
```

上一篇：[`09-game-camera.md`](09-game-camera.md)——镜头怎么跟随。
下一篇：[`11-game-ui.md`](11-game-ui.md)——HUD、对话框和打字机。
