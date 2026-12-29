"""Sprite Stack 原型的契约测试：只守"几何与接入"，不评判"好不好看"。

这些测试分两层：
1. game/sprite_stack.py 的纯几何：
   - compose_stack 画布只向右、向上扩张，第 0 层（原图）落在 (0, (N-1)*rise)；
   - stack_placement_shift 算出的偏移能把合成图重新按回原来的底边；
   - extrude_stack 只生成 SRCALPHA 合成图，尺寸增量就是 (N-1)*step；
   - 非法参数（0 层、空列表、尺寸不一致、step=(0,0)）要明确抛 ValueError。
2. game/tilemap.py 的接入：
   - 海生船屋和 (16, 17) 的树确实使用堆叠贴图；
   - 贴图只"向上长、向右长"，Drawable.base_y 和碰撞矩形完全没变。

为什么不用真实显示窗口？
    和 test_map.py 一样，这里只需要 dummy 驱动和 64x64 的 display surface：
    地图的地面预渲染会调用 Surface.convert()，它要求存在 display surface。
    测试不截图、不显示，尺寸不重要，存在即可。
"""

from __future__ import annotations

import os
import unittest

# 必须在 import pygame / 初始化显示设备之前指定，避免在无桌面的 CI 上找真实窗口。
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame

from game.art import (
    BUILDING_STACK_DEPTH,
    BUILDING_STACK_SHIFT,
    TREE_STACK_DEPTH,
    TREE_STACK_SHIFT,
    make_building,
    make_building_stack,
    make_tree,
    make_tree_stack,
)
from game.sprite_stack import (
    DEFAULT_STACK_STEP,
    compose_stack,
    extrude_stack,
    make_silhouette_layer,
    stack_growth,
    stack_placement_shift,
)
from game.tilemap import TILE, TownMap


def _solid_layer(size: tuple[int, int], color: tuple[int, int, int, int]) -> pygame.Surface:
    """生成一块纯色、带 alpha 的测试图层。"""
    layer = pygame.Surface(size, pygame.SRCALPHA)
    layer.fill(color)
    return layer


