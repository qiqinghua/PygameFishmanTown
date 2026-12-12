# game/sprites.py：角色、动画与碰撞

**建议课时**：50 分钟。**前置**：继承、向量、Pygame Rect。**目标**：解释脚底坐标、斜向归一化和分轴碰撞。

## 角色共性

`Actor(name, look_id, x, y, *, speed=0)` 保存名字、外观、脚底中心的世界像素坐标、速度和方向；`make_character_frames` 返回四方向、各三帧图像。`feet_rect` 按配置构造脚底小矩形，`base_y` 用于遮挡排序。`distance_to` 用 `math.hypot(dx,dy)` 算欧氏距离；`face_towards` 比较水平、垂直差的绝对值决定面向。

`update_animation(dt)` 在移动时以 `WALK_FRAME_TIME` 为间隔交替帧 1、2；停止时重置为 0。`draw(target,camera)` 将世界坐标转换为屏幕坐标，先贴半透明影子，再贴 32×48 精灵；图像左上角减偏移以让脚底对齐。`name_anchor` 返回屏幕中的名字锚点。

## 玩家与 NPC

`Player.update(dt, keys, town_map, npcs)` 同时支持方向键和 WASD。方向分量经 `hypot` 归一化，防止同时按两个方向时速度变成 √2 倍。位移为单位方向 × 像素/秒 × 秒。先检查 x 再检查 y；某轴受阻仍可能沿另一轴滑动。`_can_stand` 同时检查地图和其他 NPC 的脚底矩形，`colliderect` 检查矩形重叠。

`NPC.update(dt, player, near)` 在玩家附近转向玩家，否则恢复默认方向；当前 NPC 不自行行走。`moving` 由输入决定，所以按墙移动时仍可能播放行走动画。

## 实验与检查

按 F3 看脚底碰撞盒，沿墙斜走；比较显示图像和实际碰撞区域。若 `dx=dy=1`，归一化后各是多少？**答**：约 0.707；向量总长度为 1。

拓展：解释为什么大 dt 仍可能穿越薄障碍。**答**：这里只检查目标位置，并不连续扫描途中每个位置。
