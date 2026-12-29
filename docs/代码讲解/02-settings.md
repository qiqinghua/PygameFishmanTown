# `settings.py`：所有可以调的数值

> 文件位置：`settings.py` · 176 行 · 难度：★☆☆☆☆
>
> 前置阅读：[`01-main.md`](01-main.md)——至少知道"主循环"和 `dt` 是什么。
>
> 读完后你应该能回答：
> - 为什么 `TILE = 32` 会影响地图、建筑、碰撞和镜头，却不一定影响角色贴图的大小？
> - 地图为什么要比窗口大？如果反过来会怎样？
> - 为什么字体要缓存？`load_font(14)` 每帧调用一次会慢在哪里？
> - `MIN_API_INTERVAL_SECONDS` 写着 0，但改它为什么可能没有效果？

---

## 0. 一句话定位

**`settings.py` 是整个项目的"仪表盘"：窗口、地图、速度、碰撞、颜色、字体、日志路径、对话成本，全部集中在这里；它只有一个函数 `load_font`，其余都是常量。**

删掉它不会只坏一个功能，而是**所有模块一起 import 失败**。`main.py`、`game/world.py`、`game/tilemap.py`、`game/art.py`、`game/ui.py`、`game/sprites.py`、`game/camera.py`、`dialogue_engine.py` 都直接依赖它。

所以这个文件的设计目标不是"功能"，而是**让改数值这件事只有一个入口**。你不需要为了把角色调快一点，去 `sprites.py` 里翻半天。

---

## 1. 它在整个游戏里的位置

```
                        main.py
                 FPS / SCREEN_WIDTH / SCREEN_HEIGHT
                           │
                           ▼
   ┌────────────────── settings.py ──────────────────┐
   │ TILE  MAP_*  SCREEN_*  FPS  PLAYER_*  INTERACT_ │
   │ COLOR_*  load_font()  ROOT_DIR / LOG_DIR / ...  │
   │ HISTORY_LIMIT  MIN_API_INTERVAL_SECONDS         │
   └───┬────────┬────────┬────────┬────────┬─────────┘
       │        │        │        │        │
       ▼        ▼        ▼        ▼        ▼
   tilemap    art      ui     sprites   camera
   (地形/     (调色板/  (面板/  (速度/    (窗口尺寸)
    地图尺寸)  字体)    字体)   脚底盒)
       │
       ▼
   world.py ──► main.py 的窗口
       │
       ▼
 dialogue_engine.py ──► llm.py
   (日志路径/历史条数)      (冷却默认 0 其实定义在这里)
```

注意图里 `dialogue_engine.py → llm.py` 那一支：**`settings.py` 里的 `MIN_API_INTERVAL_SECONDS` 目前没有被 `dialogue_engine.py` 或 `llm.py` 导入**，真正生效的默认值写在 `llm.py:77`（`DEFAULT_MIN_INTERVAL_SECONDS = 0`）和 `llm.py:114`。这是本文件目前最值得知道的一个"坑"，第 4.10 节会细讲。

---

## 2. 读之前必须懂的 6 个概念

### 2.1 常量与"魔法数字"

"魔法数字"指代码里突然出现、没有名字的数字：

```python
screen_x = col * 32          # 32 是什么？
```

本项目的写法是：

```python
screen_x = col * TILE        # TILE 在 settings.py 里定义
```

好处不只是"好看"：当你想把格子从 32 改成 24，只需要改一处；坏处是**你必须知道哪些地方真的用了这个常量**。`tests/test_map.py:46` 就硬编码了 `32`，这是一个真实存在的耦合点。

### 2.2 格子坐标与像素坐标

地图用"第几列第几行"描述，绘制和碰撞用"第几像素"描述。两者靠 `TILE` 换算：

```
像素 x = 列号 * TILE
像素 y = 行号 * TILE
```

比如 NPC 站位 `(8, 28)` 在 32 像素格子下就是世界坐标 `(256, 896)`。`game/world.py:68-69` 正是这么算的：

```python
col * TILE + TILE / 2,
row * TILE + TILE - 6,
```

第一行把 NPC 放在格子中心，第二行把脚底放在格子底部往上 6 像素。**所有"格子 → 像素"的换算都默认 `TILE` 是格子的唯一边长。**

### 2.3 世界坐标、屏幕坐标、摄像机

- **世界坐标**：角色在地图上的绝对位置，比如 `x=700`。
- **屏幕坐标**：实际画在窗口里的位置。
- **摄像机**：保存"镜头左上角在世界里的位置"，换算公式是 `screen = world - camera`（`game/camera.py:69-71`）。

窗口是 960×640，地图是 1408×1216，所以摄像机有 448 像素的横向余量、576 像素的纵向余量可以移动。**地图必须比窗口大，镜头才有"可滚动空间"。**

### 2.4 RGB 与 alpha

