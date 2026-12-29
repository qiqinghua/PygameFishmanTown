"""Sprite Stack（精灵堆叠）小原型：用多层剪影把 2D 贴图挤出一点"厚度"。

这个文件回答一个问题：
    "Pygame 没有 3D，能不能让一棵树、一栋房子看起来有体积？"

思路（三步）
------------
1. 取一张现成的 2D 贴图，作为最前面的第 0 层（保留全部细节）；
2. 用它的 alpha 轮廓复制出 depth-1 张纯色剪影，越靠后越暗；
3. 第 i 层向右上偏移 i * step，按"从最后一层（最远）到第 0 层（最近）"
   的顺序 blit 到一张更大的透明画布上。

几何约定（本文件所有函数都遵守）
--------------------------------
设层数 N = depth，每层偏移 step = (side, rise)，原图尺寸 w × h：

    合成画布宽 = w + (N - 1) * side
    合成画布高 = h + (N - 1) * rise

    y=0  ┌────────────────┐  ← 第 N-1 层（最远、最暗的剪影）
         │    后层剪影    │
         │   ┌──────────┐ │  ← 第 1 层（较近的剪影）
         │   │  原图    │ │  ← 第 0 层（最近，完整细节）
         └───┴──────────┴─┘  ← 画布底边 == 原图底边
         ↑                ↑
         原图左缘         向右挤出的厚度

- 第 0 层（原图）在合成画布里的位置是 (0, (N-1)*rise)；
- 合成画布只向右、向上扩张，左边和底边仍贴着原图；
- 所以绘制时只要把贴图 y 提前 (N-1)*rise，底边（base_y）就完全不变。
  这个补偿量由 stack_placement_shift() 算出，调用方（game/art.py 与
  game/tilemap.py）负责把它加到放置坐标上。

为什么不在主循环里每帧堆一次？
------------------------------
合成一张图要 blit N 次。若每帧 60 FPS 对每个物件都重做，100 个物件 × 10 层
就是每秒 6 万次 blit。这里坚持"启动时合成一次，运行时一张图"：
make_tree_stack() / make_building_stack() 用 lru_cache 缓存合成结果；
游戏主循环里的 Drawable 仍然只调用一次 target.blit()。堆叠只是启动成本，
不是每帧成本。

原型边界（先知道它不做什么）
----------------------------
- 图层是从 2D 图的剪影挤出来的，不是真正的横截面：屋顶和侧墙共用同一种
  剪影颜色，没有独立纹理。要更真实，需要手绘每一层（或从体素数据切片）。
- 不能旋转：换视角要为每个朝向预渲染一张合成图，而不是运行时逐层 rotate()。
- 没有透视缩放、没有光照模型；它只是"看起来厚一点"的 2.5D 小技巧。
"""

from __future__ import annotations

import pygame

# 每远离正面一层，就向右 side 像素、向上 rise 像素。
# 取 (2, 2) 是像素风里比较克制的厚度：例如 depth=9 时只多出 16×16 像素，
# 不会把一棵 64×80 的树撑成庞然大物，又能看出侧面的暗部。
DEFAULT_STACK_STEP: tuple[int, int] = (2, 2)


def _validate_depth(depth: int) -> None:
    """层数至少为 1：0 层什么都没有，负数更没有意义。"""
    if depth < 1:
        raise ValueError("Sprite Stack 至少需要 1 层")


def _validate_step(step: tuple[int, int]) -> tuple[int, int]:
    """检查每层偏移，返回 (side, rise)。

    允许 side=0（只向上堆，正视一点的挤出），也允许 rise=0（只向右错切），
    但不允许负数（那会让画布缩到原图左边/下边，破坏"底边不动"的约定），
    也不允许 (0, 0)（所有层完全重合，堆了等于没堆）。
    """
    side, rise = step
    if side < 0 or rise < 0:
        raise ValueError("step 的横向/纵向偏移不能为负数")
    if side == 0 and rise == 0:
        raise ValueError("step 不能是 (0, 0)，否则各层完全重叠")
    return side, rise


def stack_growth(depth: int, step: tuple[int, int] = DEFAULT_STACK_STEP) -> tuple[int, int]:
    """返回 N 层合成后，画布相对单层贴图增加的 (宽, 高)。

    调用方常拿它来算预期尺寸或测试尺寸是否吻合，例如：
    depth=10、step=(2, 2) → (18, 18)。
    """
    _validate_depth(depth)
    side, rise = _validate_step(step)
    return (depth - 1) * side, (depth - 1) * rise


def stack_placement_shift(
    depth: int,
    step: tuple[int, int] = DEFAULT_STACK_STEP,
) -> tuple[int, int]:
    """返回放置合成图时，要加到原 2D 贴图 (x, y) 上的偏移 (dx, dy)。

    为什么只有 y 变、x 不变？
    compose_stack() 把原图放在合成画布的 (0, (N-1)*rise)，画布只向右上方长，
    所以合成图左上角 = 原图左上角 + (0, -(N-1)*rise)。
    把这个偏移加到 Drawable.y 上，合成图里的第 0 层就会重新落回原来的位置，
    底边（base_y）也保持不变；玩家看到的碰撞盒、y 排序全都无需改动。
    """
    _validate_depth(depth)
    _, rise = _validate_step(step)
    return 0, -(depth - 1) * rise


