# `characters/__init__.py` 与 `game/__init__.py`：两个只有一行的"包路标"

> 文件位置：`characters/__init__.py`、`game/__init__.py` · 各 1 行 · 难度：★☆☆☆☆
>
> 前置阅读：[`01-main.md`](01-main.md) 里"入口点"和"延迟导入"两节。本篇不依赖任何游戏逻辑。
>
> 读完后你应该能回答：
> - 为什么两个目录里都要放一个几乎空的 `__init__.py`？
> - 删掉它，Python 3.12 还能 `import` 吗？哪些工具会坏？
> - 为什么不该在 `game/__init__.py` 里 `import pygame`？
> - 什么时候应该往 `__init__.py` 里写东西？

---

## 0. 一句话定位

**这两个文件不是业务代码，而是"包的路标"：告诉 Python 和打包工具"这个目录是一个包"，并用一行 docstring 说明包的用途。它们故意不执行任何逻辑。**

两个文件的内容分别是：

```python
# characters/__init__.py
"""角色数据模型包。"""
```

```python
# game/__init__.py
"""游戏包：地图、角色、UI、摄像机。"""
```

删掉它们会怎样？在 Python 3.12 里，`import characters.model` 很可能仍然能跑（因为"命名空间包"）；但一些打包工具、旧版 Python、IDE 和测试发现机制会把它们当成"不是包"，或者在多个同名目录之间产生混淆。**它们不是运行必需的，而是工程上必需的。**

---

## 1. 它在整个游戏里的位置

```
import characters.model
  │
  ├─ Python 在 sys.path 里找到 characters/ 目录
  ├─ 先执行 characters/__init__.py     ← 本文件，只绑定 __doc__
  └─ 再执行 characters/model.py        ← 真正定义 Character 等 dataclass

import game.tilemap
  │
  ├─ 先执行 game/__init__.py           ← 本文件，只绑定 __doc__
  └─ 再执行 game/tilemap.py
       ├─ import pygame
       ├─ from game.art import ...
       └─ from settings import ...

打包/扫描工具：
  setuptools.find_packages()
    └─ 只把"含 __init__.py 的目录"识别为包
```

一个容易忽略的事实：**你 import 的是子模块，但父包的 `__init__.py` 一定先执行。** 所以这两个文件虽然只有一行，却处在每一次 `import characters.*` / `import game.*` 的必经之路上。

---

## 2. 读之前必须懂的 5 个概念

### 2.1 模块（module）与包（package）

- **模块**：一个 `.py` 文件，比如 `settings.py`；
- **包**：一个目录，里面可以放多个模块，比如 `game/`。

包让命名空间有层次：`game.tilemap`、`game.art`、`game.ui` 不会和顶层的 `tilemap.py` 撞名。

### 2.2 `__init__.py` 什么时候执行

当你写：

```python
import game.tilemap
```

Python 的顺序是：

1. 找到 `game/` 目录；
2. 执行 `game/__init__.py`，把结果登记到 `sys.modules["game"]`；
3. 再执行 `game/tilemap.py`，登记为 `sys.modules["game.tilemap"]`；
4. 把 `tilemap` 绑定成 `game` 包对象的一个属性。

`__init__.py` **只执行一次**，之后从 `sys.modules` 直接取缓存。所以"在 `__init__.py` 里做初始化"意味着"第一次 import 这个包时做一次"。

### 2.3 常规包与命名空间包

有 `__init__.py` 的目录叫**常规包（regular package）**：

```python
>>> import characters
>>> characters.__file__
'...\\characters\\__init__.py'
```

没有 `__init__.py` 的目录，在 Python 3.3+ 里可以作为**命名空间包（namespace package）**被导入（PEP 420）：

```python
>>> import some_dir_without_init
>>> some_dir_without_init.__file__
None
>>> some_dir_without_init.__path__
_NamespacePath([...])
```

关键区别：

| 项目 | 常规包 | 命名空间包 |
| --- | --- | --- |
| 需要 `__init__.py` | 是 | 否 |
| `__file__` | 指向 `__init__.py` | `None` |
| 能否跨多个目录合并 | 否 | 能（同名目录会合并） |
| `setuptools.find_packages()` | 能发现 | 默认发现不了 |
| Python 3.2 及更早 | 支持 | 不支持 |