class SpriteStackGeometryTests(unittest.TestCase):
    """纯几何：不创建地图，只验证合成坐标与偏移公式。"""

    @classmethod
    def setUpClass(cls) -> None:
        pygame.init()
        # 堆叠函数本身只用 SRCALPHA Surface；这里建 display surface 是为了
        # 和地图测试保持同样的环境（convert/convert_alpha 需要它）。
        pygame.display.set_mode((64, 64))

    def test_compose_stack_anchor_and_draw_order(self) -> None:
        """第 0 层红在左下，越远越靠右上；近层盖住远层。"""
        red = _solid_layer((2, 2), (255, 0, 0, 255))
        green = _solid_layer((2, 2), (0, 255, 0, 255))
        blue = _solid_layer((2, 2), (0, 0, 255, 255))

        stacked = compose_stack([red, green, blue], step=(1, 1))

        # 2x2 原图 + (3-1)*1 的宽高增量 = 4x4。
        self.assertEqual(stacked.get_size(), (4, 4))
        # 第 0 层（红）在 (0, 2)：左下角，底边与画布底边重合。
        self.assertEqual(tuple(stacked.get_at((0, 2))), (255, 0, 0, 255))
        # 第 1 层（绿）在 (1, 1)。
        self.assertEqual(tuple(stacked.get_at((1, 1))), (0, 255, 0, 255))
        # 第 2 层（蓝，最远）在 (2, 0)：右上角。
        self.assertEqual(tuple(stacked.get_at((2, 0))), (0, 0, 255, 255))
        # (1, 2) 同时被红和绿覆盖：红是后画（更近）的，所以必须是红。
        self.assertEqual(tuple(stacked.get_at((1, 2))), (255, 0, 0, 255))
        # 右下角 (3, 3) 没有被任何层覆盖，应当保持透明。
        self.assertEqual(stacked.get_at((3, 3)).a, 0)

    def test_placement_shift_keeps_bottom_edge(self) -> None:
        """按 stack_placement_shift 放置后，合成图底边仍等于原图底边。"""
        depth = 5
        step = (2, 3)
        layer = _solid_layer((4, 4), (10, 20, 30, 255))
        stacked = compose_stack([layer] * depth, step=step)

        growth_x, growth_y = stack_growth(depth, step)
        shift_x, shift_y = stack_placement_shift(depth, step)

        self.assertEqual((growth_x, growth_y), (8, 12))
        self.assertEqual((shift_x, shift_y), (0, -12))

        # 假设原图左上角在世界坐标 (100, 200)，原图底边是 204。
        original_top = 200
        original_bottom = original_top + 4
        placed_x = 100 + shift_x
        placed_y = original_top + shift_y
        self.assertEqual(placed_x, 100)
        # 合成图变高了 12px，但它的顶边提前了 12px，所以底边不动。
        self.assertEqual(placed_y + stacked.get_height(), original_bottom)
        # 合成图里的第 0 层位于 (0, 12)，换算回世界坐标正好是 (100, 200)。
        self.assertEqual((placed_x + 0, placed_y + 12), (100, 200))

    def test_extrude_stack_grows_up_and_right_only(self) -> None:
        """第 0 层保留原色，最远层是变暗的剪影；画布只向上/向右扩张。"""
        source = _solid_layer((8, 6), (10, 20, 30, 255))

        stacked = extrude_stack(
            source,
            depth=4,
            step=(2, 1),
            base_color=(100, 100, 100),
            near_shade=0.8,
            far_shade=0.4,
        )

        # 宽 + 3*2 = 14，高 + 3*1 = 9。
        self.assertEqual(stacked.get_size(), (14, 9))
        self.assertTrue(stacked.get_flags() & pygame.SRCALPHA)

        # 原图（第 0 层）在 (0, 3)，颜色没有被改。
        self.assertEqual(tuple(stacked.get_at((0, 3))), (10, 20, 30, 255))
        self.assertEqual(tuple(stacked.get_at((7, 8))), (10, 20, 30, 255))
        # 最远层（index=3）在 (6, 0)，按 far_shade=0.4 涂成 (40, 40, 40)。
        self.assertEqual(tuple(stacked.get_at((6, 0))), (40, 40, 40, 255))

        # depth=1 时没有后层：尺寸不变，但返回的是副本，不共享原对象。
        single = extrude_stack(source, depth=1)
        self.assertIsNot(single, source)
        self.assertEqual(single.get_size(), source.get_size())

    def test_silhouette_follows_alpha_shape(self) -> None:
        """剪影层只覆盖原图不透明的地方，并按 shade 调暗。"""
        source = pygame.Surface((6, 6), pygame.SRCALPHA)
        source.fill((0, 0, 0, 0))
        # 只在 (2, 2) 画一个 2x2 的不透明小方块。
        pygame.draw.rect(source, (120, 60, 30, 255), (2, 2, 2, 2))

        layer = make_silhouette_layer(source, (100, 50, 20), shade=0.5)

        self.assertEqual(layer.get_size(), source.get_size())
        self.assertEqual(layer.get_at((0, 0)).a, 0)
        self.assertEqual(layer.get_at((4, 4)).a, 0)
        self.assertEqual(tuple(layer.get_at((2, 2))), (50, 25, 10, 255))

    def test_invalid_stack_arguments_raise_value_error(self) -> None:
        """边界情况要显式报错，而不是悄悄生成错误的图。"""
        layer = _solid_layer((2, 2), (1, 2, 3, 255))
        with self.assertRaises(ValueError):
            compose_stack([])
        with self.assertRaises(ValueError):
            compose_stack([layer, _solid_layer((3, 2), (1, 2, 3, 255))])
        with self.assertRaises(ValueError):
            extrude_stack(layer, depth=0)
        with self.assertRaises(ValueError):
            stack_placement_shift(5, (0, 0))
        with self.assertRaises(ValueError):
            stack_placement_shift(5, (-1, 2))


