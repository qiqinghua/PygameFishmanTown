# `game/art.py`：所有像素画都是代码画出来的

> 文件位置：`game/art.py` · 701 行 · 难度：★★★★☆
>
> 前置阅读：[01-main.md](01-main.md)（知道一帧是怎么画出来的）、[02-settings.md](02-settings.md)（`TILE`、颜色、`load_font`）、[04-data.md](04-data.md)（角色 id）。
>
> 读完后你应该能回答：
> - 这个项目为什么一张 png 都没有，却能看到完整的小镇？
> - 为什么同一个 `Surface` 不能直接在上面继续画？
> - 侧面走路和正面走路的腿，为什么不能用同一套算法？
> - 想给玩家换一件红衣服，最少改哪几行？
> - 一棵树、一栋房子怎样只靠一张预渲染贴图就显得有厚度？

---

## 0. 一句话定位

**`game/art.py` 是一个"像素画工厂"：它不读图片，只用矩形、圆、多边形和文字，在内存里现画角色、树、栅栏、石头、建筑、船、画架和木箱，然后把画好的 `Surface` 交给 `sprites.py` 和 `tilemap.py` 去摆。**

删掉它，游戏不会报"资源缺失"，而是所有角色、地图物件、建筑直接消失——因为这些东西从来没有对应的图片文件。

---

## 1. 它在整个游戏里的位置

```
settings.py
  ├─ TILE / 颜色常量 ───────────────┐
  └─ load_font() ──────────────────┤
                                   ▼
data.py ── 角色 id ───────────► game/art.py
  chen_haisheng                   │
  lin_xiaoman                     │  make_character_frames(id)
  amu                             │  make_tree / make_fence / make_rock
  su_yao                          │  make_building / make_boat / make_easel / make_crate
                                  ▼
game/sprites.py ◄────────── 角色的 12 张 32×48 图
  Actor.frames                    │
  Actor.draw() ── blit ───────────┤
                                  ▼
game/tilemap.py ◄────────── 建筑/树/船/石头的 Surface
  Drawable.surface                │
  ground_surface（地形另有画法）  │
                                  ▼
game/world.py
  按 base_y 排序 → 逐个 blit 到 screen
```

`art.py` 只负责"长什么样"，不负责"放在哪"和"谁挡住谁"。位置、碰撞、排序分别在 `tilemap.py`、`sprites.py`、`world.py` 里。**这条边界很重要：画图函数不应该知道地图坐标。**

其中 `make_tree_stack()` / `make_building_stack()` 会把 2D 轮廓交给 `game/sprite_stack.py`，挤出多层剪影并合成**一张**更大的贴图；返回给 `tilemap.py` 的仍然只是普通 `Surface` 和放置偏移，运行时的 `blit` 与 `base_y` 排序规则不变（细节见 18 篇）。

---

## 2. 读之前必须懂的 7 个概念

### 2.1 Surface、`SRCALPHA` 和 blit

`pygame.Surface` 就是一块内存里的画布。`screen.blit(image, (x, y))` 是把 `image` 盖到 `screen` 的 `(x, y)` 位置。

普通 `Surface` 没有透明概念，透明区域会变成黑色。`pygame.Surface((w, h), pygame.SRCALPHA)` 会给每个像素额外存一个 alpha 值，这样 `blit` 时透明的地方才是真的透明。

这就是 `make_shadow()` 里那句注释的意思：

> 如果没有 `SRCALPHA`，影子会是一个黑方块。

同理，角色图的四角、树的空隙、建筑阴影的外缘，都依赖 `SRCALPHA`。

### 2.2 像素画的"逻辑像素"

角色先画在 **16×24** 的小画布上，再整体放大到 **32×48**。代码里所有坐标（`x=4, y=11`）都是这块小画布的坐标，不是屏幕坐标。

这样做的好处：

- 一个"像素"在代码里就是一个整数，容易手算；
- 放大 2 倍后仍然是硬边缘，不会因为小数坐标变糊；
- 想改角色比例，只改小图，不用重新算所有坐标。

### 2.3 最近邻放大 vs 平滑放大

`pygame.transform.scale(small, (32, 48))` 是快速缩放，做的是像素复制/最近邻采样；`pygame.transform.smoothscale()` 才是双线性插值。

像素风要的是前者：**每个原始像素变成一个 2×2 的方块，边缘保持硬。** 如果用 `smoothscale`，脸和衣服会出现半透明过渡色，看起来像糊了一层雾。

### 2.4 调色板与明暗

每个角色不是"想用什么颜色就用什么颜色"，而是一套 8 个键的调色板：

```python
"skin" / "hair" / "shirt" / "shirt_dark" / "pants" / "shoes" / "accent" / "hat"
```

再加一个 `"accessory"` 决定帽子类型。`_darken()` 和 `_lighten()` 不引入新色相，只在原色上加减同一个数，所以阴影和亮面仍然属于同一套颜色。

**有限调色板是像素风的第一条纪律**：颜色一多，画面就会变成"低分辨率写实画"，反而不像像素。

### 2.5 `lru_cache` 缓存的是"对象"，不是"结果的味道"

```python
@lru_cache(maxsize=32)
def make_character_frames(look_name: str) -> dict[str, list[pygame.Surface]]:
    ...
```

同一个 `look_name` 第二次调用时，函数体根本不会执行，直接返回上次那个 `dict`。这很快，但也意味着：**你拿到的是共享的可变对象。** 往返回的 `Surface` 上再画一笔，所有引用它的角色都会跟着变。

这一点后面会反复出现，是这一篇最重要的坑。

### 2.6 pygame 的 y 轴向下，后画的盖住先画的

`pygame.draw.rect(surface, color, (x, y, w, h))` 的 `y` 是矩形顶边，不是底边。角色坐标分区（`y=2..5` 帽子、`5..11` 脸……）都是"从上往下"数的。

同一张 `Surface` 上没有 z 轴：**谁后画，谁盖住谁。** 所以 `_draw_character()` 里每一层的顺序不是随便排的。

### 2.7 Sprite Stack：把同一轮廓叠成厚度

Sprite Stack 的思路只有三步：

1. 原图作为第 0 层，保留门窗、招牌、树冠高光等全部正面细节；
2. 按原图的 alpha 轮廓生成若干纯色剪影，越靠后越暗；
3. 每层向右上偏移相同步长，按"最远层先画、第 0 层最后画"合成到一张更大的透明画布上。

画布**只向右、向上扩张**，原图左缘和底边保持不动。所以合成图虽然比原图高，只要放置时把 `y` 提前同样多，底边和 `base_y` 就完全不变。这对现成的 y 排序和碰撞体系是零侵入的：堆叠是"造贴图"阶段的一次性成本，不是每帧成本。

