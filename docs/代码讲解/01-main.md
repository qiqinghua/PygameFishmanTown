# `main.py`：游戏的入口和主循环

> 文件位置：`main.py` · 149 行 · 难度：★☆☆☆☆
>
> 前置阅读：无。这是整本教材的第一篇。
>
> 读完后你应该能回答：
> - 一个 pygame 游戏从启动到退出，中间到底发生了什么？
> - 为什么 `import pygame` 要写在文件中间，而不是最上面？
> - `clock.tick(60)` 到底做了什么？`dt` 为什么还要限制最大值？
> - `SDL_IME_SHOW_UI=1` 是干什么的？为什么必须在初始化前设置？
> - 想加一个"按 P 暂停"的功能，应该改这里还是改 `world.py`？

---

## 0. 一句话定位

**`main.py` 只负责"把游戏跑起来"：解析参数、开窗口、初始化输入、进入主循环、关窗口。它不负责画地图，也不负责角色怎么走——那些都在 `game/` 里。**

一个常见的误解是"主循环里应该写游戏逻辑"。这个项目故意反过来：主循环只做四件事，逻辑全部委托给 `World`。

```python
world.handle_event(event)   # 键被按下时怎么办
world.update(dt, keys)      # 这一帧世界怎么变
world.draw(screen)          # 这一帧世界长什么样
pygame.display.flip()       # 把画好的这一帧显示出来
```

记住这四行，你就抓住了 `main.py` 的全部。

---

## 1. 它在整个游戏里的位置

```
操作系统
  │  双击 run.bat / 输入 python main.py
  ▼
main.py
  ├─ argparse            读命令行参数
  ├─ pygame.init()       初始化显示、字体、音频
  ├─ prepare_input()     平时关掉中文输入法（见第 13 篇）
  ├─ World()             创建地图、角色、对话引擎（见第 12 篇）
  └─ while running:      每秒 60 次
        ├─ 事件 ────────► world.handle_event()
        │                  （自由输入框打开时，TEXTINPUT/TEXTEDITING 也走这里）
        ├─ 更新 ────────► world.update()
        └─ 绘制 ────────► world.draw()
```

输入框打开时，`DialogueBox.open_input()` 会临时调用 `enable_ime()` 把输入法挂回来，发送、取消或关闭对话框后再 `disable_ime()`；`main.py` 里的 `WINDOWFOCUSGAINED → detach_ime()` 在输入期间会自动 no-op。

`main.py` 是唯一直接和"操作系统窗口"打交道的地方。`World` 及以下的所有模块，都假设"屏幕已经存在"，不关心窗口是怎么创建的。

这种分工的好处：**你想把游戏嵌到别的程序里，只需要换掉 `main.py`，`game/` 一行都不用改。**

---

## 2. 读之前必须懂的 4 个概念

### 2.1 入口点（entry point）

Python 文件被直接运行时，`__name__` 等于 `"__main__"`；被别的文件 `import` 时，`__name__` 是模块名。

所以文件末尾这样写：

```python
if __name__ == "__main__":
    sys.exit(main())
```

意思是：**只有"直接运行 main.py"才启动游戏；别人 import 它时不会自动开窗口。** 测试、工具脚本都依赖这个约定。

### 2.2 主循环（game loop）

游戏和普通脚本最大的区别：普通脚本从上到下执行完就结束，游戏要一直重复"收事件 → 更新 → 画"直到你退出。

一次循环叫一**帧**。60 FPS 就是每秒循环 60 次。

### 2.3 事件（event）与按键状态（key state）

pygame 有两种获取输入的方式，用途不同：

| 方式 | 适合 | 本作用在哪 |
| --- | --- | --- |
| `pygame.event.get()` | "刚按下"的瞬间：开关对话框、退出 | `handle_event` |
| `pygame.key.get_pressed()` | "正按着"的持续状态：走路 | `Player.update` |

`World.handle_event` 处理的是**边沿**（按下的那一刻），`Player.update` 处理的是**电平**（一直按着）。混用会导致"按一下走一步"或者"按一次触发十次"。

### 2.4 `dt`：为什么移动要乘时间

如果每帧固定移动 5 像素，60 FPS 的电脑一秒走 300 像素，30 FPS 的电脑只走 150 像素——同一份代码，速度不一样。

正确做法是"每秒走 165 像素"：

```python
self.x += speed * dt      # dt 是这一帧的秒数
```

