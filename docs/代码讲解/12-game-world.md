# `game/world.py`：把七个模块组装成一帧画面

> 文件位置：`game/world.py` · 419 行 · 难度：★★★★★
>
> 前置阅读：[`main.py`](01-main.md)、[`game/tilemap.py`](08-game-tilemap.md)、[`game/sprites.py`](10-game-sprites.md)、[`game/ui.py`](11-game-ui.md)、[`dialogue_engine.py`](06-dialogue_engine.md)
>
> 读完后你应该能回答：`World()` 的创建顺序为什么不能换？自由输入的文字怎样和固定选项汇合？后台回复怎么保证不贴错人？按 `base_y` 排序在解决什么遮挡？加一个"按 Q 跑步"该改哪一层？

---

## 0. 一句话定位

**`World` 是唯一同时持有地图、角色、摄像机、UI 和对话引擎的对象；它不实现这些模块的细节，只负责按正确顺序创建、每帧按正确顺序调用。** `main.py` 的主循环只认识它三个方法，`game/` 里的模块彼此几乎不直接说话——所有横向连接都发生在这里。所以这是全书的总装篇。

---

## 1. 它在整个游戏里的位置

```
main.py
  │ 创建一次
  ▼
World.__init__
  ├─ TownMap()                 地图/碰撞/预渲染地面
  ├─ load_characters()         角色数据
  ├─ DialogueEngine(...)       历史/成本闸门/日志
  ├─ Player(spawn_tile→像素)
  ├─ NPC × 4                   npc_tiles + building_for
  ├─ Camera + snap_to
  └─ DialogueBox / HUD / History / queue / 字体 / FPS
每帧（60 次/秒）
  ├─ handle_event   收事件：退出 / 对话框（含 TEXTINPUT/TEXTEDITING）/ 游玩按键
  ├─ update         取后台结果 → 移动 → 转头 → 镜头 → 打字机
  └─ draw           地面 → y 排序 → 名字 → UI → 调试层
```

依赖是单向的：`world.py` 导入 `tilemap / sprites / camera / ui / dialogue_engine / data / settings`，没有一个反过来导入它。所以地图和引擎都能脱离窗口单独测试。

---

## 2. 读之前必须懂的 4 个概念

- **组装（composition）**：`World` 不继承任何东西，只把别的对象存成属性再调用。灵活，但创建顺序、属性名、方法签名都成了隐式契约——本篇大多数"为什么"都来自这里。
- **三套坐标**：格子（1 格 = 32 像素，如 `spawn_tile`）→ 世界像素（如玩家 `x=624`）→ 屏幕像素（世界坐标减 `camera.ix/iy`）。`World` 正好是三者的交汇点。
- **脚底中心与 `base_y`**：角色 `(x, y)` 是脚底中心，不是精灵中心；`feet_rect` 只有 20×12（`sprites.py:75-84`），`base_y` 直接返回 `self.y`（`sprites.py:87-89`）。它既是"踩地高度"，也是遮挡排序键。
- **线程 + 队列**：`DialogueEngine.say()` 可能等十几秒，主线程不能直接调。做法是后台线程算完把结果放进 `queue.Queue`，主线程每帧 `get_nowait()` 取一次。`Queue` 内部有锁；共享普通变量则要自己加锁。

---

## 3. 代码地图

| 行号 | 内容 | 一句话 |
| --- | --- | --- |
| 1–10 | docstring | 三个方法 + "最适合顺着读" |
| 12–34 | 导入 | 注意 `queue` / `threading` / `math` |
| 36–42 | `PLAYER_LINES` | 三个固定话题，对应 UI 前三个选项；自由输入不走这张表 |
| 46–91 | `__init__` | 核心：创建顺序 |
| 97–143 | `handle_event` | QUIT → 历史 → 对话（含文本输入）→ 游玩按键 |
| 145–148 | `_open_dialogue` | 本地招呼语，不花 token |
| 150–175 | `_start_reply` | 统一接 `player_text`：strip/判空 → 开 daemon 线程 → queue |
| 181–208 | `update` | FPS → 取结果 → 找 NPC → 移动 → 镜头 → UI |
| 210–237 | `_drain_replies` | 非阻塞取结果、归属校验、兜底 |
| 239–247 | `_find_near_npc` | 54 像素内取最近 |
| 253–296 | `draw` | 地面 → y 排序 → 名字 → UI → 调试 |
| 298–308 | 名字牌 | 剔除、半透明底、居中文字 |
| 310–322 | 感叹号 | 上下浮动，对话时隐藏 |
| 328–362 | `_location_name` | 七级地点判定 |
| 364–406 | `_draw_debug` | F3 红/黄/绿线框 |
| 412–419 | `prepare_screenshot` | 推进一帧、对镜头、可选开对话 |