---

## 3. 代码地图

| 行号 | 内容 | 一句话 |
| --- | --- | --- |
| 1–23 | 模块 docstring | 为什么不用 png、像素风四要点、本文件提供什么（含堆叠版） |
| 25–49 | imports | `lru_cache`、`pygame`、`game.sprite_stack`、`settings` 里的颜色和字体 |
| 51–65 | Sprite Stack 参数 | 树 10 层 / 房子 9 层，以及各自的放置偏移 |
| 74–84 | `PLAYER_LOOK` | 玩家的一套颜色 + `accessory="cap"` |
| 86–131 | `NPC_LOOKS` | 四位居民的颜色，键是 `data.py` 的 id |
| 139–142 | `_rect()` | `pygame.draw.rect` 的简写 |
| 145–150 | `_darken()` / `_lighten()` | 每个通道加减同一个数 |
| 153–161 | `make_shadow()` | 半透明椭圆影子 |
| 169–308 | `_draw_character()` | 画 16×24 小人，是全文核心 |
| 204–226 | 侧视腿 | 近腿亮、远腿暗，frame 1/2 反相 |
| 227–247 | 正视/背视腿 | 两条腿左右分开 + 一高一低 |
| 249–266 | 身体和手臂 | 身体、下摆、衣扣；侧视只留一条可见手臂 |
| 268–291 | 头和帽子 | 四种 `accessory` 的分支 |
| 293–306 | 五官 | down/up/left 三种画法，right 靠镜像 |
| 311–337 | `make_character_frames()` | 四方向 × 三帧，放大并镜像 |
| 345–367 | `make_tree()` | 64×80，四种偏移变体 |
| 370–390 | `make_tree_stack()` | 树的 Sprite Stack 包装，输出 82×98 |
| 393–417 | `make_fence()` | 横排/竖排两种画法 |
| 420–435 | `make_rock()` | 32×24，多边形 + 高光 |
| 443–460 | `_draw_sign()` | 中文招牌，字号 12 |
| 463–590 | `make_building()` | house / stall / shed / studio 四种 |
| 593–623 | `make_building_stack()` | 建筑的 Sprite Stack 包装，输出 width+16 × height+16 |
| 626–672 | `make_boat()` | 船身、桅杆、两面帆、名字 |
| 675–689 | `make_easel()` | 40×56 的画架 |
| 692–701 | `make_crate()` | 28×24 的鱼箱/木箱，两种颜色 |

---

## 4. 逐段讲解

### 4.1 第 1–23 行：为什么不用 png

模块开头把理由写得很直白：

```python
"""像素美术：所有图形都用 pygame 现画，不依赖外部图片。

为什么不用 png？
- 这个项目是学习用的，png 一多你就不知道每个像素从哪来；
- 代码画的图可以随时改颜色、改尺寸，不用打开画图软件；
- 没有素材版权问题。
"""
```

这不是"为了炫技"，而是一个教学取舍：

| 用 png | 用代码画 |
| --- | --- |
| 美术质量上限高，但需要画图软件 | 质量上限低，但每一笔都能读 |
| 改颜色要重新导出 | 改一个 RGB 元组即可 |
| 有版权/来源问题 | 没有 |
| 加载、缩放、透明都要额外处理 | `Surface` 直接生成，尺寸可控 |

紧接着的四条"像素风关键"是整篇的判据：

1. **有限调色板**：每个角色 5~7 种颜色，不追求真实光照；
2. **边缘硬**：不用抗锯齿，不用半透明渐变；
3. **先小图再最近邻放大**：16×24 → 32×48；
4. **分层而不是渐变**：阴影就是一块更暗的颜色，高光就是一块更亮的颜色。

你在后面的代码里会不断看到这四条被具体执行。

### 4.2 第 74–131 行：两套调色板，键名就是契约

`PLAYER_LOOK` 是一个普通 `dict`：

```python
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
```

`NPC_LOOKS` 是"id → 调色板"的字典：

```python
NPC_LOOKS = {
    "chen_haisheng": {... "accessory": "straw"},
    "lin_xiaoman":   {... "accessory": "scarf"},
    "amu":           {... "accessory": "cap"},
    "su_yao":        {... "accessory": "beret"},
}
```

**键必须和 `data.py` 里的 `Character.id` 完全一致。** `world.py` 用 `character.id` 去查角色、查建筑、创建 NPC；`sprites.Actor` 又把同一个 id 传给 `make_character_frames()`。任何一处拼错，角色不会报错，只会悄悄变成玩家的样子——因为 `make_character_frames()` 用的是：

```python
palette = NPC_LOOKS.get(look_name, PLAYER_LOOK)
```

这是一个"宽容的兜底"，也是一个安静的 bug 来源。后面第 7 节会讲怎么发现它。

`accessory` 目前有四种，绘制分支在 `_draw_character()` 的 271–291 行：

| 值 | 谁在用 | 画法 |
| --- | --- | --- |
| `"cap"` | 玩家、阿木 | 头发 + 深色帽体 + 亮色帽檐 |
| `"straw"` | 陈海生 | 头发 + 高帽体 + 更宽的浅色帽檐 |
| `"scarf"` | 林小满 | 头发 + 帽体 + 脖子上的头巾 + 垂下一角 |
| `"beret"` | 苏遥 | 头发 + 贝雷帽 + 顶部高光 + 右侧小帽舌 |
| 其他 | 兜底 | 只画头发 |

注意：`else` 分支不是"无帽子"，而是"只画头发"。所以新增角色时如果忘了写 `accessory`，得到的是一个没有帽子的普通人，不会崩。

### 4.3 第 139–161 行：四个小工具和影子

```python
def _rect(surface, color, x, y, w, h):
    pygame.draw.rect(surface, color, (x, y, w, h))
```

像素画 90% 是矩形，包一层 `_rect` 可以少写很多 `pygame.draw.`。参数顺序是 `x, y, w, h`，和 pygame 的 `(x, y, w, h)` 一致，但比传元组短。

```python
def _darken(color, amount=24):
    return tuple(max(0, channel - amount) for channel in color[:3])

def _lighten(color, amount=24):
    return tuple(min(255, channel + amount) for channel in color[:3])
```

两个细节：

- 只取 `color[:3]`，所以传入带 alpha 的四元组也能用，返回的是三元组；
- `max(0, ...)` / `min(255, ...)` 防止越界。Python 的 `pygame.Color` 有时允许越界，但画面表现不可靠，这里主动夹住。

`make_shadow()`：

```python
surface = pygame.Surface((width, height), pygame.SRCALPHA)
pygame.draw.ellipse(surface, COLOR_SHADOW, (0, 0, width, height))
```

