# tests/test_sprite_stack.py：锁住堆叠几何与地图接入

**建议课时**：35 分钟。**前置**：unittest、Surface 像素坐标、`lru_cache`、底边锚定。**目标**：说明每个断言防的回归，区分纯几何测试与接入测试。

## 环境与夹具

模块导入前设置 `SDL_VIDEODRIVER=dummy`，避免无显示器环境找真实窗口；两个测试类都在 `setUpClass` 执行 `pygame.init()` 和 `pygame.display.set_mode((64, 64))`，因为 `TownMap()` 预渲染要调用需要 display surface 的 `convert()`。测试不调用 `pygame.quit()`。`_solid_layer(size, color)` 造纯色 `SRCALPHA` 图层，让几何测试不受真实美术像素变化影响。

## 七条契约

`SpriteStackGeometryTests` 有 5 条：`compose_stack` 用 2×2 红绿蓝三层、`step=(1,1)` 验证 4×4 画布、`(0,2)` 红、`(1,1)` 绿、`(2,0)` 蓝、`(1,2)` 红（近层盖远层）、`(3,3)` 透明；`depth=5, step=(2,3)` 验证 `growth=(8,12)`、`shift=(0,-12)`、合成图底边仍在 `204`；`extrude_stack` 8×6、`depth=4, step=(2,1)` 得 14×9、`SRCALPHA`、第 0 层原色、最远层 `(40,40,40,255)`、`depth=1` 返回副本；`make_silhouette_layer` 验证透明背景不被涂色且 `shade=0.5` 正确调暗；空列表、尺寸不一致、`depth=0`、`step=(0,0)`、负 step 都抛 `ValueError`。

`SpriteStackArtTests` 有 2 条：`make_tree_stack` / `make_building_stack` 用 `assertIs` 验证 `lru_cache`（同参数第二次返回同一对象），尺寸 = 普通图 + `stack_growth()`，且 `*_STACK_SHIFT == (0, -growth_y)`；`TownMap()` 里只有 `chen_haisheng` 的 `Building.stacked` 为真，海生船屋贴图 176×112、`y=rect.y-16`、`base_y=rect.bottom`、`y+height==base_y`、碰撞矩形仍 5×3 格；树 `(16,17)` 贴图 82×98、`base_y=17*TILE+TILE`、`y=17*TILE-48-18`、`y+height==base_y`。

## 局限与检查

测试只守几何与接入，不评判剪影好不好看；没有断言其他树/建筑确实是普通贴图尺寸，也没有覆盖每种非法参数的组合，这些可作为拓展。`assertIs` 不能用 `assertEqual` 替代，否则缓存被删也可能通过。

运行 `python -m unittest discover -s tests -p "test_sprite_stack.py" -v`（当前 7 个用例），再运行 `python -m unittest discover -s tests -v`（全量 36 个）。

拓展题：仿照 `test_placement_shift_keeps_bottom_edge`，把 `depth` 改成 1 或把 `step` 改成 `(0, 2)`，先手算 `growth`/`shift` 再写断言；再为"其他三栋建筑未使用堆叠贴图"补断言。问题：为什么 `TownMap` 测试用 `item.solid_rect == house.rect` 查找 drawable？**答**：按值匹配碰撞矩形，不依赖 `drawables` 的排列顺序，也不依赖 `Rect` 对象身份。
