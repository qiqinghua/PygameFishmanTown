# game/sprite_stack.py：Sprite Stack 的几何与剪影合成

**建议课时**：45 分钟。**前置**：Surface、SRCALPHA、画家算法、线性插值。**目标**：推导堆叠尺寸与放置偏移，解释"启动时合成、运行时一张图"的取舍。

## 几何约定

`DEFAULT_STACK_STEP=(2,2)` 表示每远离正面一层，向右、向上各错开 2 像素。`depth=N` 表示 1 层原图 + `N-1` 层后层剪影。对宽高 `w×h` 的贴图：`stack_growth(N, (side,rise))` 返回 `((N-1)*side, (N-1)*rise)`；`stack_placement_shift()` 返回 `(0, -(N-1)*rise)`。合成画布只向右、向上扩张，第 0 层（原图）落在合成图的 `(0, (N-1)*rise)`，所以放置 y 提前同样的量，底边与 `base_y` 不变。

例：树 `depth=10`、原图 64×80 → 增长 `(18,18)`、合成 82×98、放置偏移 `(0,-18)`；房屋 `depth=9`、160×96 → 增长 `(16,16)`、合成 176×112、偏移 `(0,-16)`。

## 合成与剪影

`compose_stack(layers, step)` 接收"近→远"的同尺寸图层列表，创建 `SRCALPHA` 画布（大小 = 原图 + 增长），从 `layers[-1]` 倒序画到 `layers[0]`；第 `i` 层放在 `(i*side, (N-1-i)*rise)`。空列表、尺寸不一致、`depth<1`、负 step 或 `(0,0)` 都会显式抛 `ValueError`。

`make_silhouette_layer(source, color, shade)` 用 `pygame.mask.from_surface` 按 alpha 轮廓（默认阈值 127）建遮罩，再用 `mask.to_surface` 涂成带乘数 `shade` 的纯色；透明区域保持 alpha 0。`extrude_stack(source, depth=9, step=(2,2), *, base_color=None, near_shade=0.80, far_shade=0.46)` 把原图作为第 0 层，用 `average_color(consider_alpha=True)[:3]` 或传入的 `base_color` 生成 `depth-1` 张剪影，明暗从 `near_shade` 线性过渡到 `far_shade`；`depth=1` 时返回 `source.copy()`。

## 接入与边界

`game/art.py` 的 `make_tree_stack()` / `make_building_stack()` 用 `lru_cache(maxsize=8)` 包住 `extrude_stack()`，并用 `stack_placement_shift()` 在导入时算好 `TREE_STACK_SHIFT` / `BUILDING_STACK_SHIFT`。`game/tilemap.py` 只给海生船屋（`stacked=True`）和树 `(16, 17)`（`STACKED_TREE_TILES`）用堆叠贴图；放置时加偏移，`base_y` 和碰撞矩形保持不变。运行时 `Drawable.draw()` 仍是一次 `blit`。剪影版只有平均色轮廓：没有侧面纹理、不能旋转、没有透视或光照；改深度后要同步文档与测试（偏移常量会自动重算），返回的缓存 `Surface` 不可原地修改。

## 实验与检查

运行 `python -m unittest discover -s tests -p "test_sprite_stack.py" -v`，再运行游戏看 `(16, 17)` 的树与海生船屋。把 `TREE_STACK_DEPTH` 临时改为 6，先预测合成尺寸与偏移（**答**：`64+5*2=74`、`80+5*2=90`，即 74×90；偏移 `(0,-10)`），再运行测试观察是否仍通过，最后恢复。

1. 为什么放置偏移的 x 为 0、y 为负？**答**：画布只向右、向上扩张，原图左缘仍贴画布左边，但顶部多了 `(N-1)*rise`；把合成图 y 提前才能让第 0 层回原位、底边不动。
2. 为什么不在 `Drawable.draw()` 里每帧 `extrude_stack()`？**答**：每帧每个物件要多次 `blit` 和分配 Surface；缓存后合成只在启动时发生一次，主循环仍是一张图一次 `blit`。
