# 渔夫小镇 · 逐文件代码讲解

> 这不是 API 手册，而是一本"陪你读代码"的教材。
>
> 目标很具体：**一个只学过 Python 基础语法、没写过游戏的人，能从 `main.py` 一路读到 `tests/`，并且知道每个文件为什么存在、删掉它会坏在哪里。**

---

## 这份教材和"AI 自动生成的注释"有什么区别

自动生成的注释通常只回答一个问题：

> 这一行代码做了什么？

但读一个项目真正卡住你的，往往是另外四个问题：

| 你真正会问的 | 本教材怎么回答 |
| --- | --- |
| 这个文件为什么存在？能不能删？ | 每个文件开头都有"一句话定位"和"删掉会怎样" |
| 它和别的文件怎么配合？ | 有数据流图和"谁调用我 / 我调用谁" |
| 这段代码为什么这样写，而不是那样写？ | 讲清取舍：性能、手感、成本、可测试性 |
| 我改了这里，会发生什么？ | 每篇都有"动手改一改"和"常见错误" |

所以每一篇都不是"函数列表"，而是**带着你走一遍作者的思路**。

---

## 怎么用这份教材

### 路线 A：第一次读这个项目（推荐）

按顺序读，不要跳：

```
01 main.py            先看游戏是怎么启动、怎么一帧一帧跑起来的
02 settings.py        所有可以调的数值都在这
03 characters/model.py 角色数据长什么样（数据契约）
04 data.py            四位居民的具体设定
05 llm.py             怎么和 DeepSeek 说话，以及没网时怎么兜底
06 dialogue_engine.py 成本闸门、日志、线程安全
07 game/art.py        所有像素画都是代码画的
08 game/tilemap.py    地图、碰撞、可达性
09 game/camera.py     镜头为什么不会跑出地图
10 game/sprites.py    角色怎么移动、怎么动画、怎么碰撞
11 game/ui.py         HUD、对话框、打字机
12 game/world.py      ★ 把所有东西组装起来的地方
13 game/platform_input.py 中文输入法为什么会"吃掉"按键
14-16 tests/          怎么用测试防止自己改坏地图和对话
17 __init__.py        包里那个空文件到底是干什么的
18 game/sprite_stack.py  Sprite Stack：把 2D 贴图挤出厚度
19 tests/test_sprite_stack.py  怎么用测试锁住堆叠几何与地图接入
```

`game/world.py` 是**最值得精读**的一篇：读完它，你就知道一帧画面是怎么从数据变成像素的。

### 路线 B：我只想改地图

```
02 settings.py → 08 game/tilemap.py → 10 game/sprites.py（碰撞）→ 14 test_map.py
```

### 路线 C：我只想改对话 / 接自己的模型

```
03 characters/model.py → 04 data.py → 05 llm.py → 06 dialogue_engine.py → 15 test_dialogue.py
```

### 路线 D：我只想看 Sprite Stack 视觉原型

```
07 game/art.py（包装）→ 08 game/tilemap.py（开关与放置）→ 18 game/sprite_stack.py（算法）→ 19 test_sprite_stack.py（契约）
```

---

## 每篇的统一结构

为了让你形成稳定的阅读预期，19 篇讲解都按同样的骨架写：

| 小节 | 作用 |
| --- | --- |
| 0. 一句话定位 | 30 秒判断这个文件管什么 |
| 1. 它在整个游戏里的位置 | 数据流图，谁调用它、它调用谁 |
| 2. 读之前必须懂的 N 个概念 | 不然后面每行都看不懂 |
| 3. 代码地图 | 一张表：从第几行到第几行在干什么 |
| 4. 逐段讲解 | 核心部分，带"为什么"和"改成别的会怎样" |
| 5. 关键函数逐个拆 | 签名、参数、返回、边界情况 |
| 6. 和其他文件的配合 | 接口与约定 |
| 7. 怎么调试 | F3、print、测试、日志分别看什么 |
| 8. 动手改一改 | 3 个由易到难的练习 |
| 9. 自测题 | 5 题，答案折叠起来，先自己想 |
| 10. 一页速查 | 忘了的时候只翻这一节 |

---

## 文件清单

难度是"读懂它需要的背景知识"，不是代码长度。

