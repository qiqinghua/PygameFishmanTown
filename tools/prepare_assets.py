"""把 Copilot 生成的原始美术图预处理成游戏可直接加载的素材。

原始图放在 ``assets/source/``，本脚本只读它们，生成：

- ``assets/map/ground_map.png``：2 倍放大后的地面底图（3072x2048 = 96x64 格 @32px）
- ``assets/buildings/*.png``：按连通域切好的 21 栋建筑（透明底、裁到内容）
- ``assets/props/*.png``：按连通域切好的 38 个道具（透明底、裁到内容）
- ``assets/characters/<id>/<direction>_<frame>.png``：5 个角色 x 4 方向 x 3 帧
- ``assets/manifest.json``：所有切片的文件名、尺寸、来源 bbox 与角色锚点

素材来源与处理约定：
- 带真 alpha 通道的图（buildings_town / buildings_harbor / props_nature /
  props_town / 5 张角色图）只需把 alpha < 8 的噪点清零。
- 品红底的图（buildings_houses / props_harbor）把接近 #FF00FF 的像素抠成透明，
  并对紧贴背景的边缘做去紫边（despill）。
- 角色帧统一缩放到高 64px，底边对齐在 80x80 画布的 y=78，方便接入时按
  脚底中点定位；想改尺寸只改 CHAR_HEIGHT 后重跑本脚本。

用法（在仓库根目录）::

    .\\.venv\\Scripts\\python -X utf8 tools\\prepare_assets.py
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

# 必须在 import pygame 之前设置；本脚本不需要真实窗口或音频。
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "assets" / "source"
ASSETS = ROOT / "assets"

MAP_SCALE = 2
MAP_COLS, MAP_ROWS, TILE = 96, 64, 32

ALPHA_CUTOFF = 8          # alpha 低于它的像素视为噪点，直接清零
CHAR_HEIGHT = 64          # 游戏内角色帧高度（像素）
CHAR_CANVAS = (80, 80)    # 单帧画布大小
CHAR_BASELINE = 78        # 脚底对齐的 y 坐标（留 2px 底边距）

DIRECTIONS = ("down", "up", "left", "right")
FRAME_NAMES = ("stand", "step_a", "step_b")


# ---------------------------------------------------------------------------
# 读图与清理
# ---------------------------------------------------------------------------


def load_source(name: str) -> pygame.Surface:
    path = SRC / name
    if not path.exists():
        raise FileNotFoundError(f"缺少原始素材：{path}")
    return pygame.image.load(str(path))


def clean_rgba(surf: pygame.Surface) -> pygame.Surface:
    """把真透明图里 alpha < ALPHA_CUTOFF 的底噪清零，其余保持原样。"""
    w, h = surf.get_size()
    buf = bytearray(pygame.image.tostring(surf, "RGBA"))
    for alpha_index in range(3, len(buf), 4):
        if buf[alpha_index] < ALPHA_CUTOFF:
            buf[alpha_index - 3 : alpha_index + 1] = b"\x00\x00\x00\x00"
    return pygame.image.fromstring(bytes(buf), (w, h), "RGBA")


def is_magenta_key(r: int, g: int, b: int) -> bool:
    """判断是否属于 #FF00FF 品红底（允许生成图有轻微色偏）。"""
    return r > 170 and b > 170 and g < 115 and (r - g) > 80 and (b - g) > 80


def key_magenta(surf: pygame.Surface) -> pygame.Surface:
    """把品红背景抠成透明，并清掉紧邻背景的紫红色边缘。"""
    w, h = surf.get_size()
    total = w * h
    buf = bytearray(pygame.image.tostring(surf, "RGBA"))
    is_bg = bytearray(total)

    for p in range(total):
        i = p * 4
        if is_magenta_key(buf[i], buf[i + 1], buf[i + 2]):
            is_bg[p] = 1

    # 清理贴着背景的一圈像素：把品红超出的红/蓝压回去，避免缩放后出粉边。
    for p in range(total):
        if is_bg[p]:
            continue
        x = p % w
        y = p // w
        near_bg = (
            (x > 0 and is_bg[p - 1])
            or (x < w - 1 and is_bg[p + 1])
            or (y > 0 and is_bg[p - w])
            or (y < h - 1 and is_bg[p + w])
        )
        if not near_bg:
            continue
        i = p * 4
        r, g, b = buf[i], buf[i + 1], buf[i + 2]
        excess = min(r, b) - g
        if excess > 20:
            cut = excess - 20
            buf[i] = max(0, r - cut)
            buf[i + 2] = max(0, b - cut)

    for p in range(total):
        i = p * 4
        if is_bg[p]:
            buf[i : i + 4] = b"\x00\x00\x00\x00"
        else:
            buf[i + 3] = 255
    return pygame.image.fromstring(bytes(buf), (w, h), "RGBA")