---

## 4. 逐段讲解

### 4.1 第 46–91 行：组装顺序就是依赖图

```python
self.town_map = TownMap()
self.characters = {c.id: c for c in load_characters()}
self.engine = DialogueEngine(self.characters.values())
spawn_col, spawn_row = self.town_map.spawn_tile
self.player = Player(spawn_col * TILE + TILE / 2,
                     spawn_row * TILE + TILE - 6)
```

四步不能换：先有地图才有 `spawn_tile`、`npc_tiles`、`building_for()`、`ground_surface`；先有角色数据，引擎才能收到 `Character` 列表、NPC 才能取 `identity.name`；先有玩家坐标，`Camera.snap_to()` 才有目标；先有 `DialogueBox/HUD`，事件和绘制才有对象可调。`TILE/2` 把格子中心转成像素；`TILE-6` 让脚底中心停在格子底边上方 6 像素，脚盒底边于是落在格线上方 4 像素，不会压进下一格。NPC 用同一公式（`world.py:68-69`），所以所有角色踩在同一条水平线上。

NPC 由 `npc_tiles.items()` 驱动（`world.py:60-72`）：键是 `character_id`，值是格子坐标；`building_for(id)` 只是查 `buildings` 字典（`tilemap.py:730-731`），查不到就退回"渔夫小镇"。这里没有写死任何居民名字，加人只改 `data.py` 和 `tilemap.py` 的配置。最后 `Camera(MAP_COLS*TILE, MAP_ROWS*TILE)`：44×38 格 = 1408×1216，比 960×640 的窗口大，镜头才有移动空间。`snap_to` 必须早于第一次 `draw`，否则镜头从 `(0, 0)` 开始，前几帧会看到画面从左上角飞到玩家身上。

第 84–91 行建立 `queue`、`_pending`、`_pending_npc_id`、`debug`、两个字体和 FPS。`_pending` 表示"有一轮回复在路上"；`_pending_npc_id` 只写不读（见 4.9），真正用于归属校验的是队列里的 `npc_id`。

### 4.2 第 36–42 行：三条台词，四个固定选项，再加自由输入

`PLAYER_LINES` 只有三条，`ui.DIALOGUE_OPTIONS` 有四条（`ui.py:62-69`）。1/2/3 分别把 `PLAYER_LINES[0/1/2]` 传给 `_start_reply()`；第 4 条"我先走了"在 `DialogueBox.handle_key` 里直接返回 `("close", 0)`（`ui.py:482-486`），不经过引擎。

现在还有第二条输入路径：在对话框里按 `T` / `Enter` 打开自由输入框，输入文字后 `DialogueBox` 返回 `("say", text)`；`World.handle_event` 在 `ui.py` 之外再调用同一个 `_start_reply(payload)`（`world.py:122-125`）。所以自由输入**不经过** `PLAYER_LINES`：玩家想说什么，就原样（去掉首尾空白后）作为 `player_text` 送进引擎。

因此第 118–120 行的 `0 <= payload < len(PLAYER_LINES)` 是固定选项的第二道保险：UI 当前只会给 0–2，但若以后多返回一个越界索引，世界层会安静忽略，而不是 `IndexError` 崩游戏。代价是两份固定文案重复，改了一边忘了另一边，玩家看到的选项和 NPC 听到的话就会不一致。

### 4.3 第 97–143 行：事件优先级

`QUIT` 最先，保证点关闭按钮永远能退出。接着是历史层：`history.visible` 时只处理 `KEYDOWN`，其他事件忽略。然后是对话框层：**只要 `dialogue_box.visible`，就把所有事件原样交给 `DialogueBox.handle_event(event)`**——普通模式只认 `KEYDOWN`，自由输入模式还会接收 `TEXTINPUT` / `TEXTEDITING`。历史必须先于对话框：`draw` 里历史画在对话框之上，输入必须给最上面的层，否则"看着记录按 1"会触发被盖住的对话。

