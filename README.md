# 渔夫小镇 · Pygame 本地版

一个用 **pygame** 写的 2D 像素小游戏，可以直接在自己的电脑上跑，不依赖浏览器、服务器或数据库。

你扮演一个刚来镇上的渔夫，可以沿着土路和木桥散步，走到四位居民身边按 `E` 聊天。
每个人都有自己的房子或船，聊天内容会带上他们的心情、目标和最近的经历。

![游戏画面](docs/images/overview.png)

---

## 目录

- [逐文件教学教案（简明版）](docs/逐文件教案/README.md)
- [这个项目能做什么](#这个项目能做什么)
- [三步跑起来](#三步跑起来)
- [操作方式](#操作方式)
- [四位居民](#四位居民)
- [对话后端：默认不花钱](#对话后端默认不花钱)
- [想接 DeepSeek 时怎么配](#想接-deepseek-时怎么配)
- [项目结构](#项目结构)
- [建议的阅读顺序](#建议的阅读顺序)
- [逐文件代码讲解（教材级）](docs/代码讲解/README.md)
- [运行测试](#运行测试)
- [美术素材（新主地图，待接入）](#美术素材新主地图待接入)
- [截图模式](#截图模式)
- [常见问题](#常见问题)

---

## 这个项目能做什么

- **一张完整的小镇地图**：海、沙滩、纵向河流、横向主路、跨河石桥、伸进海里的木栈桥，以及树、栅栏、石头、建筑和船。
- **Sprite Stack（精灵堆叠）小原型**：启动时把海生船屋和出生点附近 `(16, 17)` 的那棵树预渲染成多层剪影合成图，让 2D 贴图看起来有厚度；其余建筑和树保留普通 2D 贴图，方便同屏对比。运行时仍是一张 `Surface`、一次 `blit`，`base_y` 排序和碰撞完全不变。
- **可以走动的玩家**：WASD / 方向键四向移动，脚底碰撞盒负责撞墙，上半身可以叠在树木和建筑前后。
- **四位有住处的居民**：船屋、鱼摊、修船棚、画室，各自站在自己的地盘附近。走近会转头看你。
- **可交互的对话**：按 `E` 打开对话框，按 `1/2/3` 选择话题，按 `4` 或 `Esc` 离开；也可以按 `T` / `Enter` 打开输入框，**自由打字聊天**（支持中文输入法）。
- **RPG 式大立绘对话框**：四位居民都有透明背景半身立绘，人物从半透明对话框左侧探出来。
- **不联网也能玩**：没有 API Key 时自动使用本地模板生成台词，0 费用。
- **花多少钱看得见**：右上角显示当前是 DeepSeek 在线还是离线模板；有 Key 时默认每次对话都真实调用，也可以设置冷却间隔来控制花费。
- **对话记录**：按 `H` 查看最近聊过什么，记录会追加写入 `logs/dialogue.jsonl`。

> 场景、树、船、房子和地图上的像素小人由 `game/art.py` 里的函数一块块画出来；
> Sprite Stack 的通用合成算法在 `game/sprite_stack.py`；
> 对话框里的大立绘是外部生成的透明 PNG，放在 `assets/portraits/` 下。
> 新主地图（96×64 格）的底图、建筑、道具和角色素材已经预处理并放在 `assets/` 下，见[美术素材（新主地图，待接入）](#美术素材新主地图待接入)。

---

## 三步跑起来

下面的命令都在 **项目根目录**（能看到 `main.py` 的那一层）执行。
Windows 用 PowerShell；macOS / Linux 把 `.venv\Scripts\python` 换成 `.venv/bin/python` 即可。

### 第 1 步：确认 Python 版本

```powershell
python --version
```

应该看到 `Python 3.10` 或更高版本（本项目在 3.12 上开发）。
如果提示找不到 `python`，先安装 Python，并在安装时勾选 “Add Python to PATH”。

### 第 2 步：创建虚拟环境并安装 pygame

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install --upgrade pip
.\.venv\Scripts\pip install -r requirements.txt
```

最后一条命令会安装 `pygame`。网络慢的话可以换国内镜像：

```powershell
.\.venv\Scripts\pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
```

### 第 3 步：启动游戏

```powershell
.\.venv\Scripts\python main.py
```

**你应该看到**：一个 960×640 的窗口，标题栏写着「渔夫小镇 · Pygame 本地版」。
画面里是一条横贯左右的主路、中间的河和石桥、房子、树、沙滩和最下面的海。
控制台会打印：

```text
========================================================
渔夫小镇 · Pygame 本地版
对话后端：离线模板（没有 API Key）
WASD/方向键移动，E/空格交谈，H 看记录，F3 调试，Esc 退出
========================================================
```

窗口出现后，直接按方向键走两步试试。

> 如果你已经有现成的 Python 环境、不想建虚拟环境，也可以直接 `pip install pygame` 然后 `python main.py`。
> 只是以后装别的包时容易互相影响，所以更推荐虚拟环境。

### 更省事：直接双击

- **第一次**：双击 `setup.bat`，它会自动创建 `.venv` 并安装 pygame。
- **以后**：双击 `run.bat` 启动游戏。

`run.bat` 在出错时会停住窗口，方便你看清报错，不会一闪而过。
这两个脚本只是把上面的命令包了一层，效果完全一样。

---

## 操作方式

| 按键 | 作用 |
| --- | --- |
| `W A S D` / `↑ ↓ ← →` | 上下左右移动 |
| `E` / `空格` | 和身边的居民交谈 |
| `1` `2` `3` | 选择聊天话题（真正触发回复） |
| `T` / `Enter` | 在对话中打开自由输入框，打字聊天 |
| `Enter`（输入框中） | 发送输入的文字 |
| `Esc`（输入框中） | 取消输入，回到选项 |
| `Backspace`（输入框中） | 删除最后一个字符 |
| `4` / `Esc` | 结束当前对话（输入框已打开时先按 Esc 取消输入） |
| `H` | 打开/关闭对话记录 |
| `↑` / `↓` | 在对话记录里滚动 |
| `F3` | 显示碰撞盒、坐标、可达格数等调试信息 |
| `Esc` | 没开对话框时退出游戏 |

小技巧：

- 对话框里出现文字时，直接按数字键会**先显示完整句子**，再按一次才发送，避免没看清就选。
- 按 `T` 或 `Enter` 会在对话框底部打开**自由输入框**：最多 80 个字，可输入任意话题（例如「你最喜欢哪种鱼？」）。
  打开输入框时游戏会自动把 Windows 中文输入法挂回来，候选框会跟着输入框显示；发送、取消或关闭对话框后再自动摘掉，平时 WASD 仍然不会被输入法吃掉。
- 等待回复时界面会显示「正在想…」，这时按 `Esc` 可以先离开，后台请求不会让窗口卡住。自由输入和固定选项共用同一条回复路径，同样受离线降级（以及可选冷却）规则保护。
- 走近居民时，他/她头顶会浮出一个跳动的 `!`，同时屏幕中间提示「按 E 和某某交谈」。

---

## 四位居民

| 居民 | 身份 | 住处 / 地标 | 大致位置 |
| --- | --- | --- | --- |
| 陈海生 | 老渔夫 | 海生船屋 + 「归潮」号 | 地图左下，船屋和沙滩边 |
| 林小满 | 鱼贩 | 小满鱼摊 + 「小满号」 | 主路南侧，鱼摊和码头附近 |
| 阿木 | 修船匠 | 阿木修船棚 | 地图左上，主路北侧 |
| 苏遥 | 画家 | 苏遥画室 + 沙滩画架 | 地图右下，画室和沙滩 |

每个人物数据都在 `data.py` 里，包括性格、说话风格、和其他人的关系、人生经历、当前心情和目标。
本地模板和 DeepSeek prompt 都会读取这些字段，所以换一段人物设定，台词风格也会跟着变。

---

## 对话后端：默认不花钱

游戏启动时会检查环境变量 `DEEPSEEK_API_KEY`：

- **没有 Key**：全部用本地模板，控制台和右上角都会显示「离线模板」，不产生任何请求。
- **有 Key**：默认每次玩家发言都会真实调用 DeepSeek，不会聊到第二句就突然变回模板。

对话与成本规则（都在 `dialogue_engine.py` 里）：

1. 走近时的第一句招呼**永远本地生成**，不调用 API。
2. 默认不限制调用间隔（`DEEPSEEK_MIN_INTERVAL_SECONDS=0`）；想省钱可以把它设成 `600`，这样同一个角色 10 分钟内只真实调用一次。
3. 请求失败、超时、返回空内容时，自动降级为本地模板，游戏继续。

设置过冷却间隔时，上次调用时间会写入 `.cache/api_state.json`，重启游戏后依然生效。
完整对话会追加写入 `logs/dialogue.jsonl`，一行一条 JSON，格式固定为：

```json
{"speaker":"你","text":"今天过得怎么样？","time":"2026-12-10T04:30:00Z"}
```

`speaker / text / time` 三个字段严格固定，方便以后把同一份日志接到 Web 或回放工具。

想强制离线（比如演示时不想产生任何请求）：

```powershell
.\.venv\Scripts\python main.py --offline
```

或者设置环境变量：

```powershell
$env:FISHERMAN_OFFLINE = "1"
.\.venv\Scripts\python main.py
```

---

## 想接 DeepSeek 时怎么配

> 不配也能完整玩，这一步完全可选。

### PowerShell（当前窗口临时生效）

```powershell
$env:DEEPSEEK_API_KEY = "sk-你的key"
.\.venv\Scripts\python main.py
```

### 永久写入用户环境变量

```powershell
[Environment]::SetEnvironmentVariable("DEEPSEEK_API_KEY", "sk-你的key", "User")
```

设置后要**新开一个终端**才会生效。

### 可选配置

| 环境变量 | 默认值 | 作用 |
| --- | --- | --- |
| `DEEPSEEK_API_KEY` / `API_KEY` | 空 | API Key，空则永远离线 |
| `DEEPSEEK_BASE_URL` / `API_BASE` | `https://api.deepseek.com` | 接口地址，也可指向自建代理 |
| `DEEPSEEK_MODEL` | `deepseek-flash` | 模型名 |
| `DEEPSEEK_MIN_INTERVAL_SECONDS` | `0` | 同一角色真实调用的最小间隔；`0` 不限制，想控成本可设 `600` |
| `DEEPSEEK_TIMEOUT_SECONDS` | `20` | 单次请求超时 |
| `FISHERMAN_OFFLINE` / `DEEPSEEK_OFFLINE` | 空 | 设为 `1` 时强制离线 |

配置好后，右上角会显示「DeepSeek 在线 · 模型名」。
对话框标题区右侧还会标出这次是「DeepSeek」还是「本地模板」，以及降级原因（冷却中 / 没有 Key / 请求失败），方便你确认费用来源。

---

## 项目结构

```text
PygameFishmanTown/
├── main.py                 入口：解析参数、初始化 pygame、主循环
├── setup.bat               Windows 一键安装依赖
├── run.bat                 Windows 一键启动游戏
├── settings.py             窗口/地图/速度/颜色/字体等常量
├── data.py                 四位居民的人设数据
├── llm.py                  prompt 拼装、HTTP 请求、本地台词模板
├── dialogue_engine.py      对话流程、可选冷却、日志写入
├── characters/
│   └── model.py            角色的 dataclass 契约（不要随意改字段）
├── assets/
│   ├── portraits/          四位居民的透明 PNG 大立绘（按角色 id 命名）
│   ├── source/             新主地图的 12 张原始大图（只读，运行时不会加载）
│   ├── map/                预处理后的 3072×2048 地面底图（96×64 格）
│   ├── buildings/          切好的 21 栋建筑透明 PNG
│   ├── props/              切好的 38 个道具透明 PNG
│   ├── characters/         5 个角色 × 4 方向 × 3 帧（80×80 画布）
│   └── manifest.json       切片清单：文件名、尺寸、来源 bbox、脚底锚点
├── tools/
│   └── prepare_assets.py   把 assets/source/ 的原始图预处理成上面的素材
├── game/
│   ├── art.py              所有程序化像素画：角色、树、房子、船……（含堆叠包装）
│   ├── sprite_stack.py     Sprite Stack 原型：剪影挤出、合成、尺寸与放置偏移公式
│   ├── tilemap.py          地形、建筑、碰撞、BFS 可达性检查（含堆叠开关与放置）
│   ├── sprites.py          玩家/NPC：移动、朝向、动画、脚底碰撞盒
│   ├── camera.py           摄像机跟随与边界钳制
│   ├── platform_input.py   Windows 输入法按需开关（游戏时摘掉，打字时挂回）
│   ├── ui.py               HUD、大立绘对话框、打字机、自由输入、对话记录
│   └── world.py            把地图、角色、摄像机、UI、引擎组装起来
├── tests/
│   ├── test_map.py         地图连通性、地形特征、碰撞测试
│   ├── test_dialogue.py    离线降级、冷却、日志格式测试
│   ├── test_input.py       输入法开关状态机与自由输入框测试
│   └── test_sprite_stack.py 堆叠几何、缓存、底边锚定与地图接入测试
├── docs/
│   ├── 学习笔记.md          架构与关键概念的详细讲解
│   ├── 代码讲解/            逐文件教材：每个 .py 一篇，带练习和自测题
│   ├── 逐文件教案/          每文件一篇的课堂教案（简明版）
│   └── images/             README 截图
├── logs/                   运行时生成：对话日志
├── .cache/                 运行时生成：API 冷却状态
└── requirements.txt        依赖清单（只有 pygame）
```

---

## 建议的阅读顺序

如果你是为了学习，建议按这个顺序读，每一步都能单独跑起来验证：

1. **`main.py`** — 看清一个 pygame 程序的最小骨架：初始化 → 事件 → 更新 → 绘制 → flip。
2. **`settings.py`** — 所有可调参数集中在这里，先知道有哪些旋钮。
3. **`game/art.py`** — 纯函数画图，理解「Surface 就是一块画布」。
4. **`game/tilemap.py`** — 地形网格 + 碰撞 + 可达性，理解「数据决定地图」。
5. **`game/sprites.py`** — 脚底碰撞盒、轴分离移动、动画帧。
6. **`game/camera.py`** — 世界坐标到屏幕坐标的转换。
7. **`game/ui.py`** — 中文换行、半透明面板、打字机效果。
8. **`game/world.py`** — 把上面所有东西串成一帧画面。
9. **`llm.py` → `dialogue_engine.py`** — 对话逻辑、成本闸门、后台线程。
10. **`game/sprite_stack.py`** — 可选视觉原型：看懂剪影挤出与"只向右上长"的几何约定，以及怎样在不改碰撞/排序的前提下接入堆叠贴图。

更细的概念解释（y 排序、BFS、线程 + 队列、prompt 稳定前缀等）见 [`docs/学习笔记.md`](docs/学习笔记.md)。

### 想逐文件精读？

[`docs/代码讲解/`](docs/代码讲解/README.md) 是一套**按文件组织**的教材：20 个 `.py` 文件各有一篇（两个 `__init__.py` 合讲，共 19 篇），统一包含
“它在整体里的位置 → 代码地图 → 逐段讲解 → 关键函数 → 怎么调试 → 动手改一改 → 自测题”。
建议从 [`01-main.md`](docs/代码讲解/01-main.md) 开始；Sprite Stack 原型见第 18 篇 [`18-sprite-stack.md`](docs/代码讲解/18-sprite-stack.md)。

---

## 运行测试

```powershell
.\.venv\Scripts\python -m unittest discover -s tests -v
```

**你应该看到** 所有用例都是 `ok`，最后一行类似 `Ran 36 tests ... OK`。

测试覆盖：

- 出生点可走；
- 四位居民都能从出生点走到；
- 每位居民都有对应建筑；
- 居民站位不和建筑/船重叠；
- 地图里确实有海、沙滩、草地、树、栅栏；
- 水不可走、越界不可走；
- Sprite Stack 几何：合成画布锚点与绘制顺序、放置偏移保持底边、剪影跟随 alpha 轮廓、非法参数显式报错；
- Sprite Stack 接入：`make_*_stack` 有缓存且尺寸只增加 `(depth-1)*step`；地图里只有海生船屋和 `(16, 17)` 的树使用堆叠贴图，`base_y` 与碰撞矩形不变；
- 离线对话不调用 API，日志严格三字段；
- 默认不加冷却，prompt 不重复当前玩家发言并包含现实世界常识提示；
- 配置冷却间隔后，冷却期内第二次对话不发请求；
- API 失败自动降级；
- 四位居民的立绘素材都能加载并画进对话框；
- 自由输入框：打开输入法 → 收 `TEXTINPUT`/`TEXTEDITING` → `Enter` 发送、`Esc` 取消、`Backspace` 删除、80 字上限；
- 自由输入的提交会经 `World.handle_event` 路由到回复逻辑，提交后输入法被摘掉。

改完地图后一定要跑一次测试，防止不小心把某条路堵死。

---

## 美术素材（新主地图，待接入）

Copilot 生成的新主地图素材已经**全部放到位并预处理完成**，但目前游戏运行时仍然使用 `game/art.py` 里的旧程序化画面（44×38 格），**还没有切换到这些新素材**。这一步是为下一步接入 96×64 主地图做准备。

### 原始图（`assets/source/`，共 12 张）

| 文件 | 尺寸 | 内容 |
| --- | --- | --- |
| `ground_map.png` | 1536×1024 | 纯地形底图：海、沙滩、河与瀑布、三座桥、广场、石阶、码头栈桥、山丘 |
| `buildings_town.png` | 1536×1024 | 6 栋公共建筑：海神庙、镇公所、杂货铺、面包坊、客栈、诊所 |
| `buildings_harbor.png` | 1536×1024 | 7 栋港口建筑：阿木修船棚、海生船屋、仓库、小满鱼摊、鱼市、苏遥画室、灯塔 |
| `buildings_houses.png` | 1536×1024 | 8 栋住宅（品红底） |
| `props_nature.png` | 1536×1024 | 8 棵树、3 簇花丛、3 组岩石 |
| `props_harbor.png` | 1536×1024 | 3 条船 + 木桶、木箱、鱼篮、鱼桶、渔网、缆绳、木桩等 13 件（品红底） |
| `props_town.png` | 1024×1024 | 路灯、长椅、锚形花坛、告示牌、花箱、花盆、石花槽、木推车等 11 件（已修正推车轮子） |
| `char_player.png`、`char_chen_haisheng.png`、`char_lin_xiaoman.png`、`char_amu.png`、`char_su_yao.png` | 1024×1536 | 5 个角色，4 行（下/上/左/右）× 3 列（站立/迈步 A/迈步 B） |

### 预处理脚本

在项目根目录执行：

```powershell
.\.venv\Scripts\python -X utf8 tools\prepare_assets.py
```

脚本只读 `assets/source/`，重新生成下面这些**游戏可直接加载**的素材：

- `assets/map/ground_map.png`：3072×2048（2 倍放大，正好 96×64 格 @32px）；
- `assets/buildings/*.png`：21 栋建筑，透明底、裁到内容、四周留 3px 透明边；
- `assets/props/*.png`：38 个道具，同上；
- `assets/characters/<id>/<direction>_<frame>.png`：`down/up/left/right` × `0/1/2` 共 60 帧，统一缩放到 64px 高、放在 80×80 画布上，脚底对齐 `y = 78`、水平居中；
- `assets/manifest.json`：每个切片的 `id`、中文 `label`、来源图、尺寸、原始 bbox，以及角色帧的脚底锚点 `[40, 78]`。

处理规则：

- **真透明图**（`buildings_town`、`buildings_harbor`、`props_nature`、`props_town` 和 5 张角色图）：只把 `alpha < 8` 的底噪清零；
- **品红底图**（`buildings_houses`、`props_harbor`）：把接近 `#FF00FF` 的像素抠成透明，并对贴着背景的一圈边缘做去紫边（despill）；
- **切片**：按连通域掩码切，而不是只按外接矩形切——`props_town.png` 里双头路灯和长椅的外接框有重叠，只按矩形裁会把邻居的像素带进来；
- 脚本自带两条安全检查：实际切出的物件数必须和规格一致、切片四条边不能出现不透明像素，否则直接报错。

### 素材命名约定

- 建筑 `id`：`sea_temple`、`town_hall`、`grocery_store`、`bakery`、`inn`、`clinic`、`amu_boatyard`、`chen_haisheng_boathouse`、`warehouse`、`lin_xiaoman_stall`、`fish_market`、`su_yao_studio`、`lighthouse`、`house_01`–`house_08`；其中 4 栋建筑在 `manifest.json` 里带 `npc_id`，对应 `data.py` 里的真实角色；
- 道具 `id`：`tree_01`–`tree_08`、`bush_01`–`bush_03`、`rock_01`–`rock_03`、`boat_fishing_01`/`boat_fishing_02`/`boat_rowboat`、`barrel`、`barrel_open`、`crate`、`crate_open`、`fish_basket`、`fish_bucket`、`fishing_net`、`rope_coil`、`dock_post_01`/`dock_post_02`、`street_lamp_01`/`street_lamp_02`、`bench_01`/`bench_02`、`anchor_planter`、`notice_board_roofed`、`sign_board`、`flower_box`、`flower_pot`、`flower_planter_stone`、`handcart`；
- 建筑和道具切片保留的是**原始分辨率**（例如海神庙 564×413、最大树 449×371），接入时要按地块缩放到游戏尺寸；角色帧已经是游戏尺寸（高约 64px）。

> 注意：`npc_id = "player"` 的 `player` 只用于区分玩家帧文件，不要放进 `TownMap.npc_tiles`；`npc_tiles` 只能放 `data.py` 中真实存在的 4 个角色 id。

---

## 截图模式

不需要显示器也能渲染一帧，适合远程机器或快速检查画面：

```powershell
New-Item -ItemType Directory -Force screenshots | Out-Null
.\.venv\Scripts\python main.py --screenshot screenshots\world.png
.\.venv\Scripts\python main.py --screenshot screenshots\dialogue.png --dialogue
```

- 第一条：保存当前游戏画面。
- 第二条：顺便打开第一位居民的对话框再截图。

截图模式使用 SDL 的 `dummy` 驱动，不会弹窗，保存完自动退出。

---

## 常见问题

### 1. `ModuleNotFoundError: No module named 'pygame'`

说明当前 Python 没装 pygame，或者你没有用虚拟环境里的 Python。

```powershell
.\.venv\Scripts\pip install pygame
.\.venv\Scripts\python main.py
```

### 2. 中文显示成方块

`settings.py` 会按顺序找系统里的中文字体（微软雅黑、黑体、苹方、Noto CJK 等）。
如果全都没找到，会退回 pygame 的系统字体。可以手动改 `_FONT_CANDIDATES`，把你电脑上存在的字体路径加到最前面。

Windows 常见字体位置：`C:\Windows\Fonts\msyh.ttc`。

### 3. 窗口一闪就没了

不要双击 `main.py`，用终端运行，这样报错会留在控制台里：

```powershell
.\.venv\Scripts\python main.py
```

### 4. 想改窗口大小 / 走路速度

打开 `settings.py`：

- `SCREEN_WIDTH` / `SCREEN_HEIGHT`：窗口尺寸；
- `PLAYER_SPEED`：每秒移动像素；
- `INTERACT_DISTANCE`：多远能触发交谈；
- `FPS`：帧率上限。

改窗口尺寸后，地图仍然比窗口大，摄像机会自动调整。

### 5. 想加第五位居民

1. 在 `data.py` 仿照现有函数写一个 `_你的角色()`，并加进 `load_characters()`；
2. 在 `game/tilemap.py` 的 `npc_tiles` 里加他的站位；
3. 在 `_build_buildings()` 里给他加一栋建筑（或在 `_build_boats()` 加一条船）；
4. 跑 `python -m unittest discover -s tests -v`，确认新人也能走到。

`game/art.py` 的 `NPC_LOOKS` 里还可以给他配一套颜色。

### 6. 对话一直显示「本地模板」

按顺序检查：

1. 有没有设置 `DEEPSEEK_API_KEY`（新终端才生效）；
2. 有没有误设 `FISHERMAN_OFFLINE=1`；
3. 如果手动设过 `DEEPSEEK_MIN_INTERVAL_SECONDS`，右上角「最近」可能写着「冷却中」——把它设回 `0` 或换一个居民聊就能重新判断；
4. 如果显示「API 失败，已降级」，看控制台里 `[warn]` 那一行的具体原因（网络、余额、模型名等）。

### 7. 走不过去 / 感觉被卡住

先按 `F3` 打开调试层，红色是建筑/船/石头的碰撞盒，绿色是玩家的脚底盒。
只有脚底那一小块参与碰撞，上半身可以叠在物体后面。
如果某条路真的堵了，去 `game/tilemap.py` 调整树/栅栏位置，然后跑地图测试。

### 8. 按 WASD / E / H 没反应，像死机，要按两次 Esc 才退出

这是**中文输入法**在吃按键，不是游戏卡死：

- 字母键被输入法拿去做拼音候选；
- 方向键被拿去选词；
- 第一次 `Esc` 只是取消输入法，第二次 `Esc` 才到游戏；
- `F3` 这类功能键通常不被输入法拦截，所以有时按 `F3` 又"好了"。

游戏启动时已经会自动处理：

- `pygame.key.stop_text_input()` 关闭 SDL 文本输入；
- Windows 下用 `ImmAssociateContext(hwnd, NULL)` 把输入法从游戏窗口摘掉；
- 窗口重新获得焦点时会再摘一次。

如果仍然遇到，按一下 `Shift` 切到英文输入，或者用鼠标点一下游戏窗口再试。
相关代码在 `game/platform_input.py`。

> **自由输入框怎么打中文？** 输入法是"按需开关"的：在对话框里按 `T` / `Enter` 打开输入框时，
> 游戏调用 `enable_ime()` 把输入法挂回来，并用 `place_ime_window()` 让候选框贴着输入框；
> 发送（`Enter`）、取消（`Esc`）或关闭对话框后调用 `disable_ime()` 再摘掉。
> 输入的文字从 `pygame.TEXTINPUT` 事件取，正在拼写的拼音从 `pygame.TEXTEDITING` 事件取并显示在输入框里。
> `main.py` 在 pygame 初始化前设置 `SDL_IME_SHOW_UI=1`，这样 Windows 的系统候选框才会显示。
> 具体写法见 `docs/学习笔记.md` 第 18 节。

### 9. 海生船屋和出生点附近的树为什么看起来有厚度？

这是 Sprite Stack 小原型：启动时把 2D 原图放在第 0 层，再用它的 alpha 轮廓生成 8～9 层越来越暗的剪影，每层向右上错开 `(2, 2)` 像素，合成一张更大的透明贴图。放置时把 y 提前同样的量（房屋 `-16`、树 `-18`），所以底边和 `base_y` 不变，碰撞也不会变大；运行时仍然每个物件只 `blit` 一次。

- 想关掉：去掉 `game/tilemap.py` 里海生船屋的 `stacked=True`，或把 `(16, 17)` 从 `STACKED_TREE_TILES` 移除；
- 想给别的建筑开：在对应的 `Building(...)` 里加 `stacked=True`（树则把格子加入 `STACKED_TREE_TILES`），放置偏移会自动处理；
- 原理、公式和练习见 [`docs/代码讲解/18-sprite-stack.md`](docs/代码讲解/18-sprite-stack.md)，测试见 [`19-tests-test_sprite_stack.md`](docs/代码讲解/19-tests-test_sprite_stack.md)。

---

## 和 Web 版的关系

这个仓库是**独立的本地 pygame 版本**，复制并适配了角色数据契约和对话逻辑，运行时不依赖旧的 Web 仓库。

- `characters/model.py` 保持和 Web 版一致的字段结构；
- 事件仍然是严格的 `{speaker, text, time}`；
- 日志格式相同，未来想把本地记录接到 Web 端也不需要转换。

旧的 Web 版本仍然保留在另一个仓库里，两边可以各自演进。