pygame 的颜色通常是 `(R, G, B)` 三个 0–255 的整数。第四个值 `A` 是透明度，只有画到带 `SRCALPHA` 的 Surface 上才真正生效。

本项目的像素画几乎全是 3 元组，只有影子是 4 元组（`COLOR_SHADOW`）。原因见 4.7。

### 2.5 字体对象很贵

`pygame.font.Font(path, size)` 会读字体文件、解析字形。更关键的是：**每次 `render()` 渲染文字时，字形会被栅格化并缓存在这个 Font 对象里。** 如果每帧都新建 Font，缓存永远是空的，等于每帧重新解析字体。

所以 `load_font` 要做两件事：找到中文字体、把结果缓存起来。

### 2.6 `Path(__file__)` 与工作目录

`Path(__file__).resolve().parent` 表示"这个 .py 文件所在的目录"，与你在哪个目录敲命令无关。

如果写成 `Path("logs")`，那么从 `C:\` 启动和从项目根目录启动，日志会落到两个不同的地方。**这是所有"文件找不到了"问题的常见根源。**

---

## 3. 代码地图

| 行号 | 内容 | 一句话 |
| --- | --- | --- |
| 1–15 | 模块 docstring | 告诉读者"改哪个数值去哪里" |
| 17–21 | import | `Path` + `pygame` |
| 23–28 | `TILE` | 一格 32 像素，所有格子换算的基准 |
| 30–32 | `SCREEN_*` | 窗口 960×640 |
| 34–39 | `MAP_COLS / MAP_ROWS` | 地图 44×38 格，比窗口大 |
| 41–42 | `FPS` | 每秒 60 帧 |
| 44–46 | `PLAYER_SPEED` | 每秒 165 像素 |
| 48–51 | `PLAYER_FEET_*` | 只有脚参与碰撞，20×12 |
| 53–54 | `INTERACT_DISTANCE` | 54 像素内可以按 E 交谈 |
| 56–91 | `COLOR_*` | 地形、UI、影子的调色板 |
| 93–109 | `_FONT_CANDIDATES` | 三个平台的中文字体路径，按顺序找 |
| 111–112 | `_FONT_CACHE` | `(字号, 是否粗体) → Font` |
| 115–142 | `load_font()` | 本文件唯一的函数 |
| 145–162 | `ROOT_DIR / LOG_DIR / ...` | 日志、API 状态与大立绘目录的位置 |
| 164–165 | `HISTORY_LIMIT` | prompt 最多带 20 条对话 |
| 167–176 | `MIN_API_INTERVAL_SECONDS` | 同一 NPC 两次真实调用的最小间隔（默认 0） |

---

## 4. 逐段讲解

### 4.1 第 1–21 行：docstring 是"改参数说明书"

```python
"""全局配置：窗口、地图、速度、颜色、字体。

学习提示
--------
这个文件只放"常量"和"加载字体"这类不依赖游戏状态的东西。
...
- 想跑 1280x720？改 SCREEN_WIDTH / SCREEN_HEIGHT。
- 想让角色走快一点？改 PLAYER_SPEED。
...
"""
```

这段 docstring 的价值在于：**它回答的是"我想改 X，该动哪里"，而不是"这个文件是什么"。** 你以后加新常量时，最好也在这里补一行"想改什么就改哪里"，否则半年后连作者自己都要 grep。

第 17 行的 `from __future__ import annotations` 让类型注解延迟求值。对本文件最直接的好处是：`_FONT_CACHE` 的类型写成 `dict[tuple[int, bool], pygame.font.Font]` 也不会在导入时去碰 `pygame.font.Font` 这个类对象。

第 21 行 `import pygame` 放在这里没问题，因为 `main.py` 是在设置完 SDL 环境变量**之后**才 import `settings` 的（`main.py:32-40` 在前，`main.py:83` 在后）。但如果你写一个测试，在 `pygame.init()` 之前 import `settings`，只要不调用 `load_font` 就不会报错。

---

### 4.2 第 27–28 行：`TILE = 32` 是整张地图的"汇率"

```python
# 一个"格子"的边长（像素）。地图、碰撞、建筑尺寸都以格子为单位计算。
TILE = 32
```

这一个数字同时决定了四件事：

| 用途 | 换算 |
| --- | --- |
| 地图总像素 | `MAP_COLS * TILE` = 44×32 = 1408 |
| NPC 站位 | `col * TILE + TILE / 2`（`game/world.py:68`） |
| 建筑碰撞盒 | 建筑用格子定义，`ensure_surface()` 时乘 `TILE` |
| 镜头边界 | `Camera(MAP_COLS * TILE, MAP_ROWS * TILE)`（`game/world.py:74`） |

**但角色贴图不是按 `TILE` 缩放的。** `game/art.py:332` 固定把小人放大到 `32×48`，树固定 `64×80`。所以当前的美术比例是"角色 1 格宽、1.5 格高"。

> **改成 24 会怎样？**
> 地图变成 1056×912，格子和建筑变小，但角色还是 32×48——人物会突然显得比房子还高，视觉比例崩掉。并且 `tests/test_map.py:46` 仍然按 `col * 32` 构造矩形，NPC 重叠检测会检查错位置。
>
> 结论：`TILE` 不是"随便调大调小"的参数，它和美术资源、测试、地形布局是一套的。想改它，至少要同时改 `art.py` 的角色/树尺寸和 `test_map.py` 的硬编码。

---

### 4.3 第 30–39 行：窗口与地图，为什么地图要更大

```python
SCREEN_WIDTH = 960
SCREEN_HEIGHT = 640