对话框返回的动作现在有三种：

- `("close", 0)`：`World` 调 `dialogue_box.close()`；
- `("choice", index)`：`World` 用索引取 `PLAYER_LINES[index]`，传给 `_start_reply()`；
- `("say", text)`：自由输入的已提交文字，`World` 直接传给 `_start_reply(text)`。

只有既没开历史也没开对话时，才走到"正常游玩"分支：先过滤非 `KEYDOWN`，再处理 `Esc` 退出、`F3` 切调试、`H` 开记录、`E`/空格和最近 NPC 说话。这样玩家在输入框里敲字母 `w` 时，它是 `TEXTINPUT` 文字，不会被当成移动键。

返回协议只有 `"quit"` 和 `None`，`main.py:130` 只比较前者。不要在这里 `sys.exit()`，否则截图模式和测试无法复用 `World`。

### 4.4 第 145–175 行：招呼语本地生成，回复走线程

`_open_dialogue` 调 `engine.greeting(character)`，它只是 `greeting_line(character)`（`dialogue_engine.py:165-167`），纯本地、瞬间返回、不花 token。`DialogueBox.open` 把 `visible_chars` 直接设为全文长度（`ui.py:353-363`），玩家走过来立刻能选话题。

`_start_reply(player_text: str)` 先检查 `_pending` 和 `state`；然后把文字首尾空白去掉，空字符串直接忽略（防止只按空格发送）；再取出 NPC，`set_pending(player_text)`（它会顺手调用 `_end_input()` 关掉输入法）后置 `_pending = True`，最后启动：

```python
def worker() -> None:
    try:
        reply = self.engine.say(character, player_text)
        self._reply_queue.put((npc.character_id, reply, ""))
    except Exception as exc:
        self._reply_queue.put((npc.character_id, None, str(exc)))
threading.Thread(target=worker, daemon=True, name="npc-reply").start()
```

四个设计点：先 `set_pending` 再开线程，UI 立刻显示"思考中"，同时挡住连点；worker 只碰纯 Python 对象，**绝不碰 pygame/Surface/字体/`dialogue_box`**；异常也进队列，变成一句游戏内提示；`daemon=True` 让关窗口时进程不被这个线程拖住，代价是正在写的日志最后一行可能丢。

固定选项和自由输入共用这一个入口，所以冷却、线程、离线降级、日志格式都不用写两套：`engine.say(character, player_text)` 收到的 `player_text` 对固定选项是 `PLAYER_LINES[i]`，对自由输入就是玩家刚打的文字。

### 4.5 第 181–208 行：一帧的五步

`_drain_replies()` 放在最前：回复若已到，`set_reply` 会在本帧 `draw` 之前装好文字；放到 `draw` 之后就会多显示一帧"思考中"。这就是"先 drain 再画"的意义。

接着重算 `near_npc`（只有 4 次距离计算）。对话可见时**不调用** `player.update`，所以不读方向键、完全冻结；但仍调用 `update_animation`，让状态落到站立帧。NPC 不冻结，`near` 为真就转头看玩家（`sprites.py:236-242`）。摄像机始终 `follow`，对话时只是把残余插值走完。最后只有对话框可见才 `dialogue_box.update(dt)`；`pending` 时它直接返回（`ui.py:417-426`），"思考中"的点是在 `draw` 里用 `get_ticks()` 动的。自由输入框打开时对话仍然可见，所以 `update` 也会跑——但 `DialogueState` 的 `input_active` 字段只影响 `handle_event`/绘制，打字机照样推进（此时 `visible_chars` 已经拉满）。

注意边界不一致：NPC 转头用 `<= INTERACT_DISTANCE`（第 200 行），`_find_near_npc` 用严格 `<`（第 243 行）。正好 54.0 像素时 NPC 会转头但没有交互提示；浮点距离几乎不会精确相等，实际影响可忽略，但读代码时要知道。

### 4.6 第 210–237 行：取回结果的三道检查

`get_nowait()` 不阻塞，队列空就抛 `queue.Empty` 并返回。取到后**先清 `_pending`**，再验证：对话框还开着吗？`state.npc.character_id` 和队列里的 `npc_id` 一致吗？不一致就丢弃。顺序很关键——即使对话框已关或换了人，也必须解锁，否则下一轮永远发不出去。