`COLOR_SHADOW` 在 `settings.py:91` 是 `(26, 34, 30, 90)`——第四个值就是 alpha。**如果没有 `SRCALPHA`，这个 alpha 会被忽略，椭圆会变成不透明的黑绿色方块。** 影子是叠在地面上的，必须让地面透出来。

`sprites.Actor.draw()` 里固定用 `make_shadow(28, 10)`，比角色脚宽一点，位置在 `(screen_x - 14, screen_y - 8)`。影子不参与碰撞，也不参与 y 排序，它总是先于角色画。

### 4.4 第 169–308 行：一个小人的坐标分区

`_draw_character(palette, direction, frame)` 返回一张 **16×24、带 alpha** 的小人图。它的 docstring 就是坐标表：

```text
y=2..5    帽子/头发
y=5..11   脸
y=11..18  身体
y=18..24  腿和鞋
```

横向大致是：

```text
x=2..3    左手臂（正视）
x=4..11   躯干（宽 8）
x=5..10   头（宽 6）
x=12..13  右手臂（正视）
```

这些数字不是"大概"，是手算出来的：躯干 `_rect(..., 4, 11, 8, 8)`，头 `_rect(..., 5, 5, 6, 7)`，两条腿分别从 `x=4` 和 `x=10` 开始（正视站立时）。

**绘制顺序**在 243–306 行，必须记住：

```text
腿 → 身体 → 手臂 → 头 → 头发/帽子 → 五官
```

为什么是这个顺序？因为 pygame 没有 z 缓冲，后画的像素直接覆盖先画的：

| 顺序 | 如果反过来会怎样 |
| --- | --- |
| 先腿，后身体 | 身体盖住裤腰，腿看起来是从衣服下摆长出来的；反过来裤腰会盖住衣服下摆 |
| 先身体，后手臂 | 袖子压在躯干边缘，手臂像是从身体前面伸出来；反过来手臂会被躯干吞掉 |
| 先手臂，后头 | 头的下缘盖住肩膀，脖子不会露出空隙；反过来头会被肩膀顶住 |
| 先头，后头发/帽子 | 帽子压在额头上；反过来头发会被脸盖住 |
| 最后画五官 | 眼睛、嘴不会被头发或帽檐盖掉；`up` 朝向除外，它故意用头发盖住整张脸 |

这就是"分层而不是渐变"的具体含义：**每一层是一个纯色块，靠覆盖关系造出前后。**

### 4.5 第 199–247 行：侧面走路为什么不能照搬正面

先看正面/背面（`direction` 不是 left/right）：

```python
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
```

站立时两腿在 `x=4` 和 `x=10`，相隔 6 像素；迈步时一高一低，并且左右再分开到 `3/11` 或收拢到 `5/9`。正面看，这就是"两条腿在身体两侧交替"。

侧面则完全换成另一套：

```python
if frame == 1:
    front_leg_x, front_leg_y = 4, 22
    back_leg_x, back_leg_y = 9, 21
elif frame == 2:
    front_leg_x, front_leg_y = 9, 21
    back_leg_x, back_leg_y = 4, 22
else:
    front_leg_x, front_leg_y = 6, 22
    back_leg_x, back_leg_y = 8, 22
```

三个关键点：

1. **前后错开，而不是左右大幅分开。** 侧面看人走路，两条腿主要是在前后方向平移；如果照搬正面的 `x=3/11`，在侧脸下会读成"劈叉"。
2. **近腿亮、远腿暗。** `back_pants = _darken(pants, 18)`、`back_shoes = _darken(shoes, 18)`。远腿先画，近腿后画，近腿自然盖住远腿。
3. **frame 1 和 frame 2 是反相的。** frame 1 近腿在前（`x=4, y=22`），远腿在后（`x=9, y=21`）；frame 2 正好交换。

第 3 点还有一个更隐蔽的原因：**如果两条腿同色，frame 1 和 frame 2 的像素集合其实是一样的**——只是哪条腿被后画。后画的近腿会盖住远腿，同色时两帧看起来完全相同，走路动画就"卡住"了。所以深浅色不是为了好看，是为了让"哪条腿在前"能被眼睛读出来。

侧视的脚还有一个细节：近腿 `front_leg_y=22`，远腿 `back_leg_y=21`，相差 1 像素；站立时两脚在 `x=6/8` 靠拢。这个 1 像素的差就是"抬脚"的全部预算。

**右向不单独画。** `_draw_character()` 一开始就写：

```python
if direction == "right":
    direction = "left"
```

然后 `make_character_frames()` 里再用 `pygame.transform.flip(large, True, False)` 把左向水平镜像成右向。这是双保险：

- 第一层：防止有人直接调用 `_draw_character(..., "right", ...)`，结果画出一张"朝左的右向图"；
- 第二层：正常流程里只画左向，再由 `make_character_frames()` 翻一次。

如果两层都翻，就会翻两次，右向又变回左向——这是第 7 节的坑之一。

### 4.6 第 254–266 行：侧视只保留一条可见手臂

正面/背面画两条手臂：

```python
_rect(surface, shirt_dark, 2, 12 + arm_offset, 2, 4)
_rect(surface, shirt_dark, 12, 12 - arm_offset, 2, 4)
_rect(surface, skin, 2, 16 + arm_offset, 2, 2)
_rect(surface, skin, 12, 16 - arm_offset, 2, 2)
```

左右各一条，`arm_offset` 让它们前后摆：frame 1 时 `+1`，frame 2 时 `-1`。

侧面则只画"靠近镜头"的那一条：

```python
_rect(surface, _darken(shirt, 18), 5, 12 - arm_offset, 1, 4)  # 远臂只留一道暗边
_rect(surface, shirt_dark, 7, 12 + arm_offset, 2, 4)          # 近臂
_rect(surface, skin, 7, 16 + arm_offset, 2, 2)                # 近手
```

这是一个明确的取舍：**16 像素宽的脸，如果左右各伸一只手，侧脸会被手臂切成两半，朝向就白画了。** 所以远臂只保留一条 1 像素的暗边，暗示"后面还有一只手"，但不抢视线。

这也解释了为什么侧视的 `arm_offset` 只影响 y：前后摆动在侧面看是上下/前后的一点点位移，不需要像正面那样左右甩。

### 4.7 第 268–306 行：四种朝向靠"省略哪些像素"来区分

头和帽子先画：

```python
_rect(surface, skin, 5, 5, 6, 7)   # 脸
```

然后按 `accessory` 画头发/帽子（271–291 行），最后画五官（293–306 行）。

四种朝向的差异全部在"五官"这一段：