本作两个目录都是常规包。**这不是因为 Python 3.12 强制要求，而是为了让工具链和人都能明确识别"这里是一个包"。**

### 2.4 import 副作用

"副作用"是指：你只是想拿一个名字，结果程序却做了别的事——读文件、开窗口、连网络、初始化字体。

`__init__.py` 里的代码会在**任何** `import` 该包的时刻执行。比如：

```python
# 假设 game/__init__.py 里写了：
import pygame
pygame.init()
```

那么任何一句 `import game.tilemap` 都会顺带初始化 pygame，哪怕调用方只想算一个格子坐标。测试、命令行工具、打包脚本都会被拖慢，甚至在没有显示器的环境里直接失败。

**空的 `__init__.py` 是一种承诺：import 这个包，不会有任何意外发生。**

### 2.5 公共 API、`__all__` 与 `__version__`

- **公共 API**：包希望外部使用的名字。可以写 `from .model import Character` 把它提到包级；
- `__all__`：一个字符串列表，控制 `from package import *` 导出什么；
- `__version__`：版本号字符串，打包工具和 `package.__version__` 会读它。

它们都不是必需的。写之前先问：**这个包真的需要一个人人都能用的"门面"吗？** 本作的答案是不需要，调用方直接 `from game.tilemap import TownMap` 更清楚。

---

## 3. 代码地图

| 文件 | 行号 | 内容 | 说明 |
| --- | ---: | --- | --- |
| `characters/__init__.py` | 1 | `"""角色数据模型包。"""` | 唯一的语句是模块 docstring |
| `game/__init__.py` | 1 | `"""游戏包：地图、角色、UI、摄像机。"""` | 同上 |
| 两者都没有 | — | `import`、`__all__`、`__version__`、初始化代码 | 这是刻意留白 |

因为文件只有一行，"代码地图"几乎就是"这一行是什么"。下一节把它拆开讲。

---

## 4. 逐段讲解

### 4.1 第 1 行：docstring 不是注释

```python
"""角色数据模型包。"""
```

这行看起来像注释，其实是**字符串字面量表达式**。Python 在模块加载时会执行它，并把结果绑定到模块的 `__doc__`：

```python
>>> import characters
>>> characters.__doc__
'角色数据模型包。'
```

它和 `# 角色数据模型包。` 的区别：

| 写法 | 绑定 `__doc__` | `help()` 可见 | 编辑器悬停可见 |
| --- | --- | --- | --- |
| `"""..."""` | 是 | 是 | 是 |
| `# ...` | 否 | 否 | 通常否 |

所以这不是"为了不空着随便写一句"，而是**给包本身写了一句可被工具读取的说明**。

### 4.2 为什么不用真正的空文件

真正的空文件也能让目录成为常规包。作者选择写 docstring，有三个好处：

1. `python -c "import characters; print(characters.__doc__)"` 能直接看到用途；
2. IDE 的包列表、自动补全提示里有一句人话；
3. 明确表达"这里是故意留空的"，而不是"忘了写"。

代价几乎为零：一个字符串常量，不 import 任何东西，不产生副作用。

### 4.3 这一行在 import 时到底发生了什么

以 `import game.tilemap` 为例：

```text
1. 找到 game/ 目录
2. 创建模块对象 game，放入 sys.modules
3. 执行 game/__init__.py
     └─ 只有一句 docstring：绑定 game.__doc__，结束
4. 创建模块对象 game.tilemap
5. 执行 game/tilemap.py
     ├─ import pygame
     ├─ from game.art import ...
     └─ from settings import ...
6. 把 game.tilemap 绑定为 game 的属性
```

注意第 3 步：**`__init__.py` 执行完时，`game.tilemap` 还不存在。** 如果 `__init__.py` 里写 `from .tilemap import TownMap`，就会在第 3 步提前加载 `tilemap.py`；而 `tilemap.py` 又可能反过来 import `game` 里的东西，循环就出现了。

### 4.4 为什么本作故意不写内容

三个理由，按重要性排序：

**① 避免 import 副作用。**

`characters` 包被 `data.py`、`dialogue_engine.py`、测试广泛导入。如果 `characters/__init__.py` 里 import 了 pygame 或读了配置文件，那么"只想加载角色数据"的测试也会被拖下水。