丢弃不等于取消：引擎已经把玩家的话和 NPC 的回复写进历史与日志，按 `H` 仍能看到。`reply is None` 时兜底成"（某某刚才走神了，没听清。）"，`reason` 记下异常字符串。

还有一个更窄的竞态：关掉 A 的对话、回复到达前又立刻打开 A。此时 `visible` 为真、id 也匹配，旧回复会贴到新招呼语上。队列只带 `character_id`，分不清同一 NPC 的上一次会话；彻底修需要给每次请求加递增的 session token。

### 4.7 第 253–296 行：绘制顺序

地面只 blit 摄像机对应的 960×640 区域，而不是逐格画 1408×1216。然后把 `town_map.drawables`、`npcs`、`player` 合成一个列表，按 `base_y` 升序排：**y 越大越靠下，越晚画，越在前面**。建筑的 `base_y` 是 `rect.bottom`（`tilemap.py:131-133`），树是格子底边（`tilemap.py:443`），角色是脚底。排序稳定，所以同高度时地图物件先画、NPC 次之、玩家最后，玩家会压在 NPC 上。海生船屋和 `(16, 17)` 的树虽然换成了更大的 Sprite Stack 合成图，但放置时已把贴图 y 提前，`base_y` 仍是 `rect.bottom` / 格子底边（`tilemap.py:331`、`tilemap.py:443`），所以 `draw()` 不需要任何特殊分支，仍是一次 `blit`。第 276 行的 `hasattr(item, "draw")` 是防御：当前元素都有 `draw`，以后塞进纯数据对象会被安静跳过——排查"东西没出现"时先看这里。

名字标签在所有角色之后画（第 280–281 行）。若跟着 NPC 一起排序，NPC 站树后时名字会被树冠盖住，玩家找不到人；代价是名字浮在屋顶/树冠上，牺牲一点纵深。这里明确选择"可读性优先"。

最后 HUD → 对话框 → 历史 → 调试层，后画的盖住先画的：对话框盖住底部提示，历史盖住对话框，F3 线框盖住一切，方便确认碰撞盒位置。`history.draw(screen, self.engine.recent(40))` 每帧都会复制 40 条事件，即使记录没打开；量很小，但知道这一点有助于理解性能。

### 4.8 第 298–362 行：名字、感叹号、地点名

名字牌用 `npc.name_anchor(camera)` 得到屏幕坐标再上移 54（`sprites.py:132-135`）。超出屏幕 ±100 像素直接跳过；牌子是 `SRCALPHA` 半透明底加居中文字，颜色 `(20,28,38,190)`、圆角 4。感叹号用 `int(math.sin(pygame.time.get_ticks()/220.0)*3)` 做 ±3 像素浮动，不依赖 `dt`，掉帧也不会跳变；`int()` 保证像素对齐。对话框打开时直接返回，避免和面板同时出现。

`_location_name` 的顺序是刻意的：木栈桥（18≤x≤21 且 y≥31）→ 石桥（21≤x≤24 且 15≤y≤17）→ 南滩（y≥28）→ 桥南路口（18≤x≤20 且 17≤y≤21）→ 最近建筑（中心距离 <4 格 =128 像素）→ 主路（15≤y≤17）→ "渔夫小镇"。木栈桥在南滩的大范围里、石桥在主路的横带里，所以特殊区域必须先判，否则永远轮不到。建筑用中心而不是门口，站屋后也会显示它的名字；阈值太小会让镇中心大量区域落到"主路/默认"。

### 4.9 第 364–419 行：调试层、截图与四个坑

F3 先在全屏 `SRCALPHA` 上画线再一次性 blit：**红**=`solid_rects`（建筑、船、树、石头等不可走实体），**黄**=NPC 的 `feet_rect`，**绿**=玩家 `feet_rect`（线宽 2）。世界坐标统一 `.move(-camera.ix, -camera.iy)`。左下角显示 FPS、玩家格坐标和 `len(reachable_tiles())`；最后一项每次重跑 BFS（`tilemap.py:684-706`），1672 格还要逐格碰撞检测，只适合调试。`prepare_screenshot` 则 `update(0.016, keys)` 推进一帧，`snap_to` 对准玩家，可选打开**列表第一个 NPC** 的对话框并把 `visible_chars` 拉满。它不把镜头移向该 NPC，所以第一个 NPC 离出生点远时，截图里只有对话框没有人——已知取舍。