MAP_COLS = 44
MAP_ROWS = 38
```

算一下：

```
地图像素宽 = 44 * 32 = 1408  > 960
地图像素高 = 38 * 32 = 1216  > 640
```

多出来的 448×576 就是摄像机可以滚动的范围。玩家走到地图右边缘时，镜头停在 `1408 - 960 = 448`；走到左边缘时停在 0（`game/camera.py:27-38`）。

> **如果地图比窗口小会怎样？**
> `Camera._clamp()` 会把镜头居中（`camera.py:31-36`），地图四周露出背景色。游戏不会崩，但"走到哪都看得见整张地图"，探索感消失。原作者在 docstring 第 13–14 行明确提醒了这一点。
>
> **如果只改 `MAP_ROWS` 不改 `tilemap.py` 会怎样？**
> `tilemap.py:237` 用 `MAP_ROWS - 31` 自动补海，所以多出来的行会自动变成水，不会崩。但如果你加的是**列**，新列默认是草地，路和建筑不会自动延伸，需要去 `_build_terrain()` 和 `_build_buildings()` 里补。

地图底部为什么多留海？文件注释（第 36–37 行）说得很具体：玩家站在最南边沙滩时，镜头还能往上让一点，不被底部对话框完全挡住。**这是"玩法需求"反向影响地图尺寸的例子**，不是随便留白。

---

### 4.4 第 41–46 行：`FPS` 与 `PLAYER_SPEED`

```python
FPS = 60
PLAYER_SPEED = 165.0
```

`FPS` 只决定"每秒画多少次"，不决定"每秒走多远"。因为移动写的是：

```python
step_x = dx * self.speed * dt      # game/sprites.py:187
```

`dt` 是这一帧的秒数（`main.py:122`），所以 165 的单位是**像素/秒**，不是"像素/帧"。

具体手感：`165 / 32 ≈ 5.16` 格/秒。横穿整张地图 1408 像素约 8.5 秒；从桥南出生点 `(19,18)` 到阿木 `(9,13)` 的直线距离约 358 像素，不到 3 秒，绕路会久一点。

> **改成 60 会怎样？**
> 角色明显变慢（约 1.9 格/秒），但动画频率不变——因为动画用的是 `WALK_FRAME_TIME = 0.14`（`game/sprites.py:36`），和速度无关。这会暴露一个手感问题：脚在原地"快速倒腾"，人却走得很慢。真实项目里速度减半时，通常也要把 `WALK_FRAME_TIME` 调大。
>
> **把 FPS 改成 30 会怎样？**
> 移动速度不变，但画面更新变粗，快速移动时更容易看到"跳格"。`dt` 变大后单帧位移也变大，碰撞仍然是逐帧检测，贴墙时可能更容易卡进缝隙。

---

### 4.5 第 48–54 行：只让脚参与碰撞

```python
PLAYER_FEET_WIDTH = 20
PLAYER_FEET_HEIGHT = 12