**② 避免循环导入。**

包的 `__init__.py` 是最容易制造循环的地方：它先于所有子模块执行，却又想引用子模块里的名字。保持为空，子模块之间可以自由组织依赖。

**③ 保持启动快、边界清楚。**

调用方写 `from game.tilemap import TownMap`，一眼就知道依赖的是哪个模块。包级 `from game import TownMap` 看起来短，但隐藏了"到底加载了哪些东西"。

### 4.5 两个文件的 docstring 分别说了什么

```python
"""角色数据模型包。"""
```

`characters/` 里目前只有 `model.py`，放的是 `Identity`、`SpeechStyle`、`Character` 等 dataclass。它不依赖 pygame，也不依赖 `game/`。

```python
"""游戏包：地图、角色、UI、摄像机。"""
```

`game/` 里放的是运行时/渲染相关模块：`tilemap`、`art`、`camera`、`sprites`、`ui`、`world`、`platform_input`。它们大多依赖 pygame。

docstring 里的"角色"指的是游戏里的 NPC 精灵/世界对象，不是 `characters/` 里的数据模型——这是两套东西：**数据在 `characters/`，可视对象在 `game/sprites.py`。**

### 4.6 什么时候该往 `__init__.py` 里写东西

| 该写 | 例子 | 注意 |
| --- | --- | --- |
| 稳定的公共 API 重导出 | `from .model import Character` | 只导出稳定、常用的名字；别把内部工具都搬上来 |
| `__all__` | `__all__ = ["Character"]` | 只影响 `import *`，不阻止直接访问 |
| `__version__` | `__version__ = "0.1.0"` | 最好只有一个源头，别两个包各写一份 |
| 极轻量的常量 | 包级别的枚举、路径 | 不能读文件、不能连网络 |
| 惰性导出 | PEP 562 的 `__getattr__` | 第一次访问时才 import，适合可选依赖 |

| 不该写 | 后果 |
| --- | --- |
| `pygame.init()` / `set_mode()` | 无显示环境 import 就失败；测试变慢 |
| 读配置/日志/数据库 | import 变成 I/O，失败点提前且隐蔽 |
| `from .world import World` | 任何 `import game` 都加载整个世界和 pygame |
| 可变全局状态 | 测试之间互相污染，reload 行为诡异 |
| 在两个包里各写一份 `__version__` | 迟早不一致 |

一个实用判断：**如果这段代码在"只想 import 一个常量"时也必须执行，那它就不该放在 `__init__.py`。**

### 4.7 五个常见坑

**坑 1：把初始化逻辑放进 `__init__.py`。**

```python
# 反例
import pygame
pygame.init()
pygame.display.set_mode((960, 640))
```

后果：

- `import game.tilemap` 也会开窗口；
- CI/无显示器环境直接失败；
- 测试从"毫秒级"变成"要初始化整个显示子系统"；
- 任何工具（文档生成、静态分析、打包）都被迫执行游戏初始化。

**坑 2：在 `__init__.py` 里 import 子模块，子模块又 import 包级名字。**

```python
# game/__init__.py
from .world import World

# game/world.py
from game import SCREEN_WIDTH   # 此时 game 还没执行完，SCREEN_WIDTH 不存在
```

结果就是经典的 `ImportError: cannot import name 'SCREEN_WIDTH' from partially initialized module 'game'`。**包级导入和子模块导入混用，是循环导入的高发区。**

**坑 3：误删 `__init__.py`，以为"Python 3 不需要了"。**

现代 Python 确实能用命名空间包导入，但：

- `setuptools.find_packages()` 默认找不到没有 `__init__.py` 的目录，打包后模块可能丢失；
- Python 3.2 及更早、一些旧工具、部分 IDE/测试发现机制仍按"有 `__init__.py` 才是包"处理；
- 命名空间包会**合并** `sys.path` 上所有同名目录。如果环境里恰好有另一个 `game/`，两个目录的内容会混在一起，import 到哪个模块变得难以预测。

**坑 4：在 `__init__.py` 里 `import pygame`，导致无显示环境测试失败。**

严格说，单独 `import pygame` 通常不会失败；真正致命的是把它和 `pygame.init()`、`set_mode()`、字体加载绑在一起。但即使不失败，任何 `import game` 都会加载整个 pygame 栈，测试和工具变慢。**能放到具体子模块里的依赖，不要提到包级。**