所以 `dt` 必须由主循环算出来，传给 `update`。

---

## 3. 代码地图

| 行号 | 内容 | 一句话 |
| --- | --- | --- |
| 1–21 | 模块 docstring | 运行方式、参数、按键说明（含 `T` / `Enter` 自由输入） |
| 32–40 | 顶部环境变量 | 必须在 `import pygame` 之前设置；含 `SDL_IME_SHOW_UI=1` |
| 43–62 | `parse_args()` | 定义 `--offline` / `--screenshot` / `--dialogue` |
| 65–96 | `main()` 前半 | 参数 → 环境变量 → 延迟导入 → 开窗口 → `prepare_input()` → 建 World |
| 98–105 | 截图分支 | 无窗口渲染一帧后退出 |
| 107–142 | 启动提示 + 游戏主循环 | 打印后端/输入法状态；计时、事件、更新、绘制、翻页 |
| 144–145 | 收尾 | `pygame.quit()`，返回 0 |
| 148–149 | 入口保护 | 直接运行才启动 |

---

## 4. 逐段讲解

### 4.1 第 1–21 行：文档字符串也是说明书

```python
"""渔夫小镇 · Pygame 本地版入口。

运行：
    python main.py

可选参数：
    python main.py --offline                 强制本地模板，不调用 DeepSeek
    python main.py --screenshot shot.png     不开窗口，保存一张截图后退出
    ...
按键：
    ...
    1 / 2 / 3       选择对话话题
    4 / Esc         结束对话
    T / Enter       在对话中打开自由输入（Enter 发送，Esc 取消，Backspace 删除）
    ...
"""
```

这段字符串不是注释，而是模块的 `__doc__`。作用有三个：

1. 你在编辑器里把鼠标悬停在 `import main` 上时能看到它；
2. `python -c "import main; help(main)"` 能直接打印；
3. 新人打开仓库，第一眼就知道怎么跑。

**写文档字符串的诀窍：写"怎么用"，不要写"这是什么"。** 这里列了命令和按键，比"这是主模块"有用一百倍。

### 4.2 第 32–40 行：为什么环境变量要写在 import 之前

```python
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_IME_SHOW_UI", "1")
```

这两个变量是给 SDL / pygame **创建窗口时**读的：

- `PYGAME_HIDE_SUPPORT_PROMPT`：不打印那句 "Hello from the pygame community"；
- `SDL_IME_SHOW_UI=1`：允许显示系统原生输入法候选框。SDL 文档里这个提示默认是 `"0"`（不显示原生候选列表）；如果保持默认，即使输入法已经挂回来，Windows 候选框也看不到。

为什么现在要设成 `1` 又不会让平时移动时弹出候选框？因为输入法是"按需开关"的：启动时 `prepare_input()` 已经把输入法从窗口摘掉；只有对话框按 `T` / `Enter` 打开自由输入框时，`enable_ime()` 才把输入法挂回来，这时候选框才会跟着输入框出现。输入法的完整处理在第 13 篇。

关键点：**必须在 `import pygame` 之前设置。** pygame / SDL 在初始化时就会读这些变量并创建状态；等你导入完甚至创建完窗口再设，已经晚了。

这就是为什么第 79 行才 `import pygame`——不是作者忘了放顶部，而是故意的"延迟导入"。

`setdefault` 而不是 `=`，表示"用户如果自己在系统里设了，就尊重用户的值"。

> **常见错误**：把 `import pygame` 挪到文件顶部"整理一下"。结果 `--screenshot` 在 CI 上仍然尝试打开真实窗口，直接报错；`SDL_IME_SHOW_UI=1` 也可能因为设置太晚而不生效。

### 4.3 第 43–62 行：命令行参数

```python
parser.add_argument("--offline", action="store_true", ...)
parser.add_argument("--screenshot", metavar="PATH", ...)
parser.add_argument("--dialogue", action="store_true", ...)
```

`action="store_true"` 表示这是个开关：出现就是 `True`，不出现就是 `False`。
`metavar="PATH"` 只影响 `--help` 里的显示，让帮助信息写成 `--screenshot PATH` 而不是 `--screenshot SCREENSHOT`。

三个参数对应三种使用场景：