INTERACT_DISTANCE = 54.0
```

角色贴图是 32×48，但碰撞盒只有 20×12，并且放在脚底：

```python
feet = pygame.Rect(
    round(x - PLAYER_FEET_WIDTH / 2),
    round(y - PLAYER_FEET_HEIGHT + 2),
    PLAYER_FEET_WIDTH,
    PLAYER_FEET_HEIGHT,
)                                  # game/sprites.py:206-211
```

为什么只让脚碰撞？

1. **上半身可以叠在建筑/树后面。** 你走到树后面时，头被树冠挡住是正常的；如果整个 32×48 都碰撞，你根本走不到树后面。
2. **俯视角游戏的"占地"本来就在脚下。** 玩家感知的是"我站在这块地上"，不是"我的头有没有碰到墙"。
3. **绘制排序也按脚底 `base_y` 排**（`game/world.py:273`），碰撞盒和排序基准一致，看起来才不别扭。

> **如果把脚底盒改成 32×48 会怎样？**
> 角色会变得"很胖"，过道要更宽，贴着建筑走会被卡住；树后面也进不去。游戏不会崩，但地图的通行感受会明显变差。
>
> **如果删掉 `+ 2` 会怎样？**
> 碰撞盒整体上移 2 像素，脚底实际能踩进障碍物 2 像素。肉眼几乎看不出来，但贴着建筑走时会有轻微"陷进去"的感觉。

`INTERACT_DISTANCE = 54` 是**两个角色中心点的距离**（`game/world.py:200`、`243-244`），不是脚底盒的距离。54 像素约 1.7 格。

> **调大到 120 会怎样？**
> 隔着一条河、隔着一堵墙也能触发对话，因为这里只算直线距离，没有做视线检测。
>
> **调小到 20 会怎样？**
> 必须几乎和 NPC 重叠才能按 E，玩家会以为"按键坏了"。

---

### 4.6 第 56–91 行：颜色为什么是三元组

```python
COLOR_BG = (18, 24, 38)
COLOR_GRASS = (86, 140, 74)
COLOR_GRASS_DARK = (68, 118, 60)
COLOR_GRASS_LIGHT = (108, 160, 86)
...
COLOR_SHADOW = (26, 34, 30, 90)
```

命名有规律：一个主色 + `_DARK` / `_LIGHT` 变体。`tilemap.py` 画草地时会随机挑明暗变体，避免整片绿色像塑料板。

为什么不用半透明？

1. **像素画追求硬边。** 半透明会让边缘出现"脏"的过渡色，像糊了一层灰。
2. **性能与可预测性。** 不透明矩形可以直接覆盖；混合需要读目标像素再算，还会受绘制顺序影响。
3. **调色板更好维护。** 想要"暗一点的草地"，直接给一个确定的色值，比"绿色 + 30% 黑"更容易复现。

唯一的例外是影子：

```python
COLOR_SHADOW = (26, 34, 30, 90)
```

它被画在一张 `SRCALPHA` 的 Surface 上（`game/art.py:153-161`）：

```python
surface = pygame.Surface((width, height), pygame.SRCALPHA)
pygame.draw.ellipse(surface, COLOR_SHADOW, (0, 0, width, height))
```

如果直接在普通屏幕上画四元组，alpha 往往不生效，影子会变成实心黑椭圆。**四元组不是"写了就透明"，目标 Surface 必须支持 alpha。**

> **把 `COLOR_UI_BORDER` 改成红色会怎样？**
> 所有 UI 边框（对话框、HUD、历史面板）一起变红，因为它们都 import 同一个常量。这正是集中管理颜色的好处，也是"改一个地方影响一片"的风险。

---

### 4.7 第 93–142 行：中文字体与缓存

```python
_FONT_CANDIDATES = (
    "C:/Windows/Fonts/msyh.ttc",       # 微软雅黑
    "C:/Windows/Fonts/msyhbd.ttc",     # 微软雅黑粗体
    ...
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
)
```

**为什么不能 `pygame.font.Font(None, size)`？**
`None` 会使用 pygame 自带的默认字体，它只有拉丁字母。中文会显示成一个个空心方块（俗称"豆腐块"）。这是 pygame 中文项目最常见的第一道坎。

候选列表的顺序是 Windows → macOS → Linux。代码并不判断当前系统，而是逐个 `Path(path).exists()`；不存在的路径在哪个平台都只是返回 `False`，所以顺序不影响正确性，只影响"同一台机器上优先用哪款字体"。

```python
_FONT_CACHE: dict[tuple[int, bool], pygame.font.Font] = {}

def load_font(size: int, bold: bool = False) -> pygame.font.Font:
    key = (size, bold)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
```

**缓存键为什么包含 `bold`？** 因为粗体是 Font 对象的一个状态（`set_bold`），同一个字号如果先取常规再取粗体，不能共用同一个对象。键写成 `(size, bold)` 才能保证"14 号常规"和"14 号粗体"是两个条目。

为什么缓存很重要？`game/ui.py` 在构造时预加载了一批字体（`ui.py:835-838`），但 `art.py:452`、`art.py:669` 在绘制函数里也会调用 `load_font`。如果没有缓存，每帧都可能重新打开字体文件。**字体对象持有字形缓存，复用同一个对象，渲染过的字下次直接取位图。**

```python
    for path in _FONT_CANDIDATES:
        if not Path(path).exists():
            continue
        font = pygame.font.Font(path, size)
        font.set_bold(bold)
        _FONT_CACHE[key] = font
        return font
```

这里有一个**注释与实现不一致**的地方，值得你注意：

- 第 130 行注释写"粗体优先找专门的粗体文件，找不到就让 pygame 模拟加粗"；
- 但循环是"找到第一个存在的文件就用"，在 Windows 上 `msyh.ttc` 一定先命中，`msyhbd.ttc` 永远轮不到；
- 所以 `bold=True` 实际上总是"雅黑常规 + `set_bold(True)` 模拟加粗"，不是真正的粗体字重。

模拟加粗的效果是字形被横向"抹厚"，小字号下会有点糊。要真正优先粗体文件，应该把候选拆成两组，或者在 `bold=True` 时先遍历带 `bd` 的路径。这是一个很好的"你来重构"入口。

最后的兜底：

```python
    font = pygame.font.SysFont(
        "microsoftyahei,simhei,notosanscjk,arial", size, bold=bold
    )
