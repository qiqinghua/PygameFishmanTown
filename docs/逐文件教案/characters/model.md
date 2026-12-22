# characters/model.py：用数据类描述人物

**建议课时**：45 分钟。**前置**：类、列表、类型标注。**目标**：能读懂嵌套 dataclass、可变默认值和人物关系查询。

## 结构

`Identity` 存姓名、年龄、性别、职业、家乡；`SpeechStyle` 描述长短、语气和习惯；`Personality` 包含五维性格、价值观和说话风格；`Education`、`LifeEvent`、`Relationship`、`CharacterState` 分别描述教育、事件、单向关系和动态状态；`Character` 聚合这些字段并用 `id` 标识人物。

`@dataclass` 自动生成初始化等方法；`Literal[...]` 给静态检查器说明允许的字符串，但不会自动验证。字段旁的范围如好感 -1～1 是约定，不是自动限制。`field(default_factory=list)` 每次创建独立列表；`default_factory=SpeechStyle` 同理创建独立风格对象，避免角色间共享可变状态。

## 函数

`find_relationship(character, target_id)` 用生成器筛选并用 `next(..., None)` 返回第一个匹配或 `None`。`mutual_affinity(a,b)` 查两条有向关系，对存在的好感取平均；只存在一条时就是那条，均不存在时为 0。`to_dict` 使用 `dataclasses.asdict` 递归转换嵌套数据。

`render_stable_card(c)` 把身份、性格、教育和最近五条人生事件拼为提示词前缀；`render_dynamic_state(c)` 单独输出地点、心情、目标。前者包含人生事件，所以事件变化时并非永久不变。

## 实验与检查

在 Python 交互环境中执行 `from data import load_characters; a, b = load_characters()[:2]`，查看 `a.identity.name` 和 `mutual_affinity(a,b)`（先导入函数）。分别修改不同对象的 `quirks`，观察列表互不影响。

1. 双向好感分别为 0.6、0.2 时平均值？**答**：0.4。
2. `Relationship` 是不是自动双向？**答**：不是；反向记录要单独提供。
