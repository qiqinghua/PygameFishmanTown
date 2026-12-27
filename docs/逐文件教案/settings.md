# settings.py：配置、单位与字体

**建议课时**：30 分钟。**前置**：常量、元组、字典和路径。**目标**：区分格子、像素、秒，并理解字体缓存。

## 结构与数据流

其他模块从这里导入窗口尺寸、地图格数、颜色、速度、日志路径及字体函数。`TILE=32` 是每格像素数；44 列、38 行表示世界为 1408×1216 像素，窗口为 960×640。`PLAYER_SPEED=165.0` 是像素/秒，和每帧秒数相乘才得到位移。`INTERACT_DISTANCE` 是脚底位置之间的像素距离。

颜色元组通常是 `(R,G,B)`，每个通道为 0～255；`COLOR_SHADOW` 包含第四个 alpha 通道。`ROOT_DIR = Path(__file__).resolve().parent` 从配置文件自身定位根目录，`/` 运算符拼接路径。`LOG_DIR` 和 `CACHE_DIR` 是运行数据位置，不是代码素材；`PORTRAIT_DIR = ROOT_DIR / "assets" / "portraits"` 指向四位居民的大立绘 PNG（`game/ui.py` 按角色 id 加载）。注意 `MIN_API_INTERVAL_SECONDS = 0` 目前没有被其他模块 import，真正生效的是 `llm.DEFAULT_MIN_INTERVAL_SECONDS` / `DeepSeekConfig`，修改冷却时两处要一起改。

## 字体函数逐步分析

`load_font(size, bold=False)` 的 `size` 是字号像素值，`bold` 控制加粗，返回 `pygame.font.Font`。以 `(size, bold)` 查 `_FONT_CACHE`；未命中则依次检查候选字体路径，用 `pygame.font.Font(path, size)` 加载，并调用 `set_bold(bold)`；都不存在时使用 `SysFont(候选名, size, bold=bold)`。字体模块必须已经初始化。回退字体不保证包含中文字形，方块字仍需安装中文字体。

缓存降低重复构造开销，但返回的是同一可变字体对象；调用者不应随意修改其粗体等状态。注释中的“优先找专门粗体”与实现有差异：当前按路径顺序取第一个存在的文件，再设置粗体。

## 实验与检查

临时将速度改为 82.5，离线运行比较行走速度；恢复后用 F3 查看脚底碰撞盒。修改 `TILE` 不只是改视觉尺寸，还影响手工地图和碰撞，要检查其他文件。

1. 玩家移动 0.2 秒、速度 165 时理想位移是多少？**答**：33 像素（未考虑碰撞）。
2. `(18, 24, 38, 90)` 中 90 是什么？**答**：alpha 透明度，并非第四种颜色；实际混合还取决于 Surface。
