# game/world.py：把子系统组装成一帧

**建议课时**：60 分钟。**前置**：对象、事件、线程与队列。**目标**：能从按键追踪到回复，能解释绘制顺序。

## 初始化与输入

`World()` 依次创建 `TownMap`、角色字典和 `DialogueEngine`，将出生格子转换成玩家脚底世界像素坐标；按地图中 `npc_tiles` 的 id 查角色和建筑并创建 NPC；创建相机、对话框、HUD、历史层及线程安全队列。`camera.snap_to` 避免启动时镜头从原点慢慢移来。

`handle_event(event)` 返回 `"quit"` 或 `None`。退出事件优先；历史面板打开时只处理 `KEYDOWN`。对话框打开时把所有事件交给 `DialogueBox.handle_event(event)`：普通模式只认 `KEYDOWN`，自由输入模式还接收 `TEXTINPUT` / `TEXTEDITING`。动作分为 `close`、`choice`、`say`；普通状态才处理 Esc、F3、H 和交互键。打开对话时 `greeting` 本地即时生成。

## 后台回复

固定选项 1/2/3 从 `PLAYER_LINES` 取台词。`_start_reply(player_text)` 同时服务固定选项和自由输入（`DialogueBox` 返回 `"say"` 动作时传入玩家输入的文字）：先 `_pending`/空状态检查，再对文字 `strip()` 并忽略空串，然后 `set_pending()`（会关掉输入法），再创建 `Thread(target=worker, daemon=True, name=...)`：target 是无参函数；daemon 线程不会阻止进程退出。worker 调用同步的 `engine.say`，把 `(npc_id, reply, error)` 放进 `queue.Queue`。主线程在 `update` 调 `_drain_replies()`，用 `get_nowait()` 非阻塞取结果；关闭对话框或角色不匹配时不更新界面。退出对话框不会取消请求；后台结果仍可能写入日志。

## 更新与绘制

`update(dt,keys)` 计算 FPS、消费回复、寻找附近 NPC、更新玩家/NPC、平滑跟随镜头和推进 UI。打开对话框时玩家停止；`_find_near_npc` 选距离小于交互半径的最近者。

`draw(screen)` 先 `blit(ground, (0,0), area)`：第三参数是源图裁剪矩形；再把地图物件、NPC、玩家按 `base_y` 排序并绘制；最后绘制名字、提示、HUD、对话、历史和可选调试层。名字后画以免被物体遮挡。`_location_name` 根据位置范围和建筑距离命名；`prepare_screenshot` 预更新并可打开首个 NPC 的对话。

## 实验与检查

离线运行，走近 NPC、按 E、选 1，再按 H 查看记录；也可以按 T 打开输入框，打字后按 Enter 发送。画出 `KEYDOWN/TEXTINPUT → handle_event → handle_event(DialogueBox) → _start_reply → worker → queue → update → UI`。

1. 为什么不能让 worker 直接画 UI？**答**：主线程负责 pygame 状态和绘图，通过队列交接可避免跨线程同时操作。
2. 角色脚底 y 越大为何后画？**答**：模拟靠近屏幕下方的物体遮住较远物体。