**坑 5：用 `from package import *` 当公共 API。**

没有 `__all__` 时，`import *` 会导出所有不以下划线开头的名字，包括你 import 进来的模块。今天多导出一个 `os`，明天就可能覆盖调用方的名字。要么写 `__all__`，要么干脆别用 `import *`。

---

## 5. 两个文件逐个拆

### 5.1 `characters/__init__.py`

| 项目 | 内容 |
| --- | --- |
| 唯一语句 | `"""角色数据模型包。"""` |
| 运行时作用 | 把目录标记为常规包；绑定 `__doc__` |
| 导出 | 无（没有 `__all__`，没有重导出） |
| 依赖 | 无 |
| 被谁触发 | 任何 `import characters...`，包括 `data.py` 的 `from characters.model import Character` |
| 如果删掉 | Python 3.12 仍可能作为命名空间包导入；打包/旧工具可能不识别 |

### 5.2 `game/__init__.py`

| 项目 | 内容 |
| --- | --- |
| 唯一语句 | `"""游戏包：地图、角色、UI、摄像机。"""` |
| 运行时作用 | 标记常规包；绑定 `__doc__` |
| 导出 | 无 |
| 依赖 | 无（这是关键：它不 import pygame） |
| 被谁触发 | 任何 `import game...`，包括 `main.py` 的 `from game.world import World` |
| 如果删掉 | 同上；且 `game` 这个常见名字更容易和环境里的同名目录合并 |

### 5.3 两个文件都"没有"的东西

| 没有 | 意味着 |
| --- | --- |
| `import pygame` | `import game` 不会加载渲染栈 |
| `__all__` | 没有包级"公共 API"承诺，调用方必须明确到子模块 |
| `__version__` | 版本号不在这里；本项目也没有在包级维护版本 |
| 初始化函数 | import 包不会读文件、开窗口、连网络 |
| 子模块重导出 | 不会因为 `import game` 而提前加载 `world` / `tilemap` |

这些"没有"和那一行 docstring 一样，都是设计。

---

## 6. 和其他文件的配合

| 方向 | 文件 | 关系 |
| --- | --- | --- |
| 触发 `characters/__init__` | `data.py` | `from characters.model import Character`，先执行包初始化 |
| 触发 `characters/__init__` | `dialogue_engine.py` | 同样导入 `Character` |
| 触发 `characters/__init__` | `tests/test_dialogue.py` | 通过 `data.load_characters()` 间接导入 |
| 触发 `game/__init__` | `main.py` | `from game.world import World` |
| 触发 `game/__init__` | `tests/test_map.py` | `from game.tilemap import TownMap` |
| 触发 `game/__init__` | `tests/test_input.py` | `from game import platform_input` |
| 我依赖谁 | 无 | 两个文件都不 import 任何东西 |

一个具体的加载链：

```text
tests/test_dialogue.py
  └─ from data import load_characters
       └─ data.py: from characters.model import Character
            ├─ 执行 characters/__init__.py   （本文件之一）
            └─ 执行 characters/model.py

main.py
  └─ from game.world import World
       ├─ 执行 game/__init__.py             （本文件之一）
       └─ 执行 game/world.py
            ├─ import pygame
            ├─ from game.tilemap import TownMap
            └─ ...
```

注意：`characters/__init__.py` 不导入 `data.py`，所以 `data.py` 可以安全地依赖 `characters.model`；`game/__init__.py` 不导入 `world.py`，所以 `world.py` 可以安全地依赖 `game.tilemap`。**空初始化文件让依赖方向保持单向。**

---

## 7. 怎么调试 / 怎么验证

### 7.1 看包到底加载了哪个文件

```powershell
cd C:\Users\qqh\PygameFishmanTown
.\.venv\Scripts\python -c "import characters; print(characters.__file__); print(characters.__doc__)"
.\.venv\Scripts\python -c "import game; print(game.__file__); print(game.__doc__)"
```

常规包会打印出 `...\characters\__init__.py` 和 `...\game\__init__.py`。

### 7.2 看 `__path__`

```powershell
.\.venv\Scripts\python -c "import game; print(game.__path__)"
```

