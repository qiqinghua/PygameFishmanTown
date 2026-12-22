# game/tilemap.py：网格、碰撞和可达性

**建议课时**：60 分钟。**前置**：二维列表、矩形、广度优先搜索。**目标**：画出两层地图，解释碰撞和 BFS 的不同精度。

## 数据结构与构造

`grid[row][col]` 保存草、沙、水、路、桥、树、栅栏的字符代码，`SOLID_TILES` 指水、树和栅栏。`_TILE_RECTS` 将每格预先转成世界像素 Rect。`Drawable` 保存画布、位置和 `base_y`；`Building`、`Boat` 用格子位置尺寸计算像素 `rect`，`ensure_surface` 延迟生成并缓存画面。

`TownMap()` 先建草地与出生点/NPC 站位，依次铺地形、放建筑、船和自然物，预渲染地面，最后验证几何。`_fill(col,row,w,h,code)` 使用左上格和宽高，并裁掉地图外区域。后执行的填充可覆盖先前地形，因此河、路、桥的顺序有意义。树和栅栏既影响格子，又有可排序的独立图像；建筑和船还登记碰撞矩形。

## 绘图与碰撞

`_render_ground()` 创建整张静态地面 Surface，需已有显示模式才能 `convert()`。每格用坐标种子生成固定纹理；`_paint_grass/sand/water/road/bridge` 使用 `fill`、`draw.line/rect/arc` 绘制，岸边根据相邻格增加线条。静态地面只画一次，角色和物件则每帧按 y 排序。

`tile_at` 越界返回水；`tile_walkable` 检查格子代码和格子中心是否落入实体矩形，主要用于 BFS。`rect_walkable(rect)` 先拒绝越界，再检查矩形覆盖的所有不可走格及实体矩形。由于 Rect 的右/下边界不包含在内，计算最后格子要用 `(right-1)//TILE`。它比只看中心更适合玩家脚底碰撞。

`reachable_tiles` 从出生点广度优先遍历上下左右，`seen` 防重复；`npc_reachable` 检查 NPC 自身或相邻格是否在结果中。这是格子级近似，不保证任意脚底尺寸和交互距离的完整像素级可达性。`_validate_geometry` 检查出生点、NPC 越界及与实体重叠；完整可达性另由测试检查。

## 实验与检查

运行 `python -m unittest discover -s tests -p test_map.py -v`。在纸上标出 `(0,0)` 的右、下邻居。将某个栅栏位置临时移到道路旁，观察预留规则和测试，再恢复。

1. 宽 32 的 Rect 从 x=32 到 right=64，占哪列？**答**：第 1 列；x=64 不属于矩形。
2. 为什么建筑不画进静态地面？**答**：它需要与玩家按 `base_y` 交错绘制，实现前后遮挡。