# ---------------------------------------------------------------------------
# 连通域切片
# ---------------------------------------------------------------------------


def detect_components(
    surf: pygame.Surface, min_area: int = 1500
) -> list[tuple[pygame.Rect, pygame.mask.Mask]]:
    """把清理后的素材图按连通域拆开。

    清理后的图已经没有任何低 alpha 噪点，所以这里用阈值 0 取“所有非透明像素”
    的连通域：柔和的 alpha 边缘和物体连在一起，会被一起保留。
    返回 ``(外接框, 该连通域的掩码)``，并过滤掉面积小于 min_area 的碎块。
    """
    mask = pygame.mask.from_surface(surf, 0)
    components: list[tuple[pygame.Rect, pygame.mask.Mask]] = []
    for comp in mask.connected_components(minimum=min_area):
        rects = comp.get_bounding_rects()
        if not rects:
            continue
        rect = rects[0]
        if rect.width * rect.height >= min_area:
            components.append((rect, comp))
    return components


def sort_in_bands(
    components: list[tuple[pygame.Rect, pygame.mask.Mask]], cuts: list[int]
) -> list[tuple[pygame.Rect, pygame.mask.Mask]]:
    """按横向条带分组，每组内从左到右排序。cuts 是条带分界的 y 坐标。"""
    bounds = [0, *cuts, 10**9]
    ordered: list[tuple[pygame.Rect, pygame.mask.Mask]] = []
    for low, high in zip(bounds, bounds[1:]):
        band = [item for item in components if low <= item[0].centery < high]
        ordered.extend(sorted(band, key=lambda item: item[0].x))
    return ordered


def crop_component(
    surf: pygame.Surface,
    rect: pygame.Rect,
    comp: pygame.mask.Mask,
    margin: int = 3,
) -> tuple[pygame.Surface, list[int]]:
    """按外接框加一圈安全边距裁出单个连通域。

    素材图里相邻物件的外接框可能互相重叠（如 props_town 的双头路灯和长椅），
    只按矩形裁会把邻居的像素带进来。这里再用该连通域的掩码做一次
    ``BLEND_RGBA_MULT``：只保留本物件的像素（含柔和 alpha 边缘），
    邻居的像素连同边缘一律清成透明。
    """
    box = rect.inflate(margin * 2, margin * 2).clip(surf.get_rect())
    crop = surf.subsurface(box).copy()
    comp_surface = comp.to_surface(
        setcolor=(255, 255, 255, 255), unsetcolor=(0, 0, 0, 0)
    )
    crop.blit(
        comp_surface.subsurface(box), (0, 0), special_flags=pygame.BLEND_RGBA_MULT
    )
    return crop, [box.x, box.y, box.width, box.height]


def _assert_clean_border(surf: pygame.Surface, name: str, limit: int = 32) -> None:
    """安全检查：切片四条边上的 alpha 都不应超过 limit。

    正常切出的物件四周是透明边距；如果边上出现不透明像素，说明混进了邻居
    物件或切片逻辑出错，宁可让脚本报错也不要悄悄产出脏图。
    """
    w, h = surf.get_size()
    worst = 0
    for x in range(w):
        worst = max(worst, surf.get_at((x, 0))[3], surf.get_at((x, h - 1))[3])
    for y in range(h):
        worst = max(worst, surf.get_at((0, y))[3], surf.get_at((w - 1, y))[3])
    if worst > limit:
        raise RuntimeError(f"{name}: 切片边缘出现不透明像素（max alpha={worst}）")


