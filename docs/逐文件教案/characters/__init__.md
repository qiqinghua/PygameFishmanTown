# characters/__init__.py：认识 Python 包

**建议课时**：15 分钟。**前置**：模块与 import。**目标**：解释包入口和角色模型之间的区别。

此文件只有模块文档字符串，用来说明 `characters` 包的用途；它不定义角色、不创建对象，也不启动游戏。Python 导入 `characters.model` 时先初始化 `characters` 包，再加载 `model` 子模块。入口文件中的代码通常只在包首次加载时执行；本项目没有从这里重新导出 `Character`，所以使用 `from characters.model import Character`。

## 实验与检查

在项目根目录运行 `python -c "import characters; import characters.model; print(characters.model.Character)"`，观察输出。不要把实验代码直接加到包入口，否则其他导入方也会触发它。

问题：为什么仅导入 `characters` 不会加载四名居民？**答**：包入口只含说明文字；实际数据由 `data.load_characters()` 构造。