| 朝向 | 画了什么 | 没画什么 | 读者看到的 |
| --- | --- | --- | --- |
| `down` | 两只眼睛 `(6,7)`、`(9,7)`，嘴 `(7,10)` | — | 正脸 |
| `up` | 一块头发 `(5,6,6,5)` 盖住整张脸 | 眼睛、嘴、鼻 | 后脑勺 |
| `left` | 一只眼睛 `(6,7)`、鼻尖 `(4,8)`、下巴阴影、后脑头发 `(9,5,3,4)` | 另一只眼、嘴 | 侧脸 |
| `right` | 不单独画，镜像 `left` | — | 侧脸朝右 |

`up` 的实现最干脆：它不画新的"后脑勺模型"，而是把原来脸的位置用头发盖掉。`left` 也不画"侧面头骨"，只是在正脸的基础上：

- 删掉右眼；
- 在左缘加一个突出去 1 像素的鼻尖 `(4, 8, 1, 2)`；
- 在下巴加一条暗线；
- 在右后侧补一块头发。

为什么用"省略"而不是"建模"？因为这块画布只有 16×24，脸只有 6×7。你没有足够的像素去画透视、颧骨、耳朵；**朝向只能靠"哪些特征存在/消失"来读。** 这也让代码非常短：三个 `if` 分支就够了。

### 4.8 第 311–337 行：放大、镜像和缓存

```python
@lru_cache(maxsize=32)
def make_character_frames(look_name: str) -> dict[str, list[pygame.Surface]]:
    if look_name == "player":
        palette = PLAYER_LOOK
    else:
        palette = NPC_LOOKS.get(look_name, PLAYER_LOOK)

    frames: dict[str, list[pygame.Surface]] = {}
    for direction in ("down", "up", "left", "right"):
        directional: list[pygame.Surface] = []
        for frame in range(3):
            draw_direction = "left" if direction == "right" else direction
            small = _draw_character(palette, draw_direction, frame)
            large = pygame.transform.scale(small, (32, 48))
            if direction == "right":
                large = pygame.transform.flip(large, True, False)
            directional.append(large)
        frames[direction] = directional
    return frames
```

逐点拆：

1. **`lru_cache(maxsize=32)` 是必要的。** 每个 look 要画 4×3=12 张小图再放大；玩家 + 4 位 NPC 一共 5 个 look。缓存后每个 look 只画一次，`Actor.__init__` 里反复调用也只是查字典。没有缓存，每次创建角色都要重画 12 张，启动会明显变慢，而且同一角色会拿到不同的 `Surface`，白白浪费内存。`Actor.draw()` 每帧只查 `self.frames`，不会重新调用画图函数——所以“每帧别重画”这条，靠的是“构造函数 + 缓存 + draw 只 blit”三者配合。
2. **`look_name` 是缓存键。** 这也意味着：调色板内容改了，缓存不会自动失效，因为键没变。第 7 节会讲。
3. **`16×24 → scale(32, 48)`。** 正好 2 倍，每个逻辑像素变成 2×2 的方块，边缘保持硬。
4. **只翻 `right`。** `left` 是原始画法，`up/down` 本身左右对称，不需要翻。`flip(large, True, False)` 的第一个 `True` 是水平翻转，第二个 `False` 是垂直不翻。
5. **返回结构是 `{方向: [站立, 迈左脚, 迈右脚]}`。** `sprites.Actor.draw()` 用 `self.frames[self.direction][self.frame]` 取图，`frame` 由 `update_animation()` 在 0/1/2 之间循环。

`maxsize=32` 足够容纳 5 个 look；如果以后加很多 NPC，可以调大，或者干脆不设上限（角色数量是有限的）。

### 4.9 第 345–367、393–435 行：树、栅栏、石头

**树**（`make_tree`）：

```python
surface = pygame.Surface((64, 80), pygame.SRCALPHA)
offsets = ((0, 0), (3, -2), (-3, 2), (0, 3))
dx, dy = offsets[variant % len(offsets)]
```

- `variant` 只有 4 种偏移，`% 4` 防止越界；
- 树干画两次：`COLOR_TRUNK` 打底，右侧 `_darken(..., 24)` 画暗面；
- 树冠用 5 个圆叠出来：1 个深色大圆打底 → 2 个中间色圆 → 2 个亮色圆；
- 最后 6 个 `3×3` 的亮色方块做"点簇高光"。

注意 `64×80` 的树，树干在 `x=29..35`、`y=52..77`，树冠圆心在 `y=22..34`。**底部对齐**：`tilemap._add_tree()` 把普通树放在 `y = row*TILE - 48`，让树的底边正好落在格子底边附近；堆叠版（370–390 行的 `make_tree_stack`）的合成图是 `82×98`，放置时再叠加 `TREE_STACK_SHIFT = (0, -18)`（08 篇 4.8）。树的上半部分会伸到上面几格，这是故意的——树冠要盖住后面的东西。

**栅栏**（`make_fence`）：

```python
if horizontal:
    # 两根立柱 + 两条横杆
else:
    # 两根竖柱 + 两条短横杆
```

横排和竖排不是简单旋转。横排是"立柱 + 长横杆"，竖排是"长竖杆 + 短横杆"，因为旋转 90° 后，原本的立柱会变成横杆，看起来像梯子。`tilemap._add_fence_drawable()` 会根据左右有没有 `FENCE` 来选横/竖，细节在 08 篇。

**石头**（`make_rock`）：

```python
_rect(surface, _darken(COLOR_ROCK, 36), 4, 14, 24, 8)   # 底部暗面
pygame.draw.polygon(surface, COLOR_ROCK, [...])          # 主体
pygame.draw.polygon(surface, COLOR_ROCK_LIGHT, [...])    # 左上高光
```

石头的碰撞矩形比图小（`tilemap.py:468` 是 `24×16`，图是 `32×24`），这是故意的：脚可以稍微压到石头边缘，走起来不会"隔空卡住"。

### 4.10 第 51–65、370–390、593–623 行：Sprite Stack 包装

这一节是原型接入 `art.py` 的部分：不改原来的 `make_tree()` / `make_building()`，只在它们外面再包一层。

**参数**（51–65 行）：

```python
TREE_STACK_DEPTH = 10
BUILDING_STACK_DEPTH = 9
TREE_STACK_SHIFT = stack_placement_shift(TREE_STACK_DEPTH, DEFAULT_STACK_STEP)
BUILDING_STACK_SHIFT = stack_placement_shift(BUILDING_STACK_DEPTH, DEFAULT_STACK_STEP)
```

`DEFAULT_STACK_STEP` 是 `(2, 2)`，来自 `game/sprite_stack.py`。代入公式：

| 物件 | 原尺寸 | 层数 | 合成后尺寸 | 放置偏移 |
| --- | --- | ---: | --- | --- |
| 树 | 64×80 | 10（1 原图 + 9 剪影） | 82×98 | `(0, -18)` |
| 海生船屋 | 160×96 | 9（1 原图 + 8 剪影） | 176×112 | `(0, -16)` |