def compose_stack(
    layers: list[pygame.Surface],
    step: tuple[int, int] = DEFAULT_STACK_STEP,
) -> pygame.Surface:
    """把多层同尺寸贴图合成为一张 Surface（本原型的核心算法）。

    参数
    ----
    layers:
        从近到远排列的图层列表：layers[0] 是正面原图，layers[-1] 是最远层。
        所有层必须同尺寸，且带 alpha 通道（SRCALPHA）。
    step:
        每远离一层，向右、向上各偏移多少像素。

    绘制顺序
    --------
    从 index = N-1 倒着画到 0（画家算法：远的先画，近的后画盖住它）。
    第 index 层的左上角在合成画布上的坐标是：

        x = index * side
        y = (N - 1 - index) * rise

    因此 index=0 在左下 (0, (N-1)*rise)，index=N-1 在右上 ((N-1)*side, 0)。

    边界
    ----
    - 空列表 → ValueError；
    - 图层尺寸不一致 → ValueError（否则无法对齐像素）。
    """
    layers = list(layers)
    if not layers:
        raise ValueError("compose_stack 至少需要一层")
    side, rise = _validate_step(step)
    growth_x, growth_y = stack_growth(len(layers), step)

    width, height = layers[0].get_size()
    for index, layer in enumerate(layers):
        if layer.get_size() != (width, height):
            raise ValueError(
                f"第 {index} 层尺寸 {layer.get_size()} 与第 0 层 {(width, height)} 不一致"
            )

    # 合成画布必须带 SRCALPHA，否则透明区域会被填成不透明黑色。
    canvas = pygame.Surface(
        (width + growth_x, height + growth_y),
        pygame.SRCALPHA,
    )

    count = len(layers)
    for index in range(count - 1, -1, -1):
        # 从最远层往第 0 层画；index=0 时恰好落回 (0, (count-1)*rise)。
        canvas.blit(layers[index], (index * side, (count - 1 - index) * rise))
    return canvas


def make_silhouette_layer(
    source: pygame.Surface,
    color: tuple[int, int, int],
    shade: float = 1.0,
) -> pygame.Surface:
    """把一张带透明背景的图变成同尺寸的纯色剪影层。

    做法：
    1. pygame.mask.from_surface(source) 按 alpha > 127 提取"有像素"的区域；
    2. mask.to_surface(setcolor=..., unsetcolor=...) 把有像素的地方涂成指定颜色；
    3. shade 是明暗系数（0~1），越靠后的层传得越小，剪影就越暗。

    注意：范围外的像素用 (0, 0, 0, 0)，即完全透明；to_surface 不传 surface
    时会新建一张每像素带 alpha 的画布。
    """
    red = max(0, min(255, round(color[0] * shade)))
    green = max(0, min(255, round(color[1] * shade)))
    blue = max(0, min(255, round(color[2] * shade)))
    mask = pygame.mask.from_surface(source)
    return mask.to_surface(
        setcolor=(red, green, blue, 255),
        unsetcolor=(0, 0, 0, 0),
    )


def extrude_stack(
    source: pygame.Surface,
    depth: int = 9,
    step: tuple[int, int] = DEFAULT_STACK_STEP,
    *,
    base_color: tuple[int, int, int] | None = None,
    near_shade: float = 0.80,
    far_shade: float = 0.46,
) -> pygame.Surface:
    """用 source 的轮廓自动挤出 depth 层，返回预渲染好的单张合成图。

    这是"剪影版"的 Sprite Stack：
    - 第 0 层：source 原图（保留门、窗、树冠高光等全部细节）；
    - 第 1..depth-1 层：用 source 的 alpha 轮廓生成的纯色剪影，
      明暗从 near_shade（靠近正面）线性过渡到 far_shade（最远），
      让侧面看起来比正面暗，产生体积感。

    参数
    ----
    source:
        现成的 2D 贴图，透明背景（SRCALPHA）。
    depth:
        总层数，默认 9。层数越大越厚，但启动时合成越久。
    step:
        每层向右、向上的偏移，默认 (2, 2)。
    base_color:
        剪影的底色；不传时用 pygame.transform.average_color 的加权平均色，
        即忽略透明像素、按 alpha 加权后的"贴图平均色"。
    near_shade / far_shade:
        最靠近正面 / 最远剪影层的明暗系数，范围 0~1。

    返回
    ----
    一张新的 SRCALPHA Surface，尺寸为
    (w + (depth-1)*side, h + (depth-1)*rise)。放置偏移见 stack_placement_shift()。
    """
    _validate_depth(depth)
    _validate_step(step)

    # depth=1 时没有"后层"，直接返回副本，避免与调用方共享可变 Surface。
    if depth == 1:
        return source.copy()

    if base_color is None:
        # average_color(consider_alpha=True) 会把透明像素的权重当作 0，
        # 返回的[:3] 就是 RGB 三通道，正好可以当剪影的主色。
        base_color = pygame.transform.average_color(source, consider_alpha=True)[:3]

    layers: list[pygame.Surface] = [source]
    for index in range(1, depth):
        # t=0 是紧挨原图的第一层（较亮），t=1 是最远层（最暗）。
        t = index / (depth - 1)
        shade = near_shade + (far_shade - near_shade) * t
        layers.append(make_silhouette_layer(source, base_color, shade))

    return compose_stack(layers, step)


__all__ = [
    "DEFAULT_STACK_STEP",
    "compose_stack",
    "extrude_stack",
    "make_silhouette_layer",
    "stack_growth",
    "stack_placement_shift",
]