四个常见坑：① 在 worker 里碰 pygame（显示/字体资源非线程安全，轻则花屏重则崩溃）；② 直接改 `dialogue_box.state` 而不走 `set_pending/set_reply`（`pending` 和 `visible_chars` 会失真，表现为永远思考或整句瞬显）；③ 忘了在 `_drain_replies` 把 `_pending` 清回 `False`（后续所有选项变成哑巴，UI 有选项但按了没反应）；④ 排序键写成 `item.y`（`Actor` 恰好相同看不出，`Drawable.y` 是贴图顶部，房子会按屋顶排序，角色像浮在屋顶上）。

**重构思考**：`_pending`、只写不读的 `_pending_npc_id`、`(npc_id, reply, error)` 三元组其实在描述同一个概念——"一次在途请求"。抽成 `Inflight(npc_id, session, thread)`，队列传 `(session, reply)`，同时比对 id 和自增 session，就能删掉死字段并修掉 4.6 的旧回复竞态。另一处小清理：`PLAYER_LINES` 与 `DIALOGUE_OPTIONS` 的文案只保留一份。

---

## 5. 关键函数逐个拆

**`__init__(self) -> None`**：无参数、无返回。副作用很重：预渲染地面、读角色、`DialogueEngine` 读日志与 API 状态、加载字体缓存。边界：必须在 `set_mode()` 之后调用（`convert()` 需要显示 Surface）；`npc_tiles` 的 id 必须都在 `characters` 里，否则第 62 行 `KeyError`。

**`handle_event(event) -> str | None`**：输入一个 pygame 事件；返回 `"quit"` 或 `None`。副作用是切换 `debug/history`、开关对话、可能启动线程。边界：`QUIT` 总是最先处理；历史可见时只消费 `KEYDOWN`；对话可见时把所有事件交给 `DialogueBox.handle_event`（自由输入模式用 `TEXTINPUT`/`TEXTEDITING`）；对话 `pending` 时只有 Esc 有效；正常游玩只认 `KEYDOWN`，`Esc` 直接退出。

**`_start_reply(player_text: str) -> None`**：参数是玩家要说的整句话——固定选项传 `PLAYER_LINES[index]`，自由输入传 `("say", text)` 里的文字；无返回。内部先 `.strip()`，空串直接返回；副作用是 `set_pending`（会关掉输入法）、置 `_pending`、记 `_pending_npc_id`、启动 daemon 线程、写队列。边界：`_pending` 或 `state is None` 时静默返回；`say` 若永久挂起，`_pending` 永远为真。

**`update(dt: float, keys) -> None`**：`dt` 是秒（`main.py` 已限制 ≤0.05），`keys` 来自 `key.get_pressed()`；无返回。副作用覆盖 FPS、距离、位置、动画、镜头、UI 计时。边界：`dt<=0` 只跳过 FPS；对话时完全不读 `keys`。

**`_drain_replies() -> None`**：无参数、无返回。清 `_pending`、可能 `set_reply`。边界：每帧只取一条（当前最多一条在途）；队列空即返回；关闭或 id 不匹配时丢弃，但 pending 已清；`reply is None` 生成兜底 `Reply`。

**`draw(screen: pygame.Surface) -> None`**：无返回。大量 `blit`，读 `engine.recent(40)`，调试时跑 BFS。边界：假定摄像机已 clamp；地面源矩形正好是窗口大小；名字超出 ±100 不画；调试层最后画会盖住 UI。

其余：`_open_dialogue(npc)` 不检查距离、会覆盖已有 state；`_find_near_npc()` 严格 `<54` 且用欧氏距离、不看障碍；`_location_name()` 顺序敏感、建筑阈值 4 格；`prepare_screenshot(with_dialogue=False)` 只开第一个 NPC。

---

## 6. 和其他文件的配合

