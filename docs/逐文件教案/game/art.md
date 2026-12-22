# game/art.py：用几何图形制作像素美术

**建议课时**：50 分钟。**前置**：坐标、RGB、循环。**目标**：解释 Surface、透明度、绘制顺序和图像变换。

## 画布与工具

`PLAYER_LOOK` 和 `NPC_LOOKS` 是身体部位到颜色的字典；`_rect(surface,color,x,y,w,h)` 封装 `pygame.draw.rect(surface,color,(x,y,w,h))`，不传边框宽度时填充。`_darken/_lighten` 对 RGB 通道减/加指定值并限制在 0～255。`make_shadow(width,height)` 创建 `SRCALPHA` 画布，绘制 RGBA 椭圆。

`pygame.Surface((宽,高), pygame.SRCALPHA)` 保存逐像素透明度；`draw.circle(surface,color,center,radius)`、`polygon(surface,color,points)`、`line(surface,color,start,end,width)` 在画布上按调用顺序覆盖。颜色是 RGB 或 RGBA；透明度是否生效还与目标画布和混合方式有关。

## 角色及装饰

`_draw_character(palette,direction,frame)` 在 16×24 小画布上按腿、身体、手臂、头、服饰和五官分层。`frame=0` 站立，1/2 分别为两种迈步；前后朝向与侧向画法不同。`make_character_frames(look_name)` 为四方向创建三帧，`transform.scale(small,(32,48))` 保留像素硬边；右向由左向经 `flip(image, True, False)` 水平镜像。`lru_cache(maxsize=32)` 缓存按参数生成的结果，返回的 Surface 是共享对象，不应随意修改。

`make_tree/fence/rock/crate` 制作装饰，部分带缓存；`make_building(name,width,height,kind,roof_color)` 根据 `kind` 绘制建筑；`make_boat`、`make_easel` 制作船和画架；`_draw_sign` 通过字体渲染中文招牌。宽高均为像素。当前 `make_rock` 接受 variant，但图形未使用该参数。

## 实验与检查

离线修改玩家调色板的一种颜色并重启，观察所有方向的变化；恢复原值。为什么后画的身体可以盖住裤腰？**答**：相同画布上后绘制的像素覆盖先前内容。

拓展：解释放大后人物是 32×48 而不是 32×24。**答**：宽和高分别乘以 2。