```

`SysFont` 让 pygame 去系统字体库里按名字找，逗号分隔表示"依次尝试"。它至少保证不会因为路径写死而崩，但在 Linux 上如果系统没装这些字体，仍可能退回默认字体，中文继续显示方块。

> **常见错误 1：在 `pygame.init()` 之前调用 `load_font`。**
> 会直接报 `pygame.error: font not initialized`。本项目的调用时机都在 `World()` 构造里（`main.py:96`，在 `pygame.init()` 之后），所以没问题；你自己写测试时要先 `pygame.init()`。
>
> **常见错误 2：每次绘制都 `pygame.font.Font(path, size)`。**
> 功能正确，但字号缓存全丢，帧率会肉眼可见地掉，尤其是在对话打字机效果下（每帧都在 render 新文字）。

---

### 4.8 第 145–156 行：路径为什么用 `__file__`

```python
ROOT_DIR = Path(__file__).resolve().parent
LOG_DIR = ROOT_DIR / "logs"
DIALOGUE_LOG = LOG_DIR / "dialogue.jsonl"
CACHE_DIR = ROOT_DIR / ".cache"
API_STATE_FILE = CACHE_DIR / "api_state.json"
```

这四行保证：无论你从哪个目录运行 `python main.py`，日志都落在**项目根目录**下，而不是当前工作目录。

`resolve()` 会把相对路径、`..`、符号链接都规范成绝对路径。这样打印出来的路径可以直接复制到资源管理器里。

目录本身不是在这里创建的。`DialogueEngine.__init__` 会做：

```python
self.log_path.parent.mkdir(parents=True, exist_ok=True)
self.state_path.parent.mkdir(parents=True, exist_ok=True)
```

（`dialogue_engine.py:141-142`）。**这种"常量只描述位置，创建目录交给使用者"的分工很常见**：`settings.py` 被 import 时不应该有文件系统副作用。

> **删掉 `DIALOGUE_LOG` 会怎样？**
> `dialogue_engine.py:64-65` 的 import 直接失败，游戏起不来。
>
> **把 `ROOT_DIR` 改成 `Path.cwd()` 会怎样？**
> 从项目根目录启动一切正常；从桌面快捷方式或 IDE 的其他工作目录启动，日志会散落到别处，旧对话"消失"。

---

### 4.9 第 164–165 行：`HISTORY_LIMIT` 与 token 成本

```python
HISTORY_LIMIT = 20
```

它控制 prompt 里最多带多少条**原文**对话。超过 20 条的部分不会直接丢掉，而是先在本地做摘要（`llm.py:382-404`）：

```python
older = all_events[:-safe_limit]
recent = all_events[-safe_limit:]
return summarize_events(older), recent
```

为什么是 20？这是"上下文完整度"和"token 成本"的折中：

- 带得越多，NPC 越记得前面聊过什么，但每次请求的输入 token 越多；
- 带得越少，越便宜，但 NPC 容易重复问"你刚才说什么"。

注意 `llm.py:65` 还有一份独立的 `DEFAULT_HISTORY_LIMIT = 20`。`DialogueEngine` 用的是 `settings.HISTORY_LIMIT`（`dialogue_engine.py:97`），而 `build_messages` 的默认参数用的是 `llm.DEFAULT_HISTORY_LIMIT`。**两个 20 是重复定义，改一个不会自动改另一个。** 这是第二个"常量集中管理"没有彻底执行的地方。

---

### 4.10 第 167–176 行：可选的冷却闸门，以及它为什么可能不生效

```python
# 同一个 NPC 两次真实调用 DeepSeek 之间至少隔多少秒。
# 0 表示不限制：有 key 时每句话都能真实调用。想控制成本可以设成 600。
# 教学注解（重要坑）：真正生效的是 llm.DEFAULT_MIN_INTERVAL_SECONDS 和
# DeepSeekConfig.min_interval_seconds，不是这个常量！目前没有其他模块
# import 它，它只是"文档式常量"。改默认冷却时要同步改：
#   settings.MIN_API_INTERVAL_SECONDS
#   llm.DEFAULT_MIN_INTERVAL_SECONDS
# 否则会出现"这里写 600、实际程序仍按 0 运行"的假象。
# 对玩家来说，最简单的覆盖方式仍是环境变量 DEEPSEEK_MIN_INTERVAL_SECONDS。
MIN_API_INTERVAL_SECONDS = 0
```

源码里的教学注解直接把这个坑写在了常量上方：它是"文档式常量"，改默认冷却时必须和 `llm.DEFAULT_MIN_INTERVAL_SECONDS` 同步。默认值从原来的 600 改成了 0。原因很实际：以前同一个角色聊到第二句就会命中"10 分钟冷却"，突然退回本地模板，玩家会以为 DeepSeek 根本没接上。现在有 Key 时默认每句话都真实调用；想控制花费，再显式把 `DEEPSEEK_MIN_INTERVAL_SECONDS` 设成 `600`。

冷却状态按 NPC 存在 `API_STATE_FILE` 里，判断逻辑在 `dialogue_engine.py:272-276`：

```python
last = self._last_api_at.get(character.id)
now = self.clock()
if last is not None and now - last < self.min_interval_seconds:
    return False, "min-interval"
