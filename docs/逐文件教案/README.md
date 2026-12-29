# 逐文件教案：从运行游戏到自主教学

这些教案对应仓库内的每个 `.py` 文件，包括包入口和测试。代码仍是事实来源；教案讲解职责、执行过程、关键参数、实验与参考答案，不是逐行翻译。建议先在项目根目录按主 README 配置 Python 3.10+ 和 pygame，运行 `python main.py --offline`；无需 API Key。

## 建议课程序列

1. 游戏骨架：[main.py](main.md)、[settings.py](settings.md)、[game 包](game/__init__.md)、[world.py](game/world.md)。
2. 画面与运动：[camera.py](game/camera.md)、[sprites.py](game/sprites.md)、[tilemap.py](game/tilemap.md)、[art.py](game/art.md)、[ui.py](game/ui.md)。
3. 角色和对话：[characters 包](characters/__init__.md)、[model.py](characters/model.md)、[data.py](data.md)、[llm.py](llm.md)、[dialogue_engine.py](dialogue_engine.md)。
4. 平台与质量：[platform_input.py](game/platform_input.md)、[test_dialogue.py](tests/test_dialogue.md)、[test_input.py](tests/test_input.md)、[test_map.py](tests/test_map.md)。
5. 视觉原型与回归：[sprite_stack.py](game/sprite_stack.md)、[test_sprite_stack.py](tests/test_sprite_stack.md)。

每篇可作为一节课：先说明目标和前置知识，再带着学生跟踪数据流，动手实验，最后用练习检查理解。课时只是建议，可按基础调整；先完成基础题再做拓展。实验请在自己的分支上进行，改动后恢复原值。

## 共同术语和运行约定

世界坐标是地图上的像素位置；屏幕坐标是窗口内的位置；格子坐标是 `(列, 行)`。Pygame 左上角为原点，向右、向下为正。`Surface` 是画布，`Rect` 是整数矩形，`blit` 是将一张画布贴到另一张上。`dt` 通常以秒为单位，坐标和宽高以像素为单位。

测试在项目根目录运行：`python -m unittest discover -s tests -v`。无图形桌面的 Linux 可在命令前加 `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy`。不提供 Key 或使用 `--offline` 可避免真实 API 请求；不要把密钥、私人对话记录或缓存提交到仓库。