def save_png(surf: pygame.Surface, relpath: str) -> None:
    out = ASSETS / relpath
    out.parent.mkdir(parents=True, exist_ok=True)
    pygame.image.save(surf, str(out))


def slice_sheet(
    sheet: pygame.Surface,
    source_name: str,
    specs: list[dict],
    rel_dir: str,
    cuts: list[int],
    group: str,
    keyed: bool,
) -> list[dict]:
    """把一张素材图切成若干独立 PNG，并返回 manifest 条目。"""
    components = sort_in_bands(detect_components(sheet), cuts)
    if len(components) != len(specs):
        got = [
            (r.x, r.y, r.width, r.height) for r, _ in components
        ]
        raise RuntimeError(
            f"{source_name}: 期望 {len(specs)} 个物件，实际切出 {len(components)} 个：{got}"
        )

    entries: list[dict] = []
    for (rect, comp), spec in zip(components, specs):
        sprite, bbox = crop_component(sheet, rect, comp)
        _assert_clean_border(sprite, f"{source_name}:{spec['id']}")
        relpath = f"{rel_dir}/{spec['id']}.png"
        save_png(sprite, relpath)
        entry = {
            "id": spec["id"],
            "label": spec.get("label", ""),
            "group": group,
            "source": f"source/{source_name}",
            "file": relpath,
            "size": list(sprite.get_size()),
            "bbox": bbox,
            "magenta_keyed": keyed,
        }
        if spec.get("npc_id"):
            entry["npc_id"] = spec["npc_id"]
        entries.append(entry)
    return entries


# ---------------------------------------------------------------------------
# 各素材组的规格
# ---------------------------------------------------------------------------

BUILDING_SPECS: dict[str, dict] = {
    "buildings_town.png": {
        "cuts": [500],
        "keyed": False,
        "specs": [
            {"id": "sea_temple", "label": "海神庙"},
            {"id": "town_hall", "label": "镇公所"},
            {"id": "grocery_store", "label": "杂货铺"},
            {"id": "bakery", "label": "面包坊"},
            {"id": "inn", "label": "客栈"},
            {"id": "clinic", "label": "诊所"},
        ],
    },
    "buildings_harbor.png": {
        "cuts": [450],
        "keyed": False,
        "specs": [
            {"id": "amu_boatyard", "label": "阿木修船棚", "npc_id": "amu"},
            {
                "id": "chen_haisheng_boathouse",
                "label": "海生船屋",
                "npc_id": "chen_haisheng",
            },
            {"id": "warehouse", "label": "仓库"},
            {"id": "lin_xiaoman_stall", "label": "小满鱼摊", "npc_id": "lin_xiaoman"},
            {"id": "fish_market", "label": "鱼市"},
            {"id": "su_yao_studio", "label": "苏遥画室", "npc_id": "su_yao"},
            {"id": "lighthouse", "label": "灯塔"},
        ],
    },
    "buildings_houses.png": {
        "cuts": [500],
        "keyed": True,
        "specs": [{"id": f"house_{i:02d}", "label": f"住宅 {i}"} for i in range(1, 9)],
    },
}

