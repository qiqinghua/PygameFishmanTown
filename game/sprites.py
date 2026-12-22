"""角色实体：玩家和 NPC 的移动、朝向、动画、脚下碰撞盒。

关键概念：**脚底碰撞盒**
如果整个 32x48 的精灵都参与碰撞，角色会因为"头顶"碰到树枝而走不过去，
看起来非常怪。所以真正参与碰撞的只有脚下一小块 20x12 的矩形：

        ┌────────┐  ← 精灵（只负责画）
        │  角色  │
        └────────┘
          ┌──┐      ← feet_rect（只负责碰撞）

这样上半身可以叠在建筑/树后面，脚却不会穿墙。

坐标约定
--------
`x, y` 是"脚底中心"：
- x 往右增大；
- y 往下增大（pygame 屏幕坐标）；
- 画精灵时向左上偏移，让脚底正好落在 (x, y)。
"""

from __future__ import annotations

import math

import pygame

from game.art import make_character_frames, make_shadow
from settings import (
    PLAYER_FEET_HEIGHT,
    PLAYER_FEET_WIDTH,
    PLAYER_SPEED,
)

# 行走动画切换间隔（秒）。数值越小，腿倒腾得越快。
WALK_FRAME_TIME = 0.14

# 四个方向对应的单位向量，用于"朝玩家看"和 NPC 的朝向判断。
_DIRECTION_VECTORS = {
    "down": (0, 1),
    "up": (0, -1),
    "left": (-1, 0),
    "right": (1, 0),
}


class Actor:
    """玩家和 NPC 的共同基类：位置、朝向、动画帧、绘制。"""

    def __init__(
        self,
        name: str,
        look_id: str,
        x: float,
        y: float,
        *,
        speed: float = 0.0,
    ) -> None:
        self.name = name
        self.look_id = look_id
        self.x = float(x)
        self.y = float(y)
        self.speed = float(speed)
        self.direction = "down"
        self.moving = False
        self.anim_time = 0.0
        self.frame = 0
        self.frames = make_character_frames(look_id)

    # ------------------------------------------------------------------
    # 几何
    # ------------------------------------------------------------------

    @property
    def feet_rect(self) -> pygame.Rect:
        """以脚底中心构造碰撞矩形。"""
        # Rect(left, top, width, height) 接受像素坐标；这里 +2 是脚底对齐偏移。
        # 位置保留浮点精度，只有构造 pygame 整数矩形时才 round。
        return pygame.Rect(
            round(self.x - PLAYER_FEET_WIDTH / 2),
            round(self.y - PLAYER_FEET_HEIGHT + 2),
            PLAYER_FEET_WIDTH,
            PLAYER_FEET_HEIGHT,
        )

    @property
    def base_y(self) -> float:
        """y 排序用的基准线：脚底越靠下，越晚绘制（越靠前）。"""
        return self.y

    def distance_to(self, other: "Actor") -> float:
        return math.hypot(self.x - other.x, self.y - other.y)

    def face_towards(self, other: "Actor") -> None:
        """让 NPC 面向玩家。比较 dx/dy 绝对值，取更明显的那个轴。"""
        dx = other.x - self.x
        dy = other.y - self.y
        if abs(dx) > abs(dy):
            self.direction = "right" if dx > 0 else "left"
        else:
            self.direction = "down" if dy > 0 else "up"

    # ------------------------------------------------------------------
    # 动画
    # ------------------------------------------------------------------

    def update_animation(self, dt: float) -> None:
        if self.moving:
            self.anim_time += dt
            # 0/1/2 循环：站立 -> 迈左脚 -> 迈右脚 -> 站立……
            self.frame = 1 + int(self.anim_time / WALK_FRAME_TIME) % 2
        else:
            self.anim_time = 0.0
            self.frame = 0

    # ------------------------------------------------------------------
    # 绘制
    # ------------------------------------------------------------------

    def draw(self, target: pygame.Surface, camera) -> None:
        # 相机只改变绘制位置；self.x/self.y 始终保持世界坐标。
        screen_x, screen_y = camera.world_to_screen(self.x, self.y)

        # 影子：固定 28x10，稍微比脚宽一点，看起来更自然。
        shadow = make_shadow(28, 10)
        target.blit(shadow, (screen_x - 14, screen_y - 8))

        # 精灵 32x48，脚底对齐 (screen_x, screen_y)。
        image = self.frames[self.direction][self.frame]
        target.blit(image, (screen_x - 16, screen_y - 46))

    def name_anchor(self, camera) -> tuple[int, int]:
        """名字标签的锚点（屏幕坐标）。由 world 在地面物件画完之后统一画。"""
        screen_x, screen_y = camera.world_to_screen(self.x, self.y)
        return screen_x, screen_y - 54