class SpriteStackArtTests(unittest.TestCase):
    """美术工厂与地图接入：验证缓存、尺寸、底边锚定和碰撞不受影响。"""

    @classmethod
    def setUpClass(cls) -> None:
        pygame.init()
        pygame.display.set_mode((64, 64))

    def test_stacked_art_is_cached_and_larger(self) -> None:
        """make_*_stack 有缓存，尺寸只增加 (depth-1)*step。"""
        plain_tree = make_tree(0)
        stacked_tree = make_tree_stack(0)
        tree_growth = stack_growth(TREE_STACK_DEPTH, DEFAULT_STACK_STEP)

        self.assertIs(stacked_tree, make_tree_stack(0))
        self.assertEqual(
            stacked_tree.get_size(),
            (plain_tree.get_width() + tree_growth[0], plain_tree.get_height() + tree_growth[1]),
        )
        self.assertEqual(TREE_STACK_SHIFT, (0, -tree_growth[1]))

        plain_house = make_building("海生船屋", 160, 96, "house", (146, 80, 66))
        stacked_house = make_building_stack("海生船屋", 160, 96, "house", (146, 80, 66))
        house_growth = stack_growth(BUILDING_STACK_DEPTH, DEFAULT_STACK_STEP)

        self.assertIs(stacked_house, make_building_stack("海生船屋", 160, 96, "house", (146, 80, 66)))
        self.assertEqual(
            stacked_house.get_size(),
            (plain_house.get_width() + house_growth[0], plain_house.get_height() + house_growth[1]),
        )
        self.assertEqual(BUILDING_STACK_SHIFT, (0, -house_growth[1]))

    def test_town_map_uses_stacked_prototype_without_changing_footprint(self) -> None:
        """原型物件只换贴图：底边/base_y 不变，其他建筑仍走普通贴图。"""
        town = TownMap()

        # ---- 建筑：只有海生船屋 stacked=True ----
        house = town.building_for("chen_haisheng")
        self.assertIsNotNone(house)
        assert house is not None  # 让静态类型检查也知道不是 None
        self.assertTrue(house.stacked)
        stacked_ids = [
            npc_id for npc_id, building in town.buildings.items() if building.stacked
        ]
        self.assertEqual(stacked_ids, ["chen_haisheng"])

        house_drawable = next(
            item for item in town.drawables if item.solid_rect == house.rect
        )
        house_growth = stack_growth(BUILDING_STACK_DEPTH, DEFAULT_STACK_STEP)
        self.assertEqual(
            house_drawable.surface.get_size(),
            (house.rect.width + house_growth[0], house.rect.height + house_growth[1]),
        )
        self.assertEqual(house_drawable.base_y, house.rect.bottom)
        self.assertEqual(house_drawable.y, house.rect.y + BUILDING_STACK_SHIFT[1])
        self.assertEqual(
            house_drawable.y + house_drawable.surface.get_height(),
            house.rect.bottom,
        )
        # 碰撞矩形没有因为贴图变大而变大。
        self.assertEqual(house.rect.size, (5 * TILE, 3 * TILE))

        # ---- 树：(16, 17) 使用堆叠贴图，base_y 仍是格子底边 ----
        tree_rect = pygame.Rect(16 * TILE, 17 * TILE, TILE, TILE)
        tree_drawable = next(
            item for item in town.drawables if item.solid_rect == tree_rect
        )
        tree_growth = stack_growth(TREE_STACK_DEPTH, DEFAULT_STACK_STEP)
        self.assertEqual(
            tree_drawable.surface.get_size(),
            (64 + tree_growth[0], 80 + tree_growth[1]),
        )
        self.assertEqual(tree_drawable.base_y, 17 * TILE + TILE)
        self.assertEqual(
            tree_drawable.y,
            17 * TILE - 48 + TREE_STACK_SHIFT[1],
        )
        self.assertEqual(
            tree_drawable.y + tree_drawable.surface.get_height(),
            17 * TILE + TILE,
        )


if __name__ == "__main__":
    unittest.main()