| # | 文件 | 行数 | 难度 | 一句话 | 讲解 |
| --- | --- | ---: | --- | --- | --- |
| 01 | `main.py` | 149 | ★☆☆☆☆ | 启动游戏、跑主循环、处理退出 | [01-main.md](01-main.md) |
| 02 | `settings.py` | 176 | ★☆☆☆☆ | 所有常量：窗口、速度、颜色、字体、立绘目录、成本 | [02-settings.md](02-settings.md) |
| 03 | `characters/model.py` | 137 | ★★☆☆☆ | 角色的数据结构（dataclass） | [03-characters-model.md](03-characters-model.md) |
| 04 | `data.py` | 429 | ★☆☆☆☆ | 四位居民的人设内容 | [04-data.md](04-data.md) |
| 05 | `llm.py` | 756 | ★★★☆☆ | 拼 prompt、发 HTTP、离线模板 | [05-llm.md](05-llm.md) |
| 06 | `dialogue_engine.py` | 366 | ★★★☆☆ | 对话流程、可选冷却、日志 | [06-dialogue_engine.md](06-dialogue_engine.md) |
| 07 | `game/art.py` | 701 | ★★★★☆ | 用矩形和圆画出所有像素图（含 Sprite Stack 包装） | [07-game-art.md](07-game-art.md) |
| 08 | `game/tilemap.py` | 731 | ★★★★☆ | 地形、建筑、碰撞、BFS 可达性（含堆叠开关与放置） | [08-game-tilemap.md](08-game-tilemap.md) |
| 09 | `game/camera.py` | 79 | ★★☆☆☆ | 镜头跟随、边界钳制、取整防抖 | [09-game-camera.md](09-game-camera.md) |
| 10 | `game/sprites.py` | 245 | ★★★☆☆ | 移动、朝向、脚底碰撞盒、动画 | [10-game-sprites.md](10-game-sprites.md) |
| 11 | `game/ui.py` | 1025 | ★★★☆☆ | HUD、大立绘对话框、打字机、自由输入框、历史记录 | [11-game-ui.md](11-game-ui.md) |
| 12 | `game/world.py` | 419 | ★★★★★ | 把地图/角色/UI/线程组装成场景 | [12-game-world.md](12-game-world.md) |
| 13 | `game/platform_input.py` | 169 | ★★★☆☆ | 处理中文输入法"吃键"，并按需开关输入法 | [13-game-platform_input.md](13-game-platform_input.md) |
| 14 | `tests/test_map.py` | 73 | ★★☆☆☆ | 地图保险丝：路必须通 | [14-tests-test_map.md](14-tests-test_map.md) |
| 15 | `tests/test_dialogue.py` | 204 | ★★☆☆☆ | 对话保险丝：不花冤枉钱、prompt 不重复、离线回复不模板腔 | [15-tests-test_dialogue.md](15-tests-test_dialogue.md) |
| 16 | `tests/test_input.py` | 284 | ★★☆☆☆ | 输入法开关状态机 + 自由输入框 + 立绘/截断测试 | [16-tests-test_input.md](16-tests-test_input.md) |
| 17 | `characters/__init__.py`<br>`game/__init__.py` | 各 1 | ★☆☆☆☆ | 为什么这里只有一行 | [17-package-init.md](17-package-init.md) |
| 18 | `game/sprite_stack.py` | 254 | ★★★☆☆ | Sprite Stack：多层剪影合成、尺寸与放置偏移公式 | [18-sprite-stack.md](18-sprite-stack.md) |
| 19 | `tests/test_sprite_stack.py` | 254 | ★★☆☆☆ | 堆叠保险丝：几何、缓存、底边 `base_y` 与碰撞不变 | [19-tests-test_sprite_stack.md](19-tests-test_sprite_stack.md) |

> 行数以当前工作区源码为准；所有 `.py:行号` 与行号表都已按最新源码重映射。
> 当前共 20 个 `.py` 文件（含 4 个测试与 2 个 `__init__.py`），由 19 篇讲解覆盖：第 17 篇同时讲两个包的 `__init__.py`，第 18–19 篇是 Sprite Stack 视觉原型及测试。
>
> **Sprite Stack 原型范围**：只有 `game/art.py`、`game/tilemap.py`、`game/world.py`（仅注释）与新增的 `game/sprite_stack.py` / `tests/test_sprite_stack.py` 参与；游戏内只对海生船屋和 `(16, 17)` 的树开启堆叠，其余建筑/树保留普通 2D 贴图便于对比。`characters/`、`data.py` 与 `dialogue_engine.py` 不导入 pygame，事件契约仍严格为 `{speaker, text, time}`。