| 方向 | 文件 | 契约 |
| --- | --- | --- |
| 我调用 | `data.py` | `load_characters()` 返回带 `id / identity.name` 的 `Character` |
| 我调用 | `tilemap.py` | `spawn_tile`、`npc_tiles`、`building_for`、`drawables`、`ground_surface`、`solid_rects`、`reachable_tiles` |
| 我调用 | `sprites.py` | `Player(x,y)`、`NPC(id,name,x,y,home_name=...)`、`update`、`base_y`、`name_anchor`、`feet_rect` |
| 我调用 | `camera.py` | `Camera(w,h)`、`snap_to`、`follow`、`ix/iy`、`world_to_screen` |
| 我调用 | `ui.py` | 对话框的 `open/close/open_input/set_pending/update/handle_event/handle_key/draw`；HUD 的 `draw(engine=..., location=..., near_npc=..., dialogue_visible=...)` |
| 我调用 | `dialogue_engine.py` | `greeting()`（本地）、`say()`（**必须后台**）、`recent()`、`status_text`、`last_reason` |
| 我被调用 | `main.py` | 只依赖 `handle_event/update/draw`；截图用 `prepare_screenshot`，启动读 `engine.status_text` |

三个容易忽略的耦合：**ID 三处对齐**（`Character.id`、`npc_tiles` 键、`buildings` 的 `npc_id` 必须同一套字符串，少一个 `KeyError`，多一个不出现）；**`look_id` 就是 `character_id`**（`sprites.py:231` 决定用哪套像素画，改 id 可能改外观）；**UI 状态只能走方法**（唯一例外是截图时直接设 `visible_chars`）。

---

## 7. 怎么调试

| 想看什么 | 怎么做 |
| --- | --- |
| 碰撞盒/脚盒 | 按 `F3`：红=实体，黄=NPC 脚，绿=玩家脚 |
| 最近 NPC | 只在变化时打印，别每帧刷屏 |
| 回复卡住 | 在 `_start_reply`/`_drain_replies` 断点，看 `_pending` 与 `queue.qsize()` |
| 回复贴错人 | 打印队列 `npc_id` 与 `state.npc.character_id` |
| 花没花钱 | HUD 的"最近："和对话框右下角的降级原因 |
| 历史有没有这句 | 看 `logs/dialogue.jsonl`，一行一条 |
| 路走不走得通 | `.\.venv\Scripts\python -m unittest tests.test_map` |
| 无显示器看画面 | `python main.py --screenshot shot.png --dialogue` |

回复不出现时按顺序查：`_pending` → worker 是否抛异常（会变成兜底台词）→ 队列是否有东西 → id 是否一致 → 对话框是否已被 Esc 关掉。加日志时只打印**变化**：

```python
if self.near_npc is not last:
    print("near:", self.near_npc)
    last = self.near_npc
```

---

## 8. 动手改一改

**练习 1（简单）：按 Q 切换跑步。** 只改 `world.py`：

```python
self.running = False                      # __init__ 末尾
if event.key == pygame.K_q:               # 正常游玩分支
    self.running = not self.running
    return None
from settings import PLAYER_SPEED         # 或放文件顶部
self.player.speed = PLAYER_SPEED * 1.6 if self.running else PLAYER_SPEED
```

`Player.update` 里位移是 `speed*dt`、碰撞按新位置检测，所以跑快也不会穿墙。想想：对话中按 Q 该不该生效？当前事件分支会吞掉它。

**练习 2（中等）：对话时隐藏 NPC 名字。** 现在名字统一在 `world.py:280-281` 画：

```python
speaking = self.dialogue_box.state.npc if self.dialogue_box.visible else None
for npc in self.npcs:
    if npc is not speaking:
        self._draw_name_tag(screen, npc)
```

想全隐藏就包进 `if not self.dialogue_box.visible:`。先想清楚你要解决的是遮挡还是视觉噪音——名字在头顶，对话框在底部，通常并不冲突。

**练习 3（进阶）：流式回复。** 约束不变：网络在后台，主线程只从 queue 取。

```python
# worker
for chunk in self.engine.say_stream(character, player_text):
    self._reply_queue.put(("delta", npc.character_id, chunk))
self._reply_queue.put(("done", npc.character_id, reply))

# 主线程：用 while 取空，而不是 if
while True:
    try:
        kind, npc_id, payload = self._reply_queue.get_nowait()
    except queue.Empty:
        break
    if kind == "delta" and self._dialog_matches(npc_id):
        self.dialogue_box.append_reply(payload)   # ui.py 需新增
    elif kind == "done":
        self._pending = False
        self.dialogue_box.finish_reply(...)
```

