"""World：把地图、角色、摄像机、对话框和对话引擎组装成一个可运行场景。

主循环只做三件事：
    world.handle_event(event)   处理键盘/文本输入/退出
    world.update(dt, keys)      推进动画、移动、网络结果
    world.draw(screen)          画地面 -> 按 y 排序画物件/角色 -> 画 UI

学习提示：这是整个项目最适合"顺着读"的文件。
读完它，你就知道一帧画面是怎么从数据变成像素的。
"""

from __future__ import annotations

import math
import queue
import threading

import pygame

from data import load_characters
from dialogue_engine import DialogueEngine, Reply
from game.camera import Camera
from game.sprites import NPC, Player
from game.tilemap import Building, TownMap
from game.ui import DialogueBox, HUD, HistoryOverlay, draw_panel
from settings import (
    INTERACT_DISTANCE,
    MAP_COLS,
    MAP_ROWS,
    SCREEN_HEIGHT,
    SCREEN_WIDTH,
    TILE,
    load_font,
)

# 固定选项对应的玩家台词。索引和 ui.DIALOGUE_OPTIONS 的前三项一一对应；
# 自由输入框提交的文字会绕过这张表，直接作为 player_text 传进 _start_reply()。
PLAYER_LINES = (
    "今天过得怎么样？",
    "你最近在忙什么？",
    "这小镇有什么新鲜事吗？",
)