注意 `TREE_STACK_SHIFT` 是**在模块导入时**算好的常量；它只取决于层数和步长，不需要等贴图画出来。`tilemap.py` 直接 import 这两个常量（见 08 篇 4.8 的树放置）。

**树的包装**（370–390 行）：

```python
@lru_cache(maxsize=8)
def make_tree_stack(variant: int = 0) -> pygame.Surface:
    return extrude_stack(
        make_tree(variant),
        depth=TREE_STACK_DEPTH,
        near_shade=0.82,
        far_shade=0.46,
    )
```

- 第 0 层就是 `make_tree(variant)` 的原图，没有重画；
- `extrude_stack()` 自动取平均色生成剪影，越靠后越暗（0.82 → 0.46）；
- 返回一张 `SRCALPHA` 合成图，调用方只看到"一张更大的图"。

**建筑的包装**（593–623 行）：

```python
@lru_cache(maxsize=8)
def make_building_stack(name, width, height, kind, roof_color=(150, 74, 62)):
    return extrude_stack(
        make_building(name, width, height, kind, roof_color),
        depth=BUILDING_STACK_DEPTH,
        near_shade=0.80,
        far_shade=0.46,
    )
```

它的参数和 `make_building()` 完全一致，所以 `Building.ensure_surface()` 才能只用一个布尔开关选择工厂函数（08 篇 4.3）。

**为什么要 `lru_cache`？** 合成一张图要 blit 约 10 次。没有缓存时，每次构造树/房子都会重新合成；有了缓存，同一种 `variant` 或同一栋楼只合成一次。主循环里 `Drawable.draw()` 仍然只做一次 `target.blit()`，所以这是**启动成本**而不是**每帧成本**。

**局限**：剪影只取整张图的平均色。它能让右侧和顶部出现一层暗面、产生体积感，但不会把木纹/瓦片真的延伸到侧面；它也不是 3D 模型，不能旋转视角。要更真实，需要为每层手绘不同纹理，或从体素数据切层。原理和完整 API 在 18 篇。

### 4.11 第 443–590 行：四种建筑和中文招牌

`_draw_sign()` 负责所有建筑门口的小木牌：

```python
font = load_font(12)
label = font.render(text, True, (244, 226, 188))
board_width = max(width, label.get_width() + 8)
board = pygame.Surface((board_width, 18), pygame.SRCALPHA)
board.fill((92, 62, 40))
pygame.draw.rect(board, (196, 158, 104), (0, 0, board_width, 18), 1)
board.blit(label, ((board_width - label.get_width()) // 2, 3))
surface.blit(board, (x - (board_width - width) // 2, y))
```

- 字体走 `settings.load_font(12)`，所以中文能显示，不依赖 pygame 默认字体；
- 牌子宽度至少是传入的 `width`，文字更长时向两边扩；
- `x` 被当作"中心偏左"的基准，牌子变宽时用 `(board_width - width) // 2` 往左挪，保持视觉居中；
- 这层 `board` 自己也是 `SRCALPHA`，外框和文字之外的区域透明。

`make_building(name, width, height, kind, roof_color=(150, 74, 62))` 先建一张 `width×height` 的透明画布，再画底部阴影：

```python
pygame.draw.ellipse(
    surface,
    (28, 34, 30, 70),
    (max(0, width // 2 - width // 3), height - 14, width * 2 // 3, 16),
)
```

阴影先画，后面的墙体和门会盖住大部分，只在底部留一圈"踩在地上"的暗边。`height-14` 让它贴着底边，宽度是建筑宽度的 2/3。

然后按 `kind` 分四支：

| kind | 构成 | 行号 |
| --- | --- | --- |
| `"stall"` | 四根柱子、柜台、红白条纹雨棚（7 条）、柜台上的鱼、招牌 | 484–510 |
| `"shed"` | 木板墙（每 8 像素一条横线）、三角屋顶、大门、窗、挂着的工具、招牌 | 512–536 |
| `"studio"` | 奶油墙、蓝屋顶、十字大窗、门、招牌 | 538–561 |
| 默认 `"house"` | 木墙横线、三角屋顶、烟囱、两扇窗、门和门把手、招牌 | 563–590 |

几个值得注意的细节：

- **`width/height` 由 `tilemap.py` 传入**，不是写死的。`Building.ensure_surface()` 用 `rect.width/height`（格子数 × `TILE`）调用它，所以鱼摊是 `4×2` 格（128×64），其他三栋是 `5×3` 格（160×96），同一套画法能自适应。
- **`roof_color` 只被 house 和 shed 使用。** studio 分支里屋顶颜色是硬编码的 `(72,102,132)` / `(100,136,166)`，所以 `tilemap.py` 给画室传的 `(78,108,140)` 实际上没有生效。这是一个"参数存在但被忽略"的小问题，改颜色时要知道。
- **未知 `kind` 会落到默认 house**，不会报错。拼错 `"studoi"` 会得到一栋船屋，而不是异常。
- 鱼摊的雨棚用 7 条梯形 `polygon` 拼出来，条纹宽度 `max(10, width // 7)`，所以窄建筑也不会把条纹挤成 1 像素。

### 4.12 第 626–701 行：船、画架、木箱

**船**（`make_boat`）：

- 船身是两层梯形：外层 `_darken(hull_color, 30)`，内层 `hull_color`，底部窄、顶部宽；
- 船沿一条亮色 `(196, 156, 94)`；
- 船中间一块深色 `(width//2 - 8, height - 18, 16, 9)`，像船舱/座位；
- 桅杆从 `y=8` 到 `height-24`；
- 两面帆：右侧亮色 `sail_color`，左侧 `_darken(sail_color, 26)`，用两个三角形 `polygon`；
- 顶部一面小红旗 `(190, 80, 70)`；
- 最后用 `load_font(11)` 把船名写在 `height-18`，正好落在船身内。

船名是中文，所以同样依赖 `load_font`。`tilemap` 传入 `width/height`（3×2 格 = 96×64），名字长度不同时，`label.get_width() // 2` 保证居中。

**画架**（`make_easel`）是固定 `40×56`：

- 一条竖腿 + 两条斜腿（`pygame.draw.line`）；
- 画布木框 `(86,64,46)` + 米白画布；
- 画布里三块颜色代表海、太阳、云。

它没有参数，因为地图上只有一个，尺寸固定最省事。

**木箱**（`make_crate`）是 `28×24`，`variant` 只影响底色：

```python
base = (146, 108, 66) if variant % 2 == 0 else (120, 92, 62)
```