| 参数 | 场景 | 副作用 |
| --- | --- | --- |
| `--offline` | 没网 / 不想花钱 | 设 `FISHERMAN_OFFLINE=1` |
| `--screenshot` | 写 README、CI 检查画面 | 用 dummy 驱动，不开真窗口 |
| `--dialogue` | 截图时顺便展示对话框 | 只和 `--screenshot` 搭配 |

### 4.4 第 68–75 行：参数如何变成环境变量

```python
if args.offline:
    os.environ["FISHERMAN_OFFLINE"] = "1"

if args.screenshot:
    os.environ["SDL_VIDEODRIVER"] = "dummy"
    os.environ["SDL_AUDIODRIVER"] = "dummy"
```

这里用的是 `=` 而不是 `setdefault`：**命令行参数的优先级最高，用户明确要求离线，就必须离线。**

`SDL_VIDEODRIVER=dummy` 是 SDL 的"无显示驱动"：所有绘制照常发生，但不创建真实窗口。所以截图能在没有显示器的服务器上跑。

> **为什么 `--offline` 不能直接传给 `DialogueEngine`？**
> 因为 `DialogueEngine` 在 `World()` 里创建，而 `World` 在 `import` 之后才创建。用环境变量做"进程级开关"，可以让创建顺序和参数解析顺序解耦。

### 4.5 第 77–96 行：延迟导入与初始化

```python
import pygame

from game.platform_input import detach_ime, prepare_input
from game.world import World
from settings import FPS, SCREEN_HEIGHT, SCREEN_WIDTH

pygame.init()
pygame.display.set_caption("渔夫小镇 · Pygame 本地版")
screen = pygame.display.set_mode((SCREEN_WIDTH, SCREEN_HEIGHT))
ime_detached = prepare_input()
clock = pygame.time.Clock()

world = World()
```

顺序不能乱：

1. **先 `pygame.init()`**：初始化字体、显示、事件系统；
2. **再 `set_mode()`**：创建窗口，返回一个代表屏幕的 `Surface`；
3. **再 `prepare_input()`**：它要拿到窗口句柄才能摘掉输入法（第 13 篇）；
4. **最后 `World()`**：地图预渲染要用 `convert()`，而 `convert()` 需要已存在的显示 Surface。

如果先 `World()` 再 `set_mode()`，会报 "cannot convert without video mode" 之类的错。**这就是"初始化顺序"在图形程序里格外重要的原因。**

`pygame.time.Clock()` 此时只是创建对象，真正的计时发生在循环里的 `tick()`。

### 4.6 第 98–105 行：截图模式为什么在循环之前返回

```python
if args.screenshot:
    world.prepare_screenshot(with_dialogue=args.dialogue)
    world.draw(screen)
    pygame.image.save(screen, args.screenshot)
    pygame.quit()
    print(f"截图已保存：{args.screenshot}")
    return 0
```

截图只需要**一帧**，不需要循环。所以它在进入 `while` 之前就 `return` 了。

`prepare_screenshot` 做的事：推进一次 `update`（让摄像机、动画到位）、把镜头对准玩家、可选地打开对话框。然后 `draw` 一次，存盘。

这种"渲染一帧就退出"的模式非常适合：

- README 里的截图自动更新；
- CI 里检查"游戏至少能画出东西"；
- 没有显示器的服务器上验证改动。

> **注意**：截图模式下 `prepare_input()` 也会执行。在 dummy 驱动下拿不到真实窗口句柄，函数会安全地返回 `False`，不会崩——这是第 13 篇里"失败也不影响游戏"的设计。

### 4.7 第 118–142 行：主循环的四步

```python
running = True
while running:
    dt = min(clock.tick(FPS) / 1000.0, 0.05)

    for event in pygame.event.get():
        if event.type == pygame.WINDOWFOCUSGAINED:
            detach_ime()
            continue
        if world.handle_event(event) == "quit":
            running = False
            break

    if not running:
        break

    keys = pygame.key.get_pressed()
    world.update(dt, keys)
    world.draw(screen)
    pygame.display.flip()
```

一行一行看：

**① `clock.tick(FPS)`**
它会"睡"到下一帧该开始的时间，保证不超过 60 FPS；返回值是**距离上一帧的毫秒数**。除以 1000 变成秒，就是 `dt`。

**② `min(..., 0.05)`**
为什么要限上限？如果你拖动窗口、切到别的程序、电脑卡了一下，`tick` 可能返回 800 毫秒。此时 `dt=0.8`，角色一帧移动 `165 * 0.8 = 132` 像素，直接穿过墙。
限制到 0.05 秒（相当于最低 20 FPS 的步长），宁可"慢一下"，也不让物理穿墙。