PROP_SHEETS: dict[str, dict] = {
    "props_nature.png": {
        "group": "nature",
        "cuts": [400, 700],
        "keyed": False,
        "specs": [
            *[{"id": f"tree_{i:02d}", "label": f"树 {i}"} for i in range(1, 9)],
            *[{"id": f"bush_{i:02d}", "label": f"花丛 {i}"} for i in range(1, 4)],
            *[{"id": f"rock_{i:02d}", "label": f"岩石 {i}"} for i in range(1, 4)],
        ],
    },
    "props_harbor.png": {
        "group": "harbor",
        "cuts": [420, 700],
        "keyed": True,
        "specs": [
            {"id": "boat_fishing_01", "label": "渔船 1"},
            {"id": "boat_fishing_02", "label": "渔船 2"},
            {"id": "boat_rowboat", "label": "小划艇"},
            {"id": "barrel", "label": "木桶"},
            {"id": "barrel_open", "label": "开口木桶"},
            {"id": "crate", "label": "木箱"},
            {"id": "crate_open", "label": "开口木箱"},
            {"id": "fish_basket", "label": "鱼篮"},
            {"id": "fish_bucket", "label": "鱼桶"},
            {"id": "fishing_net", "label": "渔网"},
            {"id": "rope_coil", "label": "缆绳"},
            {"id": "dock_post_01", "label": "码头木桩 1"},
            {"id": "dock_post_02", "label": "码头木桩 2"},
        ],
    },
    "props_town.png": {
        "group": "town",
        "cuts": [300, 600],
        "keyed": False,
        "specs": [
            {"id": "street_lamp_01", "label": "单头路灯"},
            {"id": "street_lamp_02", "label": "双头路灯"},
            {"id": "bench_01", "label": "木长椅"},
            {"id": "bench_02", "label": "石墩长椅"},
            {"id": "anchor_planter", "label": "锚形花坛"},
            {"id": "notice_board_roofed", "label": "带顶告示牌"},
            {"id": "sign_board", "label": "木告示牌"},
            {"id": "flower_box", "label": "花箱"},
            {"id": "flower_pot", "label": "花盆"},
            {"id": "flower_planter_stone", "label": "石花槽"},
            {"id": "handcart", "label": "木推车"},
        ],
    },
}

CHARACTER_SPECS = [
    {"id": "player", "name": "玩家", "npc_id": "player", "source": "char_player.png"},
    {
        "id": "chen_haisheng",
        "name": "陈海生",
        "npc_id": "chen_haisheng",
        "source": "char_chen_haisheng.png",
    },
    {
        "id": "lin_xiaoman",
        "name": "林小满",
        "npc_id": "lin_xiaoman",
        "source": "char_lin_xiaoman.png",
    },
    {"id": "amu", "name": "阿木", "npc_id": "amu", "source": "char_amu.png"},
    {"id": "su_yao", "name": "苏遥", "npc_id": "su_yao", "source": "char_su_yao.png"},
]


# ---------------------------------------------------------------------------
# 角色切片与归一化
# ---------------------------------------------------------------------------