return True, "api"
```

当 `min_interval_seconds == 0` 时，`now - last < 0` 永远不成立，所以闸门直接放行；设成 600 时，每位居民 10 分钟内最多真实调用一次，冷却中自动走本地模板，玩家仍然有回应。

但请注意：**`MIN_API_INTERVAL_SECONDS` 在当前仓库里仍然没有被任何模块 import。** 实际生效的是：

- `llm.py:77` 的 `DEFAULT_MIN_INTERVAL_SECONDS = 0`；
- `llm.py:114` 的 `DeepSeekConfig.min_interval_seconds: int = DEFAULT_MIN_INTERVAL_SECONDS`；
- `llm.py:158-161` 读取环境变量 `DEEPSEEK_MIN_INTERVAL_SECONDS`，没设时也用 `DEFAULT_MIN_INTERVAL_SECONDS`；
- `DialogueEngine.__init__` 优先用传入的 `min_interval_seconds`，否则用 `config.min_interval_seconds`（`dialogue_engine.py:124-131`）。

所以你把 `settings.py` 第 176 行改成 60，**游戏行为不会变**。想真正改冷却，要么设环境变量，要么改 `llm.py` 的默认值，要么把 `settings` 的值接进 `DeepSeekConfig`。这是一个典型的"常量写了但没接线"的问题。

> **保持 0（默认）会怎样？**
> 有 Key 时每次对话都真的请求 API，对话连贯，但响应变慢、成本上升；没网时每次都要等超时才降级，手感会变差。
>
> **改成 600（10 分钟）会怎样？**
> 每个角色 10 分钟内只真实调用一次，最坏情况四位居民每小时 24 次调用；第二轮起会显示"冷却中，本次用本地模板"。适合只想偶尔体验 API 的场景。

---

## 5. 关键函数逐个拆

本文件只有一个函数，但它是全局被调用次数最多的函数之一。

### `load_font(size: int, bold: bool = False) -> pygame.font.Font`

| 项目 | 说明 |
| --- | --- |
| **参数 `size`** | 字号（像素高度），如 13、14、18、24、26 |
| **参数 `bold`** | 是否粗体；进入缓存键，也传给 `set_bold` / `SysFont` |
| **返回** | 一个可复用的 `pygame.font.Font` 对象 |
| **副作用** | 第一次调用会读字体文件、写入 `_FONT_CACHE`；之后只读缓存 |
| **边界 1** | 候选路径都不存在 → 走 `SysFont` 兜底，不抛异常 |
| **边界 2** | pygame 字体模块未初始化 → `pygame.error: font not initialized` |
| **边界 3** | 路径存在但文件损坏 → `pygame.font.Font` 抛错；当前代码只检查 `exists()`，没有 try/except |
| **边界 4** | 相同 `(size, bold)` 永远返回同一个对象；修改这个对象的属性（比如再 `set_bold`）会影响所有调用方 |

调用方分布（都经过缓存，所以开销只在第一次）：

| 调用方 | 字号/粗体 | 用途 |
| --- | --- | --- |
| `game/world.py:89-90` | 14 粗 / 13 | NPC 名字、提示 |
| `game/ui.py:835-838` | 26 / 14 / 16 / 15 | HUD（左上镇名/地点、右上后端状态、底部提示） |
| `game/art.py:452,669` | 12 / 11 | 招牌、小标签 |
| `game/world.py:320,401` | 14 粗 / 14 | 交互感叹号、F3 调试文字 |
| `game/ui.py:921-923` | 24 粗 / 14 / 17 | 历史面板 |
| `game/ui.py:616-617,645,690,766-767,284` | 24 粗 / 15 / 18 / 16 / 18 / 14 粗 | 对话框、自由输入框、键帽（按需 `load_font`） |

**为什么返回 Font 而不是返回渲染好的 Surface？** 因为文字内容每帧都在变（打字机效果），Font 负责"字形"，`render` 负责"这一句话"，两者生命周期不同。

---

## 6. 和其他文件怎么配合

| 方向 | 文件 | 用到的名字 | 约定 |
| --- | --- | --- | --- |
| 我被调用 | `main.py:83` | `FPS / SCREEN_*` | 决定窗口大小与主循环节拍 |
| 我被调用 | `game/world.py:26-34` | `INTERACT_DISTANCE / MAP_* / SCREEN_* / TILE / load_font` | 组装场景 |
| 我被调用 | `game/tilemap.py:44-60` | `COLOR_* / MAP_* / TILE` | 地形与建筑 |
| 我被调用 | `game/art.py:36-49` | 地形颜色 / `COLOR_SHADOW` / `load_font` | 像素画 |
| 我被调用 | `game/ui.py:48-60` | UI 颜色 / `SCREEN_*` / `PORTRAIT_DIR` / `load_font` | 面板、大立绘与文字 |
| 我被调用 | `game/sprites.py:29-33` | `PLAYER_SPEED / PLAYER_FEET_*` | 移动与碰撞 |
| 我被调用 | `game/camera.py:17` | `SCREEN_*` | 镜头钳制 |
| 我被调用 | `dialogue_engine.py:63-67` | `API_STATE_FILE / DIALOGUE_LOG / HISTORY_LIMIT` | 日志与历史 |
| **没有接线** | `llm.py` | （无） | 冷却默认值实际在 `llm.py:77`（`DEFAULT_MIN_INTERVAL_SECONDS`）和 `llm.py:114`（`DeepSeekConfig.min_interval_seconds`），`settings.py` 只留一份同名说明 |

接口约定有三条：

1. **颜色必须是 3 元组**（影子除外），否则 `pygame.draw.*` 的行为会依赖目标 Surface 是否带 alpha。
2. **`TILE` 是格子换算的唯一来源**；新增地形代码时不要再写 `32`。
3. **字体必须通过 `load_font` 获取**；不要直接 `pygame.font.Font(None, size)`，否则中文变方块。

---

## 7. 怎么调试这个文件

| 想看什么 | 怎么做 |
| --- | --- |
| 地图实际多大 | `python -c "import settings; print(settings.MAP_COLS*settings.TILE, settings.MAP_ROWS*settings.TILE)"` |
| 当前用的是哪款字体 | 临时在 `load_font` 命中路径后 `print(path)`；或 `python -c "import pygame; pygame.init(); print([f for f in pygame.font.get_fonts() if 'yahei' in f])"` |
| 字体路径是否存在 | `Test-Path C:/Windows/Fonts/msyh.ttc`（PowerShell） |
| 中文显示方块 | 九成是 `load_font` 没被用，或 Linux 容器里没有中文字体 |
| 改了数值没生效 | 常量在 import 时求值，**改完必须重启游戏**；Python 不会热重载模块 |
| 镜头不滚动 | 打印 `MAP_COLS*TILE` 与 `SCREEN_WIDTH`，确认地图确实更大 |
| 日志写到哪里 | 启动后看项目根目录下是否出现 `logs/dialogue.jsonl` |

一个很实用的自检脚本：

```python
import settings
print("地图像素:", settings.MAP_COLS * settings.TILE, settings.MAP_ROWS * settings.TILE)
print("窗口:", settings.SCREEN_WIDTH, settings.SCREEN_HEIGHT)
print("可滚动余量:", settings.MAP_COLS * settings.TILE - settings.SCREEN_WIDTH,
      settings.MAP_ROWS * settings.TILE - settings.SCREEN_HEIGHT)
