"""全局配置：窗口、地图、速度、颜色、字体。

学习提示
--------
这个文件只放"常量"和"加载字体"这类不依赖游戏状态的东西。
把它单独拆出来，是为了让你改数值时不用翻主循环：

- 想跑 1280x720？改 SCREEN_WIDTH / SCREEN_HEIGHT。
- 想让角色走快一点？改 PLAYER_SPEED。
- 想让地图更大？改 MAP_COLS / MAP_ROWS，然后去 game/tilemap.py 调整地形。
- 想换 UI 配色？改下面的颜色常量即可。

注意：地图尺寸（MAP_COLS * TILE）通常应大于窗口尺寸，
这样摄像机才有东西可以滚动；如果地图比窗口小，摄像机会自动居中。
"""

from __future__ import annotations

from pathlib import Path

import pygame

# ---------------------------------------------------------------------------
# 基础尺寸
# ---------------------------------------------------------------------------

# 一个"格子"的边长（像素）。地图、碰撞、建筑尺寸都以格子为单位计算。
TILE = 32

# 窗口大小。960x640 在 1080p 屏幕上不用缩放就能看全。
SCREEN_WIDTH = 960
SCREEN_HEIGHT = 640

# 地图有多少格。44 * 32 = 1408 像素宽，38 * 32 = 1216 像素高。
# 比窗口大，所以玩家走动时镜头会跟着平移。
# 底部多留了几行海：玩家站在最南边的沙滩时，镜头仍能往上让一点，
# 不会被对话框完全挡住。
MAP_COLS = 44
MAP_ROWS = 38

# 每秒刷新多少次。60 是常见值；像素游戏 30 也能接受。
FPS = 60

# 玩家每秒移动多少像素。注意这是"按时间"计算的，
# 所以换一台刷新率不同的电脑，移动速度也不会变快或变慢。
PLAYER_SPEED = 165.0

# 玩家脚底碰撞盒的大小。只让"脚"参与碰撞，
# 这样角色上半身可以自然地叠在建筑/树木前后。
PLAYER_FEET_WIDTH = 20
PLAYER_FEET_HEIGHT = 12

# 玩家中心点与 NPC 中心点距离小于这个值，就可以按 E 交谈。
INTERACT_DISTANCE = 54.0

# ---------------------------------------------------------------------------
# 颜色
# ---------------------------------------------------------------------------

# 颜色统一用 (R, G, B)。画像素图时尽量少用半透明，边缘会更"硬"、更像像素。
COLOR_BG = (18, 24, 38)
COLOR_GRASS = (86, 140, 74)
COLOR_GRASS_DARK = (68, 118, 60)
COLOR_GRASS_LIGHT = (108, 160, 86)
COLOR_SAND = (214, 190, 132)
COLOR_SAND_DARK = (190, 164, 110)
COLOR_WATER = (54, 112, 150)
COLOR_WATER_DARK = (40, 90, 126)
COLOR_WATER_LIGHT = (88, 150, 184)
COLOR_ROAD = (156, 132, 96)
COLOR_ROAD_DARK = (132, 108, 78)
COLOR_BRIDGE = (150, 104, 64)
COLOR_BRIDGE_DARK = (110, 72, 44)
COLOR_TRUNK = (104, 72, 48)
COLOR_LEAF = (54, 112, 62)
COLOR_LEAF_LIGHT = (82, 146, 78)
COLOR_LEAF_DARK = (38, 84, 48)
COLOR_FENCE = (188, 152, 104)
COLOR_FENCE_DARK = (132, 98, 62)
COLOR_ROCK = (126, 130, 138)
COLOR_ROCK_LIGHT = (166, 170, 176)

COLOR_UI_PANEL = (24, 30, 44)
COLOR_UI_PANEL_LIGHT = (36, 46, 64)
COLOR_UI_BORDER = (226, 190, 120)
COLOR_UI_TEXT = (244, 238, 222)
COLOR_UI_MUTED = (176, 188, 204)
COLOR_UI_ACCENT = (246, 196, 96)
COLOR_UI_GOOD = (122, 214, 140)
COLOR_UI_BAD = (232, 126, 126)
COLOR_SHADOW = (26, 34, 30, 90)

# ---------------------------------------------------------------------------
# 字体
# ---------------------------------------------------------------------------