def process_character(spec: dict) -> dict:
    source_name = spec["source"]
    sheet = clean_rgba(load_source(source_name))
    w, h = sheet.get_size()
    cell_w = w / 3
    cell_h = h / 4

    # 先测所有 12 帧的原始裁切高度，用同一缩放系数保持帧间身高稳定。
    crops: dict[tuple[str, int], tuple[pygame.Surface, list[int]]] = {}
    heights: list[int] = []
    for row, direction in enumerate(DIRECTIONS):
        for col, frame_name in enumerate(FRAME_NAMES):
            cell_rect = pygame.Rect(
                round(col * cell_w), round(row * cell_h),
                round((col + 1) * cell_w) - round(col * cell_w),
                round((row + 1) * cell_h) - round(row * cell_h),
            )
            cell = sheet.subsurface(cell_rect).copy()
            comps = [
                (r, comp)
                for r, comp in detect_components(cell, min_area=2000)
                if r.width > 100 and r.height > 100
            ]
            if len(comps) != 1:
                raise RuntimeError(
                    f"{source_name}: {direction}/{frame_name} 期望 1 个连通域，"
                    f"实际 {len(comps)} 个"
                )
            local, comp = comps[0]
            crop, local_box = crop_component(cell, local, comp, margin=2)
            _assert_clean_border(crop, f"{source_name}:{direction}/{frame_name}")
            bbox = [
                cell_rect.x + local_box[0],
                cell_rect.y + local_box[1],
                local_box[2],
                local_box[3],
            ]
            crops[(direction, col)] = (crop, bbox)
            heights.append(crop.get_height())

    heights.sort()
    median_h = heights[len(heights) // 2]
    scale = CHAR_HEIGHT / median_h

    frames_manifest: dict[str, list[dict]] = {}
    for row, direction in enumerate(DIRECTIONS):
        frame_entries: list[dict] = []
        for col, frame_name in enumerate(FRAME_NAMES):
            crop, bbox = crops[(direction, col)]
            new_size = (
                max(1, round(crop.get_width() * scale)),
                max(1, round(crop.get_height() * scale)),
            )
            scaled = pygame.transform.smoothscale(crop, new_size)
            canvas = pygame.Surface(CHAR_CANVAS, pygame.SRCALPHA)
            canvas.blit(
                scaled,
                ((CHAR_CANVAS[0] - new_size[0]) // 2, CHAR_BASELINE - new_size[1]),
            )
            relpath = f"characters/{spec['id']}/{direction}_{col}.png"
            save_png(canvas, relpath)
            frame_entries.append(
                {
                    "frame": frame_name,
                    "file": relpath,
                    "native_bbox": bbox,
                    "scaled_size": list(new_size),
                }
            )
        frames_manifest[direction] = frame_entries

    return {
        "id": spec["id"],
        "name": spec["name"],
        "npc_id": spec["npc_id"],
        "source": f"source/{source_name}",
        "source_size": [w, h],
        "scale_to_game": round(scale, 4),
        "frames": frames_manifest,
    }


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------


def main() -> None:
    started = time.time()
    pygame.init()

    manifest: dict = {
        "note": "由 tools/prepare_assets.py 从 assets/source/ 生成；不要手改生成文件。",
        "map": {},
        "buildings": [],
        "props": [],
        "characters": {},
    }

    # 1) 地面底图：2x 放大到 3072x2048（96x64 格 @32px）。
    ground = load_source("ground_map.png")
    src_w, src_h = ground.get_size()
    target_size = (MAP_COLS * TILE, MAP_ROWS * TILE)
    ground_scaled = pygame.transform.smoothscale(ground, target_size)
    save_png(ground_scaled, "map/ground_map.png")
    manifest["map"] = {
        "file": "map/ground_map.png",
        "source": "source/ground_map.png",
        "source_size": [src_w, src_h],
        "scale": MAP_SCALE,
        "cols": MAP_COLS,
        "rows": MAP_ROWS,
        "tile": TILE,
        "width": target_size[0],
        "height": target_size[1],
    }
    print(f"map: {src_w}x{src_h} -> {target_size[0]}x{target_size[1]}")

    # 2) 建筑：town 6 + harbor 7 + houses 8 = 21 栋。
    for sheet_name, cfg in BUILDING_SPECS.items():
        raw = load_source(sheet_name)
        sheet = key_magenta(raw) if cfg["keyed"] else clean_rgba(raw)
        entries = slice_sheet(
            sheet,
            sheet_name,
            cfg["specs"],
            "buildings",
            cfg["cuts"],
            group=sheet_name.replace("buildings_", "").replace(".png", ""),
            keyed=cfg["keyed"],
        )
        manifest["buildings"].extend(entries)
        print(f"buildings {sheet_name}: {len(entries)} 个")

    # 3) 道具：nature 14 + harbor 13 + town 11 = 38 个。
    for sheet_name, cfg in PROP_SHEETS.items():
        raw = load_source(sheet_name)
        sheet = key_magenta(raw) if cfg["keyed"] else clean_rgba(raw)
        entries = slice_sheet(
            sheet,
            sheet_name,
            cfg["specs"],
            "props",
            cfg["cuts"],
            group=cfg["group"],
            keyed=cfg["keyed"],
        )
        manifest["props"].extend(entries)
        print(f"props {sheet_name}: {len(entries)} 个")

    # 4) 角色：5 个 x 12 帧。
    char_entries = [process_character(spec) for spec in CHARACTER_SPECS]
    manifest["characters"] = {
        "settings": {
            "frame_height": CHAR_HEIGHT,
            "canvas": list(CHAR_CANVAS),
            "baseline_y": CHAR_BASELINE,
            "directions": list(DIRECTIONS),
            "frames": list(FRAME_NAMES),
            "foot_anchor": [CHAR_CANVAS[0] // 2, CHAR_BASELINE],
        },
        "characters": char_entries,
    }
    print(f"characters: {len(char_entries)} 个 x 12 帧")

    # 5) 写 manifest。
    manifest_path = ASSETS / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    elapsed = time.time() - started
    print(
        f"完成：{len(manifest['buildings'])} 栋建筑，{len(manifest['props'])} 个道具，"
        f"{len(char_entries) * 12} 张角色帧 -> {manifest_path.relative_to(ROOT)}"
        f"（{elapsed:.1f}s）"
    )


if __name__ == "__main__":
    main()