```

如果"可滚动余量"出现负数，镜头就会居中，而不是滚动。

---

## 8. 动手改一改

### 练习 1（简单）：把 `PLAYER_SPEED` 改成 60，先预测再运行

先写下你的预测：

- 从出生点到最近 NPC 的时间会变成几倍？
- 走路动画会变慢吗？
- 摄像机跟随会变慢吗？

然后改 `settings.py:46`：

```python
PLAYER_SPEED = 60.0
```

运行验证。你应该发现：移动变慢约 2.75 倍，但脚步动画频率不变（因为 `WALK_FRAME_TIME` 没动），镜头跟随的"滞后感"反而更明显（因为目标移动慢了）。

### 练习 2（中等）：把 `TILE` 改成 24，列出所有连带影响

只改这一行：

```python
TILE = 24
```

然后运行游戏和测试，观察：

1. 地图变成 1056×912，镜头余量变小；
2. 建筑变小，但角色仍是 32×48，比例失调；
3. `tests/test_map.py:46` 的 `pygame.Rect(col * 32, row * 32, 32, 32)` 仍在按 32 算，重叠检测不再可信；
4. `game/art.py` 的树、招牌、影子尺寸都不随 `TILE` 变。

把第 3 条修好（把测试里的 `32` 换成 `TILE`）是很好的练习：你会亲身体会"常量没有集中使用"的代价。

### 练习 3（进阶）：加一个颜色常量，并在两个地方用起来

第一步，在 `settings.py` 的颜色区加一个语义明确的常量，比如"夜间提示色"：

```python
# 夜间/低光场景的提示色
COLOR_NIGHT_HINT = (120, 140, 190)
```

第二步，在 `game/ui.py` 找一个提示文字的地方。靠近 NPC 时的交互提示在 `ui.py:895-910`，当前用 `COLOR_UI_TEXT`：

```python
        # 靠近 NPC 时的交互提示
        if near_npc is not None and not dialogue_visible:
            prompt = f"按 E 和 {near_npc.name} 交谈"
            ...
            target.blit(
                self.body_font.render(prompt, True, COLOR_UI_TEXT),
                (prompt_rect.x + 46, prompt_rect.y + 10),
            )