**③ 事件循环**
`pygame.event.get()` 返回这一帧发生的所有事件（按键、关窗、鼠标……）。
`WINDOWFOCUSGAINED` 是"窗口重新获得焦点"：切回来时 SDL 可能把输入法挂回去，所以再摘一次。如果此刻自由输入框正开着，`platform_input._text_input_active` 为真，`detach_ime()` 会直接返回 `False`，不会把正在打字的输入法摘掉。
`world.handle_event` 返回 `"quit"` 时，把 `running` 设为 `False` 并 `break` 出事件循环。主循环把**所有事件**（包括 `TEXTINPUT` / `TEXTEDITING`）都交给 `world.handle_event`，由 `World` 在对话框打开时分发给 `DialogueBox`；这里不需要为文字输入单开分支。

**④ `if not running: break`**
必须再判断一次。因为 `break` 只跳出了 `for`，如果不再判断，这一帧还会继续 `update/draw` 一次。

**⑤ `keys = pygame.key.get_pressed()`**
返回一个类似列表的对象，用 `keys[pygame.K_w]` 取"W 现在是否按着"。它每帧都要重新取，不能缓存。

**⑥ `update → draw → flip`**
先更新世界状态，再画到屏幕 Surface，最后 `flip()` 把后台缓冲显示出来。**没有 `flip()`，你画的永远是上一帧。**

> **常见错误**：把 `world.draw` 写在 `world.update` 前面。画面会永远慢一帧，快速移动时看起来"角色和碰撞不同步"。

### 4.8 第 144–149 行：收尾

```python
pygame.quit()
return 0
```

`pygame.quit()` 释放显示、字体、音频资源。在真实项目里还应该保存存档、关闭日志文件；本作的日志是"每次对话立即追加"，所以不需要额外收尾。

`sys.exit(main())` 把返回值交给操作系统：`0` 表示正常退出。脚本、CI 都靠这个判断成功失败。

---

## 5. 关键函数逐个拆

### `parse_args() -> argparse.Namespace`

- **输入**：`sys.argv`（自动读取）
- **输出**：一个对象，有 `.offline`、`.screenshot`、`.dialogue` 三个属性
- **副作用**：遇到 `--help` 会打印帮助并退出
- **边界**：`--screenshot` 不带路径时 `args.screenshot` 是 `None`，不是空字符串

### `main() -> int`

- **职责**：整个进程的生命周期
- **返回**：`0` 正常；异常时会直接抛栈（本作没有捕获顶层异常，因为开发期需要看到真实错误）
- **不负责**：任何游戏规则。你在这里找不到"玩家走多快""NPC 说什么"

这一点值得记住：**入口文件越薄，项目越好测。** `main.py` 只有 149 行，几乎没有逻辑，所以测试可以直接构造 `World`，不用启动窗口。

---

## 6. 和其他文件怎么配合

| 方向 | 文件 | 约定 |
| --- | --- | --- |
| 我调用 | `settings.py` | 只取 `FPS / SCREEN_WIDTH / SCREEN_HEIGHT` |
| 我调用 | `game/platform_input.py` | `prepare_input()` 必须在 `set_mode()` 之后；焦点事件里调 `detach_ime()`（输入中会自动 no-op） |
| 我调用 | `game/world.py` | 只通过 `handle_event / update / draw` 三个方法；`handle_event` 接收所有事件（含 `TEXTINPUT` / `TEXTEDITING`） |
| 我被谁调用 | 无 | 它是进程的起点 |
| 环境变量契约 | `dialogue_engine.py` | 读取 `FISHERMAN_OFFLINE` |
| 环境变量契约 | SDL | 读取 `SDL_VIDEODRIVER`、`SDL_AUDIODRIVER`、`SDL_IME_SHOW_UI`（默认设 `1` 以显示输入法候选框） |

**接口只有三个方法**，这意味着你可以写一个假的 World 来测试主循环，或者把 World 换成另一个场景，`main.py` 不用改。

---

## 7. 怎么调试这个文件