常规包的 `__path__` 是一个普通列表，通常只有本仓库的 `game/` 目录。命名空间包则可能是 `_NamespacePath`，能包含多个目录。

### 7.3 看 import 花了多久

```powershell
.\.venv\Scripts\python -X importtime -c "import game.tilemap" 2>&1 | Select-String "game|pygame"
```

如果 `game/__init__.py` 里塞了重活，你会看到 `game` 这一行的累计时间明显变大。空文件应该几乎不花时间。

### 7.4 安全地观察命名空间包

不要直接删仓库里的文件。可以在临时目录做一个实验：

```powershell
$tmp = Join-Path $env:TEMP "ns_demo"
New-Item -ItemType Directory -Force "$tmp\pkg" | Out-Null
Set-Content "$tmp\pkg\mod.py" "VALUE = 1"
.\.venv\Scripts\python -c "import sys; sys.path.insert(0, r'$tmp'); import pkg; print(pkg.__file__); print(pkg.__path__)"
```

你会看到 `__file__` 是 `None`，`__path__` 是 `_NamespacePath`。这就是"没有 `__init__.py` 的包"。

### 7.5 跑测试确认没破坏导入

```powershell
.\.venv\Scripts\python -m unittest discover -s tests -v
```

如果误删了 `game/__init__.py`，测试可能仍然全绿（因为 Python 3.12 的命名空间包），但这不代表打包工具也能接受。**测试通过不等于工程上没问题**，这是本篇最想让你记住的一句话。

---

## 8. 动手改一改

### 练习 1（简单）：加版本号

在两个文件里各加一行：

```python
__version__ = "0.1.0"
```

然后：

```powershell
.\.venv\Scripts\python -c "import characters, game; print(characters.__version__, game.__version__)"
```

思考：如果以后发布 0.2.0，你要改几个地方？两份版本号迟早会不一致。更稳的做法是只在一个地方维护（比如 `settings.py` 或单独的 `_version.py`），另一个包从那里导入——但那又会引入依赖，需要权衡。

### 练习 2（中等）：导出 `Character` 并加 `__all__`

把 `characters/__init__.py` 改成：

```python
"""角色数据模型包。"""

from .model import Character

__all__ = ["Character"]
```

验证：

```powershell
.\.venv\Scripts\python -c "from characters import Character; print(Character)"
.\.venv\Scripts\python -c "from characters import *; print(Character)"
```

代价：

- `import characters` 现在会执行 `model.py`，加载 dataclass 定义。它很轻，但不再是"零成本"；
- 包级 API 多了一个承诺：以后重构 `model.py` 时，不能随便改 `Character` 的名字或位置；
- `__all__` 只影响 `import *`，不影响 `characters.Character` 的直接访问。

这个练习适合"包很小、公共 API 很稳定"的场景。本作选择不做，是因为调用方直接写 `from characters.model import Character` 更明确。

### 练习 3（进阶）：把 `load_characters` 暴露到 `characters` 包级

最直接的写法：

```python
# characters/__init__.py
"""角色数据模型包。"""

from data import load_characters

__all__ = ["load_characters"]
```

然后：

```powershell
.\.venv\Scripts\python -c "from characters import load_characters; print(len(load_characters()))"
```

它今天大概率能跑，但代价很实在：

1. **依赖方向反了。** `characters` 是一个底层数据包，`data.py` 是上层内容模块。现在底层包反过来依赖上层模块。
2. **`import characters` 变重。** 任何只想用 `Character` 的代码，都会顺带加载 `data.py` 的 426 行（虽然只是定义函数，但仍然是不必要的依赖）。
3. **循环导入的风险。** 当前 `data.py` 写的是 `from characters.model import Character`，导入的是子模块，所以还能绕开；如果哪天 `data.py` 改成 `from characters import Character`，而 `characters/__init__.py` 又在导入 `data`，就会形成环：
   ```text
   import characters
     → from data import load_characters
       → from characters import Character   ← characters 还没执行完
         → ImportError: partially initialized module
   ```
4. **分层被破坏。** 以后想把 `characters/` 单独抽成一个库，会发现它依赖 `data.py`，抽不出去。

更稳的写法是惰性导出（PEP 562）：

```python
def __getattr__(name):
    if name == "load_characters":
        from data import load_characters
        return load_characters
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
```