然后画深色外框、浅色内板、一条横缝、左上高光。鱼摊旁的三个箱子和修船棚门口的箱子都用它，`variant` 让相邻的箱子不完全一样。

---

## 5. 关键函数逐个拆

### `make_shadow(width: int, height: int) -> pygame.Surface`

- **输入**：影子的像素宽高。
- **输出**：带 `SRCALPHA` 的椭圆 `Surface`。
- **副作用**：无。每次调用新建一张小图。
- **边界**：`width/height` 为 0 时 pygame 会报错；本项目固定 `28×10`。
- **谁在用**：`sprites.Actor.draw()`，每个角色每帧都调用一次（小图，开销可接受；也可以缓存，但没必要）。

### `_draw_character(palette: dict, direction: str, frame: int) -> pygame.Surface`

- **输入**：
  - `palette`：至少包含 8 个键的调色板；
  - `direction`：`"down" / "up" / "left" / "right"`；
  - `frame`：`0` 站立、`1` / `2` 迈步。
- **输出**：16×24、`SRCALPHA` 的小人图。
- **副作用**：无（每次新建 `Surface`）。
- **边界**：
  - `direction="right"` 会被改写成 `"left"`，返回值是朝左的；
  - `frame` 不是 0/1/2 时，腿会走 `else`（站立），手臂的 `arm_offset` 会按 `frame == 0` 以外处理成 `-1`；不崩，但姿势可能怪；
  - `palette` 缺键会 `KeyError`，这是有意的（早失败）。
- **注意**：它是内部函数，正常只由 `make_character_frames()` 调用。直接调用时别忘了右向要自己翻转。

### `make_character_frames(look_name: str) -> dict[str, list[pygame.Surface]]`

- **输入**：`"player"` 或 `data.py` 里的角色 id。
- **输出**：`{"down": [f0,f1,f2], "up": [...], "left": [...], "right": [...]}`，每张 32×48。
- **副作用**：第一次调用会画 12 张小图；之后走 `lru_cache`，返回**同一个 dict**。
- **边界**：
  - 未知 id 不报错，回退到 `PLAYER_LOOK`；
  - 返回的对象是共享的，调用方不应该修改（包括在 `Surface` 上继续 `blit` / `fill`）。
- **谁在用**：`sprites.Actor.__init__`，玩家和 NPC 都走这里。

### `make_tree(variant: int = 0) -> pygame.Surface`

- **输入**：`variant`，实际只用 `% 4`。
- **输出**：64×80、`SRCALPHA` 的树。
- **副作用**：`lru_cache(maxsize=8)`，同 variant 返回同一张图。
- **边界**：负 variant 也能取模，得到 0..3 的偏移。
- **谁在用**：`tilemap._add_tree()`。

### `make_tree_stack(variant: int = 0) -> pygame.Surface`

- **输入**：`variant`，传给 `make_tree()`。
- **输出**：82×98、`SRCALPHA` 的合成图（64×80 的树 + 9 层剪影，每层偏 `(2, 2)`）。
- **副作用**：`lru_cache(maxsize=8)`；第一次调用会合成一次并缓存。
- **边界**：放置时必须加上 `TREE_STACK_SHIFT == (0, -18)`，否则底边会上移 18 像素。
- **谁在用**：`tilemap._add_tree()`，只对 `STACKED_TREE_TILES` 里的树。

### `make_fence(horizontal: bool) -> pygame.Surface`

- **输入**：`True` 画横排，`False` 画竖排。
- **输出**：32×32、`SRCALPHA` 的一格栅栏。
- **副作用**：`lru_cache(maxsize=4)`。
- **边界**：只有两种形态，没有"转角"专用图；转角靠 tilemap 的左右邻居判断，见 08 篇。
- **谁在用**：`tilemap._add_fence_drawable()`。

### `make_rock(variant: int = 0) -> pygame.Surface`

- **输入**：`variant`，当前只影响 `lru_cache` 的键，画法本身没有分支。
- **输出**：32×24、`SRCALPHA` 的石头。
- **副作用**：`lru_cache(maxsize=4)`。
- **边界**：图比碰撞盒大，边缘允许视觉重叠。
- **谁在用**：`tilemap._add_rock()`。

### `make_building(name: str, width: int, height: int, kind: str, roof_color=(150, 74, 62)) -> pygame.Surface`

- **输入**：
  - `name`：招牌文字，中文；
  - `width/height`：像素尺寸，由 `Building.rect` 传入；
  - `kind`：`"house" / "stall" / "shed" / "studio"`，未知值落到 house；
  - `roof_color`：house/shed 用，studio 忽略，stall 不用。
- **输出**：`width×height`、`SRCALPHA`、底部对齐的建筑图。
- **副作用**：调用 `load_font(12)`（字体有缓存）；不修改全局状态。
- **边界**：`width` 太小会导致柱子/柜台坐标为负或重叠；当前最小是 128×64。
- **谁在用**：`Building.ensure_surface()`（`stacked=False` 时）。

### `make_building_stack(name, width, height, kind, roof_color=(150, 74, 62)) -> pygame.Surface`

- **输入**：与 `make_building()` 完全相同（`roof_color` 需要可哈希，才能作为 `lru_cache` 的键）。
- **输出**：`(width+16) × (height+16)`、`SRCALPHA` 的合成图（9 层，其中 8 层剪影）。
- **副作用**：`lru_cache(maxsize=8)`；同参数第二次调用返回同一张图。
- **边界**：放置时必须加上 `BUILDING_STACK_SHIFT == (0, -16)`，`base_y` 仍等于 `building.rect.bottom`。
- **谁在用**：`Building.ensure_surface()`（`stacked=True` 时，目前只有海生船屋）。

### `make_boat(width: int, height: int, name: str, hull_color=..., sail_color=...) -> pygame.Surface`

- **输入**：像素尺寸、船名、船身色、帆色。
- **输出**：`width×height`、`SRCALPHA`、底部对齐的船。
- **副作用**：`load_font(11)`。
- **边界**：`width < 32` 时船身梯形会挤在一起；当前是 96×64。
- **谁在用**：`Boat.ensure_surface()`。

### `make_easel() / make_crate(variant=0)`

- **`make_easel`**：无参数，固定 40×56；每次调用新建。
- **`make_crate`**：28×24，`variant % 2` 选两种底色，`lru_cache(maxsize=4)`。
- **谁在用**：`tilemap._build_buildings()` 里的装饰段落。

---

## 6. 和其他文件的配合