| 想看什么 | 怎么做 |
| --- | --- |
| 每帧到底多长 | 在循环里 `print(dt)`，正常应该在 `0.016` 左右 |
| 有没有掉帧 | 按 `F3`，左下角显示 FPS |
| 窗口创建失败 | 看控制台第一行报错；多半是 SDL 驱动或显示器问题 |
| 画面不刷新 | 检查 `pygame.display.flip()` 是否还在 |
| 输入法有没有摘掉 | 启动时控制台会打印"输入法：已从游戏窗口分离" |

临时加日志时，建议只打印**变化**，不要每帧打印：

```python
if world.near_npc and world.near_npc is not last_npc:
    print("靠近了：", world.near_npc.name)
```

否则 60 行/秒会把控制台刷爆，也会拖慢游戏。

---

## 8. 动手改一改

### 练习 1（简单）：改窗口标题

把 `pygame.display.set_caption(...)` 改成你自己的名字，运行确认标题栏变化。

### 练习 2（中等）：加一个"按 P 暂停"

只在 `main.py` 里做，不动 `World`：

```python
paused = False
...
for event in pygame.event.get():
    if event.type == pygame.KEYDOWN and event.key == pygame.K_p:
        paused = not paused
        continue
    ...

if not paused:
    world.update(dt, keys)
world.draw(screen)
pygame.display.flip()
```

思考：暂停时 `dt` 还在累计吗？`world.draw` 还需要画吗？为什么？

### 练习 3（进阶）：让 `--screenshot` 支持指定帧数

现在的截图只画一帧，所以动画永远在第 0 帧。试着加一个 `--frames N` 参数：先 `update` N 次再截图。你会遇到"没有真实时间流逝，`dt` 该给多少"的问题——这正是第 10 篇动画时间累积要解决的事。

---

## 9. 自测题

**Q1.** 为什么 `import pygame` 不放在文件最上面？

<details>
<summary>答案</summary>

因为 `--screenshot` 需要在导入 pygame **之前**设置 `SDL_VIDEODRIVER=dummy`。pygame 在导入时就会初始化部分 SDL 状态，之后再设环境变量就不生效了。同理，`SDL_IME_SHOW_UI=1` 也要提前设置，否则 SDL 创建窗口时按默认 `"0"` 处理，Windows 系统候选框不会显示。

</details>

**Q2.** `dt` 为什么要有 `0.05` 的上限？

<details>
<summary>答案</summary>

防止卡顿后单帧时间过大，导致角色一步跨过墙（穿模）。限制上限等于限制单帧最大位移，牺牲一点"追帧"换取碰撞可靠。

</details>

**Q3.** `break` 跳出事件循环后，为什么还要 `if not running: break`？

<details>
<summary>答案</summary>

`break` 只跳出 `for`，不跳出 `while`。如果不额外判断，这一帧仍会执行 `update/draw/flip`，窗口关闭后还可能操作已释放的 Surface。

</details>

**Q4.** 主循环里为什么先 `update` 再 `draw`？

<details>
<summary>答案</summary>

`draw` 读取的是世界状态（角色位置、动画帧、对话框文字）。先更新再画，画出来的才是"这一帧的最新状态"；反过来会永远慢一帧。

</details>

**Q5.** 如果我想把游戏改成 1280×720，最少要改哪里？`main.py` 需要改吗？

<details>
<summary>答案</summary>

只改 `settings.py` 里的 `SCREEN_WIDTH / SCREEN_HEIGHT`。`main.py` 只是把这两个值传给 `set_mode`，不用改。摄像机、UI 的边界计算也都读这两个常量——这正是把常量集中到 `settings.py` 的好处。

</details>

---

## 10. 一页速查

```text
main.py 的职责：启动 + 循环，不含游戏规则

启动顺序：
  环境变量 → import pygame → init → set_mode → prepare_input → World

主循环：
  dt = min(clock.tick(60)/1000, 0.05)
  事件 → world.handle_event
  按键 → world.update(dt, keys)
  绘制 → world.draw + display.flip

三种模式：
  正常       python main.py
  强制离线   python main.py --offline
  截图       python main.py --screenshot shot.png [--dialogue]

记住：
  - 环境变量必须在 import pygame 前设（含 SDL_IME_SHOW_UI=1）
  - dt 限 0.05 防穿墙
  - 先 update 后 draw
  - World 只暴露 handle_event / update / draw
  - 自由输入框打开时 TEXTINPUT/TEXTEDITING 也经 world.handle_event 分发
```

下一篇：[`settings.py`](02-settings.md)——所有你能调的数字都在那里。