class Player(Actor):
    """玩家：读取键盘方向键，做轴分离碰撞。"""

    def __init__(self, x: float, y: float) -> None:
        super().__init__("你", "player", x, y, speed=PLAYER_SPEED)

    def update(
        self,
        dt: float,
        keys,
        town_map,
        npcs: list[Actor],
    ) -> None:
        """每帧更新玩家位置。

        轴分离碰撞：
           先尝试水平移动，撞了就取消水平；
           再尝试垂直移动，撞了就取消垂直。
        这样贴着墙走的时候可以顺滑地"滑"过去，而不是整个卡死。
        """
        dx = 0.0
        dy = 0.0
        if keys[pygame.K_LEFT] or keys[pygame.K_a]:
            dx -= 1.0
        if keys[pygame.K_RIGHT] or keys[pygame.K_d]:
            dx += 1.0
        if keys[pygame.K_UP] or keys[pygame.K_w]:
            dy -= 1.0
        if keys[pygame.K_DOWN] or keys[pygame.K_s]:
            dy += 1.0

        self.moving = dx != 0 or dy != 0
        if not self.moving:
            self.update_animation(dt)
            return

        # 斜着走时速度不能变成 1.414 倍，所以先归一化。
        # hypot(dx, dy) = sqrt(dx² + dy²)，除以长度得到单位方向向量。
        length = math.hypot(dx, dy)
        dx /= length
        dy /= length

        # 朝向优先看水平方向；只按上下时再看垂直。
        if abs(dx) > 0:
            self.direction = "right" if dx > 0 else "left"
        elif abs(dy) > 0:
            self.direction = "down" if dy > 0 else "up"

        # 速度单位是像素/秒，dt 单位是秒，因此位移单位为像素。
        step_x = dx * self.speed * dt
        step_y = dy * self.speed * dt

        # 两次分别测试候选脚底位置；第一次成功后，第二次使用更新后的 x。
        if self._can_stand(self.x + step_x, self.y, town_map, npcs):
            self.x += step_x
        if self._can_stand(self.x, self.y + step_y, town_map, npcs):
            self.y += step_y

        self.update_animation(dt)

    def _can_stand(
        self,
        x: float,
        y: float,
        town_map,
        npcs: list[Actor],
    ) -> bool:
        """给定一个新脚底位置，判断能不能站过去。"""
        feet = pygame.Rect(
            round(x - PLAYER_FEET_WIDTH / 2),
            round(y - PLAYER_FEET_HEIGHT + 2),
            PLAYER_FEET_WIDTH,
            PLAYER_FEET_HEIGHT,
        )
        if not town_map.rect_walkable(feet):
            return False
        # 不允许直接穿过 NPC 的脚。否则玩家会和 NPC 叠在一起，很怪。
        # any 在发现第一个重叠时即可停止；colliderect 判断矩形是否有面积重叠。
        return not any(feet.colliderect(npc.feet_rect) for npc in npcs)


class NPC(Actor):
    """居民：不移动，玩家靠近时转头看向玩家。"""

    def __init__(
        self,
        character_id: str,
        name: str,
        x: float,
        y: float,
        *,
        home_name: str,
    ) -> None:
        super().__init__(name, character_id, x, y, speed=0.0)
        self.character_id = character_id
        self.home_name = home_name
        self.default_direction = "down"

    def update(self, dt: float, player: Player, near: bool) -> None:
        if near:
            self.face_towards(player)
        else:
            self.direction = self.default_direction
        self.moving = False
        self.update_animation(dt)

    def __repr__(self) -> str:
        return f"NPC({self.name}, {self.home_name})"