| 方向 | 文件 | 约定 |
| --- | --- | --- |
| 我调用 | `settings.py` | 颜色常量、`load_font`；不直接读 `TILE` |
| 我调用 | `game/sprite_stack.py` | `extrude_stack()` 把 2D 图挤出多层剪影；`stack_placement_shift()` 算放置偏移 |
| 我被调用 | `game/sprites.py` | 传 `"player"` 或角色 id，拿四方向三帧 |
| 我被调用 | `game/tilemap.py` | 传像素宽高、建筑 kind、船名；拿底部对齐的 `Surface`（堆叠版还配合 `*_STACK_SHIFT` 放置） |
| 我间接被调用 | `game/world.py` | 通过 `Actor.draw()` / `Drawable.draw()` blit |
| 数据契约 | `data.py` | `NPC_LOOKS` 的键必须等于 `Character.id` |
| 尺寸契约 | `tilemap.py` | 建筑/船先算 `tile_w * TILE`，再传进来 |

三个最重要的契约：

1. **角色 id 一致。** `NPC_LOOKS` 的键、`data.py` 的 `id`、`tilemap.npc_tiles` 的键、`buildings` 的键，四处必须对得上。
2. **底部对齐。** 普通建筑/船/树的图都是从底边往上画的，放置 y 就是原图顶边；Stack 版虽然向上、向右各多出 `(层数-1)*step`，但合成图里的第 0 层仍在原位，只要放置时加上 `*_STACK_SHIFT`（y 提前），底边就仍与 `base_y` 重合。这要求"层数"和"放置偏移"成对修改，不能只改其中一个。
3. **返回带 alpha。** 所有会被叠到地图上的图都用 `SRCALPHA`；地面大图是例外（它是不透明的底层）。

### 6.1 一个重构思考：`make_building` 的 128 行分支

`make_building()` 从 463 行到 590 行，四个 `if` 分支各画一种建筑，共享的只有"建画布 + 底部阴影 + 招牌"。现在这样写的好处是：**读一个 kind 时，不用在四个函数之间跳。** 对教学项目，这是合理的。

如果以后要加第五、第六种建筑，可以考虑：

```python
def _new_building_surface(width, height):
    surface = pygame.Surface((width, height), pygame.SRCALPHA)
    pygame.draw.ellipse(surface, (28, 34, 30, 70), (...))
    return surface

def _draw_house(surface, name, width, height, roof_color): ...
def _draw_stall(surface, name, width, height): ...
def _draw_shed(surface, name, width, height, roof_color): ...
def _draw_studio(surface, name, width, height): ...

_BUILDING_PAINTERS = {
    "house": _draw_house,
    "stall": _draw_stall,
    "shed": _draw_shed,
    "studio": _draw_studio,
}
```

然后 `make_building()` 只负责查表、兜底、调用。这样每个 painter 不超过 30 行，加新 kind 不用改一个 128 行的函数。

但要注意：**重构时别改 `width/height` 的语义。** tilemap 传的是像素尺寸，不是格子数；一旦在某一层改了单位，所有建筑都会错位。

---

## 7. 怎么调试，以及四个常见坑

### 7.1 用 F3 看"位置"，不是看"画"

按 `F3` 打开 `world._draw_debug()`：红色是 `solid_rects`（建筑/船/石头），黄色是 NPC 脚底，绿色是玩家脚底，左下角有 FPS 和可走格数。

F3 **不会**显示角色图的边界，也不会显示树/栅栏的碰撞（它们的碰撞在地形 `grid` 里，不在 `solid_rects` 里）。所以 F3 适合检查"建筑是不是压住了路""NPC 有没有站进墙里"，不适合检查"帽子有没有画歪"。

### 7.2 用截图模式看单帧

```powershell
.\.venv\Scripts\python main.py --screenshot shot.png
.\.venv\Scripts\python main.py --screenshot shot.png --dialogue
```

它用 dummy 视频驱动渲染一帧就退出，适合改完颜色后快速对比。注意：截图只画一帧，角色动画永远停在第 0 帧（站立），所以看不到迈步。

### 7.3 单独保存一张 `Surface`

不想开游戏时，可以直接把某个画图函数的结果存成 png：

```python
import pygame

pygame.init()
pygame.display.set_mode((64, 64))   # convert() 和字体需要

from game.art import make_tree

pygame.image.save(make_tree(0), "tree.png")
```

角色图是 `dict`，要先取方向再取帧：

```python
from game.art import make_character_frames

frames = make_character_frames("player")
pygame.image.save(frames["left"][1], "player_left_walk.png")
```

想看某个像素到底是什么颜色：

```python
print(frames["down"][0].get_at((10, 10)))
```

### 7.4 四个常见坑

**坑 1：在 `lru_cache` 返回的 `Surface` 上继续画。**

```python
tree = make_tree(0)
pygame.draw.rect(tree, (255, 0, 0), (0, 0, 10, 10))  # 错！
```

`make_tree(0)` 第二次调用返回的是**同一个对象**。你在这棵树上画的红块，会出现在地图上所有 `variant=0` 的树上；而且因为缓存，重启前都不会恢复。

正确做法：要改就改 `make_tree()` 的绘制代码，或者先 `tree.copy()` 再画。

**坑 2：改了调色板，游戏里没变化。**

`make_character_frames()` 的缓存键是 `look_name`，不是调色板内容。你在运行中的 Python 进程里改 `PLAYER_LOOK["shirt"]`，再调用 `make_character_frames("player")`，拿到的还是旧图。

开发时要么重启游戏，要么手动清缓存：

```python
make_character_frames.cache_clear()
```

同理，`make_tree` / `make_fence` / `make_rock` / `make_crate` 也都有缓存。

**坑 3：右向翻了两次。**

正常流程是：

```text
_draw_character 画左向 → scale → flip 成右向
```

如果你在 `_draw_character()` 里又加了一次 `flip`，或者在 `Actor.draw()` 里对 `direction == "right"` 再翻一次，右向就会变回左向。判断方法：让角色向右走，看鼻尖是不是在脸的右侧；如果鼻尖跑到左边，就是多翻了一次。

**坑 4：角色 id 拼错，角色变成玩家。**

`NPC_LOOKS.get(look_name, PLAYER_LOOK)` 不会报错。`data.py` 写 `"chen_haishen"`（少一个 g），`tilemap.npc_tiles` 也写错，游戏仍然能跑，只是陈海生穿着玩家的橙色雨衣。检查方法：

```python
from data import load_characters
from game.art import NPC_LOOKS

for character in load_characters():
    print(character.id, character.id in NPC_LOOKS)
```

四个都应该是 `True`。

---

## 8. 动手改一改

### 练习 1（简单）：给玩家换一件红衣服

只改 `PLAYER_LOOK`（74–84 行），不动画法：

```python
"shirt": (188, 72, 62),        # 红色雨衣
"shirt_dark": (146, 50, 46),   # 比 shirt 暗一档
"accent": (238, 206, 118),     # 帽檐/扣子可以保留
```