```

先把 `ui.py` 的 import 列表里加上 `COLOR_NIGHT_HINT`，再把最后那行渲染颜色换成它。运行后走近 NPC，看提示字是否变成偏蓝的色调。

第三步，思考：如果只加常量但没人用，会发生什么？——什么都不会发生，只是多了一行"死配置"。**常量只有被 import 才算真正存在。**

---

## 9. 自测题

**Q1.** 为什么地图尺寸要大于窗口尺寸？如果小于会怎样？

<details>
<summary>答案</summary>

地图大于窗口，摄像机才有可移动的余量，玩家走动时画面才会滚动，产生"探索一张大地图"的感觉。地图小于窗口时，`Camera._clamp()` 会把镜头居中（`game/camera.py:31-36`），整张地图始终可见，滚动消失，但不会崩溃。

</details>

**Q2.** `PLAYER_SPEED = 165` 的单位是什么？为什么不是"每帧 165 像素"？

<details>
<summary>答案</summary>

单位是"像素/秒"。移动时乘了 `dt`（这一帧的秒数），所以帧率变化时速度不变。如果按帧算，60 FPS 的电脑会比 30 FPS 的电脑快一倍。

</details>

**Q3.** 为什么角色只有脚参与碰撞？把整个身体做成碰撞盒会怎样？

<details>
<summary>答案</summary>

俯视角游戏里"占地"在脚下；只让脚碰撞，上半身才能叠在建筑和树后面，绘制排序也按脚底 `base_y`。整个身体碰撞会让角色显得很胖、过道必须更宽、无法走到树后，通行手感变差。

</details>

**Q4.** `load_font` 为什么要把结果缓存？缓存键为什么包含 `bold`？

<details>
<summary>答案</summary>

字体对象创建和字形栅格化都很贵，缓存后同一字号只解析一次。`bold` 是 Font 对象的状态，同一个字号常规和粗体不能共用对象，所以键必须是 `(size, bold)`。

</details>

**Q5.** 把 `MIN_API_INTERVAL_SECONDS` 从 0 改成 60，游戏会更快调用 API 吗？

<details>
<summary>答案</summary>

不会。当前没有任何模块 import 这个常量；真正的冷却默认值在 `llm.py:77` 的 `DEFAULT_MIN_INTERVAL_SECONDS`（并由 `llm.py:114` 的 `DeepSeekConfig.min_interval_seconds` 使用），还可以被环境变量 `DEEPSEEK_MIN_INTERVAL_SECONDS` 覆盖。这是"写了常量但没接线"的典型问题。

</details>

---

## 10. 一页速查

```text
settings.py = 仪表盘 + load_font，不含游戏状态

坐标：
  像素 = 格子 * TILE
  地图 1408x1216，窗口 960x640
  可滚动余量 = 地图 - 窗口

手感：
  PLAYER_SPEED 165 像素/秒 ≈ 5.16 格/秒
  FPS 60 只影响画面平滑度，不影响移动距离（因为乘 dt）
  PLAYER_FEET 20x12：只有脚碰撞，上半身可叠在景物后
  INTERACT_DISTANCE 54：中心点距离，约 1.7 格

颜色：
  3 元组 (R,G,B)；像素画尽量不用半透明
  唯一例外 COLOR_SHADOW = (26,34,30,90)，必须画在 SRCALPHA Surface 上

字体：
  默认字体没有中文 -> _FONT_CANDIDATES 按平台找
  找不到 -> SysFont 兜底
  load_font 用 (size, bold) 缓存；调用前必须 pygame.init()
  注意：bold=True 目前仍是模拟加粗，msyhbd.ttc 不会先命中

路径与成本：
  ROOT_DIR 基于 __file__，与启动目录无关
  logs/dialogue.jsonl、.cache/api_state.json
  assets/portraits/ 存放四位居民的大立绘透明 PNG
  HISTORY_LIMIT=20（llm.py 里还有一个重复的 20）
  MIN_API_INTERVAL_SECONDS=0 目前是死常量，真实值在 llm.py:77 和 llm.py:114

改完必须重启游戏。
```

下一篇：[`characters/model.py`](03-characters-model.md)——角色数据到底长什么样，以及为什么字段名不能随便改。