这样 `import characters` 仍然很轻，只有第一次访问 `characters.load_characters` 时才加载 `data`。但它仍然没有解决"底层依赖上层"的问题。

**真正干净的做法**是把四位居民的数据搬进 `characters/catalog.py`，让 `characters` 包自己拥有"模型 + 预设数据"，`data.py` 只做兼容性转发。那是一次真正的重构，不只是加一行 import。

### 改完之后：一个重构方向

如果这个项目以后要打包发布，可以引入一个单一的版本源：

```python
# characters/_version.py
__version__ = "0.1.0"

# characters/__init__.py
from ._version import __version__
```

但要注意：`game` 和 `characters` 是两个独立包，版本号应该属于"整个项目"而不是某个包。更常见的是在项目根放 `__about__.py` 或 `pyproject.toml`，两个包都从那里读。**版本号的关键不是写在哪，而是只有一个源头。**

---

## 9. 自测题

**Q1.** `__init__.py` 里的代码什么时候执行？执行几次？

<details>
<summary>答案</summary>

第一次 `import` 这个包（或它的任何子模块）时执行一次；结果登记在 `sys.modules`，之后直接复用缓存，不会重复执行。所以"在 `__init__.py` 里初始化"等于"进程内只初始化一次"，但也意味着任何 import 都会触发它。

</details>

**Q2.** 删掉 `game/__init__.py`，Python 3.12 还能 `import game.tilemap` 吗？

<details>
<summary>答案</summary>

通常可以，因为 Python 3.3+ 支持命名空间包。但 `setuptools.find_packages()` 默认找不到它，打包后可能丢模块；旧 Python/旧工具不识别；同名目录还可能跨 `sys.path` 合并。所以"能 import"不等于"工程上没问题"。

</details>

**Q3.** 为什么 `game/__init__.py` 不应该 `import pygame`？

<details>
<summary>答案</summary>

因为任何 `import game.*` 都会先执行它。引入 pygame 会让只想用地图像素坐标的工具也被迫加载渲染栈，变慢；如果还调用 `pygame.init()` / `set_mode()`，在没有显示器的 CI 上会直接失败。依赖应该放在真正需要它的子模块里。

</details>

**Q4.** `__all__` 到底控制什么？它能阻止 `characters.Character` 被访问吗？

<details>
<summary>答案</summary>

`__all__` 只控制 `from characters import *` 导出哪些名字，不影响 `characters.Character` 这种直接属性访问，也不影响 `from characters import Character`。它是"星号导入的清单"，不是访问控制。

</details>

**Q5.** 为什么本作不把 `load_characters` 放进 `characters/__init__.py`？

<details>
<summary>答案</summary>

因为 `load_characters` 在顶层 `data.py` 里，而 `data.py` 又依赖 `characters.model`。把 `data` 导入 `characters/__init__` 会让底层包依赖上层模块，增加 import 成本、破坏分层，并埋下循环导入的隐患。调用方显式 `from data import load_characters` 更清楚。

</details>

---

## 10. 一页速查

```text
两个文件：
  characters/__init__.py   """角色数据模型包。"""
  game/__init__.py         """游戏包：地图、角色、UI、摄像机。"""

作用：
  标记目录为常规包（regular package）
  import 包时先执行，绑定 __doc__
  故意不 import 任何东西 → 无副作用

常规包 vs 命名空间包：
  常规包     有 __init__.py，__file__ 指向它
  命名空间包 无 __init__.py，__file__ 为 None，可跨目录合并（PEP 420）

什么时候往里写：
  稳定的公共 API 重导出、__all__、__version__
  绝不写：pygame.init()、读文件、连网络、重初始化

为什么本作留空：
  避免 import 副作用、循环导入、启动变慢
  调用方明确写 from game.tilemap import TownMap

坑：
  - __init__ 里初始化显示 → 无头测试失败
  - __init__ 导入子模块，子模块反向导入包级名字 → 循环
  - 误删 __init__ → 打包工具/旧 Python 不识别
  - 两个包各写一份 __version__ → 迟早不一致

验证：
  python -c "import game; print(game.__file__, game.__doc__)"
  python -X importtime -c "import game.tilemap"
```

---

上一篇：[`16-tests-test_input.md`](16-tests-test_input.md) · 回到目录：[`README.md`](README.md)