改完重启游戏，按 `--screenshot` 对比。思考：为什么 `shirt_dark` 要手动改，而不是让 `_darken()` 自动算？因为调色板是"美术决定"，`_darken` 只用于局部阴影；两者混用会让衣服的暗面颜色不受控。

### 练习 2（中等）：加一种 `"headband"` 头饰

在 `_draw_character()` 的帽子分支里加一个 `elif`（290 行 `else` 之前）：

```python
elif accessory == "headband":
    _rect(surface, hair, 4, 3, 8, 4)
    _rect(surface, accent, 4, 5, 8, 2)   # 额头上的一条布
    _rect(surface, _darken(accent, 20), 11, 5, 2, 4)  # 垂下来的一角
```

然后把某个 NPC 的 `accessory` 改成 `"headband"`，重启看效果。思考：

- 这条布会不会盖住 `down` 的眼睛？眼睛在 `y=7`，布在 `y=5..6`，不会；
- `up` 朝向时，后脑勺的头发在 `y=6..10`，布会不会被头发盖住？会——因为头发在五官之前画。这正是绘制顺序的意义。

### 练习 3（进阶）：加一种 `"tower"` 建筑

在 `make_building()` 的 house 分支之前加：

```python
if kind == "tower":
    # 塔身
    _rect(surface, (176, 168, 150), 4, 24, width - 8, height - 28)
    for y in range(30, height - 8, 12):
        _rect(surface, (150, 142, 126), 4, y, width - 8, 1)
    # 尖顶
    pygame.draw.polygon(
        surface,
        roof_color,
        [(0, 26), (width // 2, 0), (width, 26)],
    )
    # 小窗
    _rect(surface, (72, 96, 108), width // 2 - 8, 40, 16, 18)
    _rect(surface, (150, 190, 210), width // 2 - 6, 42, 12, 14)
    _draw_sign(surface, name, width // 2 - 24, 28, 48)
    return surface
```

然后在 `tilemap.py` 里加一栋 `Building(..., kind="tower")`。你会立刻遇到 08 篇的问题：**建筑尺寸、碰撞矩形、NPC 站位、可达性测试要一起改。** 这正是"画图"和"地图"的分界线。

---

## 9. 自测题

**Q1.** 为什么 `make_shadow()` 一定要用 `pygame.SRCALPHA`？不用会看到什么？

<details>
<summary>答案</summary>

因为影子是叠在地面上的半透明椭圆。没有 `SRCALPHA` 时，`Surface` 没有 per-pixel alpha，`COLOR_SHADOW` 的第四个值 `90` 不会生效，透明区域会变成不透明，结果是一个黑绿色方块盖在地上。

</details>

**Q2.** `_draw_character()` 为什么先画腿，再画身体？

<details>
<summary>答案</summary>

pygame 没有 z 缓冲，后画的像素覆盖先画的。先画腿、再画身体，身体下摆会自然盖住裤腰，腿看起来是从衣服下面伸出来的；反过来裤腰会盖住衣服下摆，比例会怪。

</details>

**Q3.** 侧面走路时，为什么两条腿要用一亮一暗？如果同色，frame 1 和 frame 2 会怎样？

<details>
<summary>答案</summary>

frame 1 和 frame 2 只是交换了近腿/远腿的 x/y 坐标。如果两条腿同色，两帧的像素集合完全一样，只有"谁后画"不同；同色时后画也看不出差别，动画会像卡住。一亮一暗让"哪条腿在前"可读。

</details>

**Q4.** `make_character_frames()` 用了 `lru_cache`，为什么不能直接修改它返回的 `Surface`？

<details>
<summary>答案</summary>

缓存返回的是同一个对象。修改它等于修改所有引用这个 look 的角色图，而且缓存不会自动失效；下次调用还是那张被改过的图。要改应该改绘制代码，或者先 `.copy()`。

</details>

**Q5.** 右向角色是怎么得到的？如果右向看起来像左向，最可能是什么原因？

<details>
<summary>答案</summary>

`_draw_character()` 统一按左向画，`make_character_frames()` 对 `direction == "right"` 用 `pygame.transform.flip(large, True, False)` 水平镜像。如果看起来像左向，说明被翻了两次：可能 `_draw_character()` 里也加了 flip，或 `Actor.draw()` 又翻了一次。

</details>

---

## 10. 一页速查

```text
game/art.py 的职责：用代码画像素图，不负责位置/碰撞/排序

像素风四要点：
  有限调色板（每角色 5~7 色）
  硬边缘（不抗锯齿）
  16×24 先画，再 scale(32,48) 最近邻放大
  分层（暗面/亮面是色块），不是渐变

角色坐标（16×24）：
  y=2..5   帽子/头发
  y=5..11  脸
  y=11..18 身体
  y=18..24 腿/鞋
  绘制顺序：腿 → 身体 → 手臂 → 头 → 头发/帽子 → 五官

朝向：
  down = 两眼 + 嘴
  up   = 头发盖住脸（后脑勺）
  left = 一只眼 + 鼻尖 + 下巴阴影 + 后脑头发
  right = 左向水平翻转（只翻一次！）

侧面走路：
  近腿亮、远腿暗；frame1/frame2 反相
  不要照搬正面的左右大幅分开（会像劈叉）
  侧视只保留一条可见手臂

缓存：
  make_character_frames / make_tree / make_tree_stack / make_fence
  make_rock / make_building_stack / make_crate
  返回共享 Surface，别在上面继续画
  改调色板后 restart 或 cache_clear()

建筑：
  make_building(name, width, height, kind, roof_color)
  width/height 是像素尺寸，由 tilemap 的 rect 传入
  house / stall / shed / studio；未知 kind → house
  底部阴影 + 中文招牌（load_font(12)）

Sprite Stack 原型（sprite_stack.py + art.py 包装）：
  树: make_tree_stack -> 64×80 变 82×98，TREE_STACK_SHIFT=(0,-18)
  房: make_building_stack -> 矩形尺寸各 +16，BUILDING_STACK_SHIFT=(0,-16)
  启动时合成并 lru_cache；运行时仍是一张 Surface、一次 blit
  放置时加 shift，第 0 层回原位、底边/base_y 不变
  剪影是平均色，不会把木纹/瓦片延伸到侧面

调试：
  F3 看碰撞，不看画
  --screenshot shot.png 看单帧
  pygame.image.save(make_tree(0), "tree.png")
```

---

上一篇：[`06-dialogue_engine.md`](06-dialogue_engine.md)——谁来决定这次到底花不花钱。 · 下一篇：[`game/tilemap.py`](08-game-tilemap.md)——把这些图摆到地图上，并决定谁能走、谁挡住谁。
