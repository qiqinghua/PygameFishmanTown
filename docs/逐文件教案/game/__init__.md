# game/__init__.py：游戏包入口

**建议课时**：15 分钟。**前置**：模块与包。**目标**：理解游戏子模块的组织方式。

此文件只有包说明字符串，没有初始化 pygame 或创建窗口。`game` 目录里的 `world`、`sprites`、`tilemap`、`art`、`ui`、`camera` 和 `platform_input` 可分别导入；实际运行由 `main.py` 完成。导入 `game.world` 会先执行包入口，再执行子模块的顶层代码；不应把有副作用的游戏循环放进包入口。

## 实验与检查

在项目根目录执行 `python -c "import game; print(game.__doc__)"`。问题：为什么 `import game` 不等于运行游戏？**答**：入口只有文档字符串，既没有调用 `main()`，也没有创建 `World`。