---

## 先跑起来，再读代码

读代码最有效的前置动作是：**先玩两分钟，再按 F3 看碰撞盒。**

```powershell
cd C:\Users\qqh\PygameFishmanTown
.\.venv\Scripts\python main.py
```

你会看到：

- 一个 960×640 的窗口，标题是"渔夫小镇 · Pygame 本地版"；
- 控制台打印当前对话后端（没有 Key 时是"离线模板"）；
- 按 `WASD` 能走，按 `E` 能和居民说话（`1/2/3` 选话题，`T` / `Enter` 打自由输入），按 `F3` 会多出一层红/黄/绿线框。

这层线框就是后面 08、10 两篇的主角：**红的不能走，黄的是 NPC 的脚，绿的是你的脚。**

---

## 术语表（读之前扫一眼）

| 术语 | 在这里是什么意思 |
| --- | --- |
| **Surface** | pygame 里的一张"画布/图片"，所有东西最后都 `blit` 到屏幕上 |
| **Rect** | 带 x/y/宽/高的矩形，既用来画，也用来做碰撞 |
| **blit** | 把一张 Surface 贴到另一张上，相当于"盖章" |
| **sprite** | 游戏里的一个可视对象（角色、树、建筑） |
| **hitbox / 碰撞盒** | 真正参与碰撞的矩形；本作里角色只有"脚"参与 |
| **base_y** | 物件底边的 y 坐标，用来决定谁挡住谁；Sprite Stack 合成图也沿用同一个 `base_y` |
| **Sprite Stack** | 把同一轮廓的多层剪影错位叠成一张更大的贴图，用少量启动成本换 2.5D 厚度感 |
| **dt** | 这一帧花了多少秒；所有移动都乘 dt，换电脑速度不变 |
| **FPS** | 每秒帧数，本作锁 60 |
| **BFS** | 广度优先搜索，用来判断"从出生点能不能走到 NPC" |
| **降级（fallback）** | 在线方案失败时自动改用本地方案，游戏不中断 |
| **token** | 大模型计费单位；本作默认完全不消耗 |
| **thread / 线程** | 让网络请求在后台跑，窗口不卡住 |
| **queue** | 线程安全的队列，后台线程把结果放进去，主线程取出来 |
| **JSONL** | 一行一个 JSON 的日志格式，适合追加写 |
| **dataclass** | Python 自带的数据类，自动生成 `__init__`、`__repr__` |

---

## 读完一篇后，怎么检验自己真的懂了

每篇末尾都有自测题，但更硬的检验是下面三件事：

1. **合上文档，用一句话说出这个文件的职责**，以及它依赖谁、被谁依赖。
2. **改一个数值，预测结果，再运行验证**。例如把 `PLAYER_SPEED` 从 165 改成 60，角色应该明显变慢，但动画频率不变。
3. **故意改坏，看谁会报错**。例如把某个 NPC 站位挪进河里，`tests/test_map.py` 应该失败。

第 3 条最重要：**一个项目里"谁会因为什么而失败"，就是它的架构。**

---

## 约定

- 代码块里的 `...` 表示省略了无关行，不是语法。
- 行号引用形如 `tilemap.py:653`，指 `game/tilemap.py` 第 653 行（当前为 `rect_walkable` 的定义行）。
- "删掉会怎样"是思想实验，不是建议你真的删。
- 所有命令都在仓库根目录 `C:\Users\qqh\PygameFishmanTown` 下执行。
- 如果你想边读边改，先 `git switch -c study` 开一个分支，改坏了随时 `git checkout .`。

---

## 配套材料

| 文档 | 用途 |
| --- | --- |
| [`../学习笔记.md`](../学习笔记.md) | 按"概念"组织的笔记（碰撞、排序、线程、成本），适合当复习提纲 |
| [`../../README.md`](../../README.md) | 安装、运行、操作、常见问题 |
| 本目录 | 按"文件"组织的教材，适合第一次通读代码 |