# pygame 默认字体不包含中文。这里按"Windows -> macOS -> Linux"的顺序找字体，
# 找到第一个存在的就用它；都找不到时退回 SysFont，至少不会崩。
_FONT_CANDIDATES = (
    "C:/Windows/Fonts/msyh.ttc",       # 微软雅黑
    "C:/Windows/Fonts/msyhbd.ttc",     # 微软雅黑粗体
    "C:/Windows/Fonts/simhei.ttf",     # 黑体
    "C:/Windows/Fonts/simsun.ttc",     # 宋体
    "C:/Windows/Fonts/Deng.ttf",       # 等线
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/STHeiti Light.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
)

# 字体对象创建一次就很贵，缓存起来重复用。
_FONT_CACHE: dict[tuple[int, bool], pygame.font.Font] = {}


def load_font(size: int, bold: bool = False) -> pygame.font.Font:
    """按字号加载中文字体，并缓存。

    为什么不用 `pygame.font.Font(None, size)`？
    因为默认字体只有拉丁字母，中文会显示成方块。
    """
    # 字号和粗体共同决定缓存键：同字号的普通字与粗体是两个字体对象。
    # 创建 Font 前须初始化 pygame.font；调用方通常通过 pygame.init 完成。
    key = (size, bold)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]

    for path in _FONT_CANDIDATES:
        if not Path(path).exists():
            continue
        # 粗体优先找专门的粗体文件，找不到就让 pygame 模拟加粗。
        # Font(字体文件路径, 像素字号) 从指定文件加载；set_bold 可模拟粗体。
        font = pygame.font.Font(path, size)
        font.set_bold(bold)
        _FONT_CACHE[key] = font
        return font

    # 最后的兜底：让 pygame 自己在系统字体里找。
    font = pygame.font.SysFont(
        "microsoftyahei,simhei,notosanscjk,arial", size, bold=bold
    )
    _FONT_CACHE[key] = font
    return font


# ---------------------------------------------------------------------------
# 存档 / 日志
# ---------------------------------------------------------------------------

# __file__ 是本文件路径；resolve().parent 找到项目根目录，不依赖启动时的工作目录。
# 教学注解：如果写成相对路径 "logs"，从别的目录启动（比如双击快捷方式、
# 或在 tests 目录运行）就会把日志写到别处。基于 __file__ 的绝对路径不会漂。
ROOT_DIR = Path(__file__).resolve().parent
LOG_DIR = ROOT_DIR / "logs"
DIALOGUE_LOG = LOG_DIR / "dialogue.jsonl"
CACHE_DIR = ROOT_DIR / ".cache"
API_STATE_FILE = CACHE_DIR / "api_state.json"
# 四位居民的大立绘：按角色 id 命名，透明 PNG，由 game/ui.py 懒加载。
# 教学注解：素材路径也放在 settings，而不是写死在 ui.py 里。
# 这样所有"东西放在哪"的路径集中在本文件；以后要打包成 exe 或换素材目录，
# 只需要改这里。注意它指向源码目录下的 assets/，不是 logs/ 那种运行数据。
# 目录里缺图不会让启动失败：load_portrait() 返回 None，UI 自动回退像素头像。
PORTRAIT_DIR = ROOT_DIR / "assets" / "portraits"

# 对话记录在 prompt 里最多带多少条。太多会浪费 token。
HISTORY_LIMIT = 20

# 同一个 NPC 两次真实调用 DeepSeek 之间至少隔多少秒。
# 0 表示不限制：有 key 时每句话都能真实调用。想控制成本可以设成 600。
# 教学注解（重要坑）：真正生效的是 llm.DEFAULT_MIN_INTERVAL_SECONDS 和
# DeepSeekConfig.min_interval_seconds，不是这个常量！目前没有其他模块
# import 它，它只是"文档式常量"。改默认冷却时要同步改：
#   settings.MIN_API_INTERVAL_SECONDS
#   llm.DEFAULT_MIN_INTERVAL_SECONDS
# 否则会出现"这里写 600、实际程序仍按 0 运行"的假象。
# 对玩家来说，最简单的覆盖方式仍是环境变量 DEEPSEEK_MIN_INTERVAL_SECONDS。
MIN_API_INTERVAL_SECONDS = 0
