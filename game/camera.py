"""摄像机：让窗口跟着玩家移动，并在地图边缘停住。

如果地图比窗口大，摄像机就是一个"取景框"：
    screen_x = world_x - camera.x

摄像机自身只保存左上角在世界里的坐标 (x, y)。
每帧把镜头向玩家插值（lerp）一点点，而不是瞬间贴死，
这样走起来会有轻微的跟随感，不会像画面被钉在角色身上。
"""

from __future__ import annotations

import math

import pygame

from settings import SCREEN_HEIGHT, SCREEN_WIDTH


class Camera:
    def __init__(self, map_width: int, map_height: int) -> None:
        self.map_width = map_width
        self.map_height = map_height
        self.x = 0.0
        self.y = 0.0

    def _clamp(self) -> None:
        """镜头不能越过地图边界。地图比窗口小时，居中显示。"""
        max_x = max(0, self.map_width - SCREEN_WIDTH)
        max_y = max(0, self.map_height - SCREEN_HEIGHT)
        if self.map_width <= SCREEN_WIDTH:
            self.x = (self.map_width - SCREEN_WIDTH) / 2
        else:
            self.x = min(max(self.x, 0), max_x)
        if self.map_height <= SCREEN_HEIGHT:
            self.y = (self.map_height - SCREEN_HEIGHT) / 2
        else:
            self.y = min(max(self.y, 0), max_y)

    def snap_to(self, target_x: float, target_y: float) -> None:
        """立刻把镜头对准目标（初始化时用）。"""
        self.x = target_x - SCREEN_WIDTH / 2
        self.y = target_y - SCREEN_HEIGHT / 2
        self._clamp()

    def follow(self, target_x: float, target_y: float, dt: float) -> None:
        """平滑跟随。

        用 `1 - exp(-k*dt)` 而不是固定 `0.1`：
        这样不管帧率是 30 还是 144，跟随速度都一致。
        """
        desired_x = target_x - SCREEN_WIDTH / 2
        desired_y = target_y - SCREEN_HEIGHT / 2
        # 8.0 控制跟随响应快慢；dt 以秒计，系数随真实时间而非帧数变化。
        factor = 1.0 - math.exp(-8.0 * dt)
        self.x += (desired_x - self.x) * factor
        self.y += (desired_y - self.y) * factor
        self._clamp()

    @property
    def ix(self) -> int:
        """取整后的镜头坐标。像素画必须用整数偏移，否则纹理会抖动。"""
        return round(self.x)

    @property
    def iy(self) -> int:
        return round(self.y)

    def world_to_screen(self, x: float, y: float) -> tuple[int, int]:
        # 世界坐标减去镜头左上角，再取整供像素绘制使用；不会修改世界位置。
        return round(x - self.x), round(y - self.y)

    def apply(self, rect: pygame.Rect) -> pygame.Rect:
        # Rect.move 返回平移后的新矩形，原始世界坐标矩形保持不变。
        return rect.move(-self.ix, -self.iy)

    @property
    def view_rect(self) -> pygame.Rect:
        return pygame.Rect(self.ix, self.iy, SCREEN_WIDTH, SCREEN_HEIGHT)