难点：队列里有两种消息、必须循环取空；`ui.py` 需要"追加并推进 `visible_chars`"的方法，不能直接改 state；关闭或换人时要能中断旧流，否则字会继续打进新对话。

---

## 9. 自测题

**Q1.** 为什么 `Camera` 要在 `Player` 之后创建，`DialogueEngine` 要在 `HUD` 之前？

<details>
<summary>答案</summary>

`snap_to` 需要玩家坐标；先建摄像机只能放在 `(0,0)`，前几帧镜头会从角落飞过来。`HUD.draw` 每次读 `engine.status_text` 和 `last_reason`，所以引擎必须先存在。`__init__` 的顺序本质上是依赖图的拓扑排序。
</details>

**Q2.** UI 有 4 个固定选项，为什么 `PLAYER_LINES` 只有 3 条？自由输入的文字放哪？第 118–120 行的检查防什么？

<details>
<summary>答案</summary>

第 4 条"我先走了"在 `DialogueBox.handle_key` 里直接返回 `("close", 0)`（`ui.py:482-486`），不经过 `_start_reply`。自由输入不走 `PLAYER_LINES`，而是由 `DialogueBox` 返回 `("say", text)`，`World.handle_event` 把 `text` 直接传给 `_start_reply(payload)`。范围检查防的是未来 UI 或调用方返回越界索引，避免 `PLAYER_LINES[3]` 抛 `IndexError`；它是防御，不是当前会走到的分支。
</details>

**Q3.** 历史和对话框同时可见时，为什么先判断 `history.visible`？

<details>
<summary>答案</summary>

因为 `draw` 里历史画在对话框之后，视觉上在最上层。输入必须给最上层，否则"看着记录按 1"会触发底下的对话。覆盖层 UI 的通用规则是：事件从最上层往下分发，与绘制顺序相反。
</details>

**Q4.** 等回复时按 Esc 关掉对话，几秒后回复到达，会发生什么？

<details>
<summary>答案</summary>

`_drain_replies` 先清 `_pending`，然后发现对话框不可见（或 state 为 None），丢弃回复。引擎已把两条事件写入历史与日志，所以按 `H` 还能看到，只是不会弹回对话框。关闭对话不取消请求，也不强行显示。
</details>

**Q5.** 把排序键从 `item.base_y` 改成 `item.y`，会怎样？

<details>
<summary>答案</summary>

`Actor.y` 本来就是脚底，玩家/NPC 的遮挡几乎不变。但 `Drawable.y` 是贴图左上角，`base_y` 才是底边；房子高 2–3 格，按 `y` 排会按屋顶高度参与排序，站在房下的角色可能被画到房子后面，看起来像浮在屋顶上。排序键必须统一用底边。
</details>

---

## 10. 一页速查

```text
World：创建 + 编排，不实现地图/角色/UI 细节

创建顺序（不能换）：
  TownMap → characters → DialogueEngine → Player(spawn_tile)
  → NPC(npc_tiles + building_for) → Camera + snap
  → DialogueBox/HUD/History → near_npc → queue/pending/debug → 字体/FPS

事件：QUIT → history(仅 KEYDOWN) → dialogue(所有事件，含 TEXTINPUT/TEXTEDITING)
      → 正常游玩(仅 KEYDOWN) → 返回 "quit" 才退出，其余 None
      dialogue 动作：close / choice(i)→PLAYER_LINES[i] / say(text)→自由输入
回复：_start_reply(player_text)  guard pending → strip/判空 → set_pending
                   → daemon 线程 → say → queue.put((npc_id, reply|None, error))
      update 第一步 _drain_replies：get_nowait → 清 pending → 校验 visible + id
      worker 绝不碰 pygame / Surface / 字体 / dialogue_box

绘制：地面可见矩形 → drawables+NPC+玩家按 base_y 排序
      → 名字 → 交互"!" → HUD → 对话框 → 历史 → F3

坐标：格子×32+16=像素中心；脚底=行底-6；屏幕=世界-camera.ix/iy

记住：关对话不取消请求；忘清 _pending 会让选项全哑；排序用 base_y；
      F3 的 BFS 每帧都算，只适合调试
```

上一篇：[`game/ui.py`](11-game-ui.md)——HUD、对话框和打字机。
下一篇：[`game/platform_input.py`](13-game-platform_input.md)——中文输入法为什么会"吃掉"按键。