class World:
    def __init__(self) -> None:
        self.town_map = TownMap()
        self.characters = {character.id: character for character in load_characters()}
        self.engine = DialogueEngine(self.characters.values())

        # 玩家出生在桥南边的路上。
        # 格子左上角乘 TILE 换算为世界像素；x 取格子中心，y 靠近格子底部。
        spawn_col, spawn_row = self.town_map.spawn_tile
        self.player = Player(
            spawn_col * TILE + TILE / 2,
            spawn_row * TILE + TILE - 6,
        )

        # 按 data.py / tilemap.py 的配置创建 NPC。
        self.npcs: list[NPC] = []
        for character_id, (col, row) in self.town_map.npc_tiles.items():
            character = self.characters[character_id]
            building = self.town_map.building_for(character_id)
            home_name = building.name if building else "渔夫小镇"
            npc = NPC(
                character_id,
                character.identity.name,
                col * TILE + TILE / 2,
                row * TILE + TILE - 6,
                home_name=home_name,
            )
            self.npcs.append(npc)

        self.camera = Camera(MAP_COLS * TILE, MAP_ROWS * TILE)
        self.camera.snap_to(self.player.x, self.player.y)

        self.dialogue_box = DialogueBox()
        self.hud = HUD()
        self.history = HistoryOverlay()
        self.near_npc: NPC | None = None

        # 后台线程把结果放进 queue；主线程每帧取一次。
        # queue.Queue 是线程安全的，比共享 list 更不容易出竞态。
        self._reply_queue: queue.Queue[tuple[str, Reply | None, str]] = queue.Queue()
        self._pending = False
        self._pending_npc_id: str | None = None
        self.debug = False

        self.name_font = load_font(14, bold=True)
        self.small_font = load_font(13)
        self.fps = 0.0

    # ------------------------------------------------------------------
    # 事件
    # ------------------------------------------------------------------

    def handle_event(self, event: pygame.event.Event) -> str | None:
        """处理一个 pygame 事件，返回 "quit" 表示退出游戏。"""
        if event.type == pygame.QUIT:
            return "quit"

        # 对话记录打开时，只把按键交给记录层（文本输入事件直接忽略）。
        if self.history.visible:
            if event.type == pygame.KEYDOWN:
                self.history.handle_key(event.key)
            return None

        # 对话框打开时，所有事件都交给它：普通模式只认 KEYDOWN，
        # 自由输入模式还会处理 TEXTINPUT / TEXTEDITING。
        if self.dialogue_box.visible:
            action = self.dialogue_box.handle_event(event)
            if action is None:
                return None
            kind, payload = action
            if kind == "close":
                self.dialogue_box.close()
            elif (
                kind == "choice"
                and isinstance(payload, int)
                and 0 <= payload < len(PLAYER_LINES)
            ):
                self._start_reply(PLAYER_LINES[payload])
            elif kind == "say" and isinstance(payload, str):
                # 固定选项和自由输入最终都落到同一个 _start_reply。
                self._start_reply(payload)
            return None

        if event.type != pygame.KEYDOWN:
            return None

        # 正常游玩状态
        if event.key == pygame.K_ESCAPE:
            return "quit"
        if event.key == pygame.K_F3:
            self.debug = not self.debug
            return None
        if event.key == pygame.K_h:
            self.history.toggle()
            return None
        if event.key in (pygame.K_e, pygame.K_SPACE):
            if self.near_npc is not None:
                self._open_dialogue(self.near_npc)
        return None

    def _open_dialogue(self, npc: NPC) -> None:
        character = self.characters[npc.character_id]
        greeting = self.engine.greeting(character)
        self.dialogue_box.open(npc, greeting)

    def _start_reply(self, player_text: str) -> None:
        """玩家选了选项或提交自由输入：开后台线程请求回复。"""
        if self._pending or self.dialogue_box.state is None:
            return

        player_text = player_text.strip()
        if not player_text:
            return

        npc = self.dialogue_box.state.npc
        self.dialogue_box.set_pending(player_text)
        self._pending = True
        self._pending_npc_id = npc.character_id

        character = self.characters[npc.character_id]

        def worker() -> None:
            try:
                reply = self.engine.say(character, player_text)
                self._reply_queue.put((npc.character_id, reply, ""))
            except Exception as exc:  # 任何意外都变成一句游戏内提示
                self._reply_queue.put((npc.character_id, None, str(exc)))

        # daemon=True：关窗口时线程不会阻止进程退出。
        # target 是无参线程函数；后台线程只送结果到队列，pygame 更新留在主线程。
        threading.Thread(target=worker, daemon=True, name="npc-reply").start()

    # ------------------------------------------------------------------
    # 每帧更新
    # ------------------------------------------------------------------

    def update(self, dt: float, keys) -> None:
        # 记录 FPS 给 F3 调试层用。
        if dt > 0:
            self.fps = 1.0 / dt

        # 1) 先处理后台线程的结果。
        self._drain_replies()

        # 2) 找最近的 NPC（对话中不重复计算提示）。
        self.near_npc = self._find_near_npc()

        # 3) 更新角色。对话打开时冻结玩家移动，但 NPC 仍会转头。
        if not self.dialogue_box.visible:
            self.player.update(dt, keys, self.town_map, self.npcs)
        else:
            self.player.moving = False
            self.player.update_animation(dt)

        for npc in self.npcs:
            near = self.player.distance_to(npc) <= INTERACT_DISTANCE
            npc.update(dt, self.player, near)

        # 4) 摄像机跟随。
        self.camera.follow(self.player.x, self.player.y, dt)

        # 5) UI 计时（打字机、思考点）。
        if self.dialogue_box.visible:
            self.dialogue_box.update(dt)

    def _drain_replies(self) -> None:
        """非阻塞地取出后台线程结果。"""
        try:
            # 无结果立即抛 queue.Empty；不能在主线程用阻塞 get 等待网络。
            npc_id, reply, error = self._reply_queue.get_nowait()
        except queue.Empty:
            return

        self._pending = False
        self._pending_npc_id = None

        if not self.dialogue_box.visible or self.dialogue_box.state is None:
            return
        if self.dialogue_box.state.npc.character_id != npc_id:
            return

        if reply is None:
            # 理论上很少发生：引擎自己会降级。这里再兜一层。
            reply = Reply(
                text=f"（{self.dialogue_box.state.npc.name}刚才走神了，没听清。）",
                via_api=False,
                reason=f"error:{error}",
            )
        self.dialogue_box.set_reply(
            reply.text,
            via_api=reply.via_api,
            reason=reply.reason,
        )

    def _find_near_npc(self) -> NPC | None:
        nearest: NPC | None = None
        best = INTERACT_DISTANCE
        for npc in self.npcs:
            distance = self.player.distance_to(npc)
            if distance < best:
                best = distance
                nearest = npc
        return nearest

    # ------------------------------------------------------------------
    # 绘制
    # ------------------------------------------------------------------

    def draw(self, screen: pygame.Surface) -> None:
        # 1) 地面：只取镜头看到的那一块。
        # blit(source, dest, area)：area 是源图的裁剪矩形，不是目标矩形。
        screen.blit(
            self.town_map.ground_surface,
            (0, 0),
            pygame.Rect(
                self.camera.ix,
                self.camera.iy,
                SCREEN_WIDTH,
                SCREEN_HEIGHT,
            ),
        )

        # 2) 所有需要 y 排序的东西：地图物件 + NPC + 玩家。
        #    排序键是 base_y（脚底/底部）。先画上面的，后画下面的；Sprite Stack 合成图也只是一个 Surface，按同一个 base_y 排序。
        drawables = list(self.town_map.drawables)
        drawables.extend(self.npcs)
        drawables.append(self.player)
        # key 提取脚底/底边的世界 y；较大的 y 后画，从而覆盖前面的对象。
        drawables.sort(key=lambda item: item.base_y)

        for item in drawables:
            if hasattr(item, "draw"):
                item.draw(screen, self.camera)

        # 3) 名字标签放在所有角色之后画，避免被树/建筑盖住。
        for npc in self.npcs:
            self._draw_name_tag(screen, npc)
        self._draw_interaction_marker(screen)

        # 4) UI
        self.hud.draw(
            screen,
            engine=self.engine,
            location=self._location_name(),
            near_npc=self.near_npc,
            dialogue_visible=self.dialogue_box.visible,
        )
        self.dialogue_box.draw(screen)
        self.history.draw(screen, self.engine.recent(40))

        if self.debug:
            self._draw_debug(screen)

    def _draw_name_tag(self, screen: pygame.Surface, npc: NPC) -> None:
        x, y = npc.name_anchor(self.camera)
        if not (-100 <= x <= SCREEN_WIDTH + 100 and -100 <= y <= SCREEN_HEIGHT + 100):
            return
        text = self.name_font.render(npc.name, True, (248, 240, 220))
        rect = text.get_rect(center=(x, y))
        panel = rect.inflate(12, 5)
        surf = pygame.Surface(panel.size, pygame.SRCALPHA)
        pygame.draw.rect(surf, (20, 28, 38, 190), surf.get_rect(), border_radius=4)
        screen.blit(surf, panel.topleft)
        screen.blit(text, rect)

    def _draw_interaction_marker(self, screen: pygame.Surface) -> None:
        """靠近可交谈 NPC 时，头顶浮一个上下跳动的感叹号。"""
        if self.near_npc is None or self.dialogue_box.visible:
            return
        x, y = self.near_npc.name_anchor(self.camera)
        # get_ticks 是初始化以来的毫秒数；正弦值在 -1 到 1，使标记上下摆动约 3 像素。
        bounce = int(math.sin(pygame.time.get_ticks() / 220.0) * 3)
        rect = pygame.Rect(x - 9, y - 24 + bounce, 18, 18)
        pygame.draw.rect(screen, (246, 196, 96), rect, border_radius=4)
        pygame.draw.rect(screen, (70, 52, 26), rect, width=2, border_radius=4)
        font = load_font(14, bold=True)
        mark = font.render("!", True, (48, 34, 18))
        screen.blit(mark, mark.get_rect(center=rect.center))

    # ------------------------------------------------------------------
    # 小工具：地点名、调试层
    # ------------------------------------------------------------------

    def _location_name(self) -> str:
        """根据玩家位置给 HUD 一个"我在哪"的名字。"""
        px, py = self.player.x, self.player.y

        # 木栈桥
        if 18 * TILE <= px <= 21 * TILE and py >= 31 * TILE:
            return "木栈桥"
        # 桥
        if 21 * TILE <= px <= 24 * TILE and 15 * TILE <= py <= 17 * TILE:
            return "石桥"
        # 南滩
        if py >= 28 * TILE:
            return "南滩"
        # 出生点附近：桥南边的路口
        if 18 * TILE <= px <= 20 * TILE and 17 * TILE <= py <= 21 * TILE:
            return "桥南路口"

        # 离哪栋建筑最近
        best: Building | None = None
        best_distance = 4 * TILE
        for building in self.town_map.buildings.values():
            distance = math.hypot(
                px - building.rect.centerx,
                py - building.rect.centery,
            )
            if distance < best_distance:
                best_distance = distance
                best = building
        if best is not None:
            return best.name

        # 主路
        if 15 * TILE <= py <= 17 * TILE:
            return "主路"
        return "渔夫小镇"

    def _draw_debug(self, screen: pygame.Surface) -> None:
        """F3 调试层：碰撞盒、NPC 站位、FPS。

        学习建议：第一次跑起来就按 F3 走一圈。
        你会直观看到"脚底碰撞盒"比精灵小很多，以及哪些格子不能走。
        """
        overlay = pygame.Surface((SCREEN_WIDTH, SCREEN_HEIGHT), pygame.SRCALPHA)

        # 所有实体碰撞矩形
        for rect in self.town_map.solid_rects:
            pygame.draw.rect(
                overlay,
                (240, 90, 90, 110),
                rect.move(-self.camera.ix, -self.camera.iy),
                width=1,
            )

        for npc in self.npcs:
            pygame.draw.rect(
                overlay,
                (240, 220, 90, 180),
                npc.feet_rect.move(-self.camera.ix, -self.camera.iy),
                width=1,
            )
        pygame.draw.rect(
            overlay,
            (90, 240, 140, 220),
            self.player.feet_rect.move(-self.camera.ix, -self.camera.iy),
            width=2,
        )

        screen.blit(overlay, (0, 0))
        info = (
            f"F3 调试 | FPS {self.fps:4.0f}"
            f" | 玩家格 ({int(self.player.x // TILE)}, {int(self.player.y // TILE)})"
            f" | 可走格 {len(self.town_map.reachable_tiles())}"
        )
        font = load_font(14)
        surface = font.render(info, True, (255, 240, 180))
        bg = pygame.Surface((surface.get_width() + 12, 24), pygame.SRCALPHA)
        bg.fill((10, 14, 20, 200))
        screen.blit(bg, (18, SCREEN_HEIGHT - 78))
        screen.blit(surface, (24, SCREEN_HEIGHT - 74))

    # ------------------------------------------------------------------
    # 截图模式：方便没有显示器/想快速检查画面时使用
    # ------------------------------------------------------------------

    def prepare_screenshot(self, with_dialogue: bool = False) -> None:
        self.update(0.016, pygame.key.get_pressed())
        self.camera.snap_to(self.player.x, self.player.y)
        if with_dialogue and self.npcs:
            npc = self.npcs[0]
            self._open_dialogue(npc)
            if self.dialogue_box.state is not None:
                self.dialogue_box.state.visible_chars = len(self.dialogue_box.state.text)
