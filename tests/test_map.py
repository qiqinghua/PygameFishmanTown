"""地图测试：确保路是通的、NPC 不会被建筑或树围死。

这些测试是地图设计的"保险丝"。你以后改 tilemap.py 时，
只要跑一遍测试，就能知道有没有把某条路堵上。
"""

from __future__ import annotations

import os
import unittest

# 必须在初始化显示设备前指定 dummy 驱动，适合没有桌面的测试环境。
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame

from game.tilemap import FENCE, GRASS, SAND, TREE, WATER, TownMap


class TownMapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        pygame.init()
        # 地图预渲染需要 convert()，convert 需要一个 display surface。
        pygame.display.set_mode((64, 64))

    def setUp(self) -> None:
        self.town = TownMap()

    def test_spawn_is_walkable(self) -> None:
        self.assertTrue(self.town.tile_walkable(*self.town.spawn_tile))

    def test_every_npc_is_reachable(self) -> None:
        for npc_id in self.town.npc_tiles:
            # subTest 让循环中的每个 NPC 单独报告失败，不会在第一个失败处中止。
            with self.subTest(npc=npc_id):
                self.assertTrue(self.town.npc_reachable(npc_id))

    def test_every_npc_has_building(self) -> None:
        for npc_id in self.town.npc_tiles:
            with self.subTest(npc=npc_id):
                self.assertIsNotNone(self.town.building_for(npc_id))

    def test_npc_tiles_do_not_overlap_buildings_or_boats(self) -> None:
        for npc_id, (col, row) in self.town.npc_tiles.items():
            rect = pygame.Rect(col * 32, row * 32, 32, 32)
            for solid in self.town.solid_rects:
                with self.subTest(npc=npc_id):
                    self.assertFalse(rect.colliderect(solid))

    def test_terrain_contains_expected_features(self) -> None:
        # 海、河、沙滩、路、桥、树、栅栏都应该真的出现在地图里。
        codes = {code for row in self.town.grid for code in row}
        for code in (WATER, SAND, GRASS, TREE, FENCE):
            with self.subTest(code=code):
                self.assertIn(code, codes)

    def test_water_is_not_walkable(self) -> None:
        # 找一格水，确认碰撞函数拒绝它。
        for row_index, row in enumerate(self.town.grid):
            for col_index, code in enumerate(row):
                if code == WATER:
                    self.assertFalse(self.town.tile_walkable(col_index, row_index))
                    return
        self.fail("地图里没有水")

    def test_rect_walkable_rejects_out_of_bounds(self) -> None:
        rect = pygame.Rect(-10, -10, 20, 12)
        self.assertFalse(self.town.rect_walkable(rect))


if __name__ == "__main__":
    unittest.main()
