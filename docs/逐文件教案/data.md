# data.py：把角色设定组织成数据

**建议课时**：35 分钟。**前置**：列表、关键字参数、类实例。**目标**：能追踪一个 NPC 的 id、设定和对话内容。

## 角色构造

四个私有工厂 `_chen_haisheng`、`_lin_xiaoman`、`_amu`、`_su_yao` 分别构造角色；`load_characters()` 返回角色列表。以陈海生为例，`Character(id=..., identity=Identity(...), personality=Personality(...), ...)` 嵌套多个数据类：身份是姓名和职业；性格包含五维数值、价值观与说话风格；教育、人物关系、人生事件、当前状态分别放在对应字段。

`Relationship(target_id, type, affinity, trust, history)` 通过 id 指向另一个角色，`history` 是两人关系相关事件；`life_events` 是人物自身经历。`LifeEvent(time, type, description, participants)` 中 `time` 是世界内字符串，不是系统时间。`state` 的地点、心情、目标被问候和本地回复使用。

这些类型标注不会自动校验 `affinity` 的范围或 id 是否存在。`values` 等预设是约定，并非运行时约束。`load_characters` 每次构造新对象，所以修改一次返回结果不会自动更新其他调用获得的对象。

## 跨文件追踪

`World` 把角色列表按 id 建字典；`TownMap.npc_tiles` 使用相同 id 安排站位；`art.NPC_LOOKS` 使用相同 id 选择外观；`llm` 读取设定生成 prompt 或本地模板。增加第五人时还要考虑住处、站位、可达性和外观；只有新增数据而没有地图条目不会自动在画面生成角色。

## 实验与检查

离线修改一名角色的 `state.current_goal`，重新启动并查看其问候；恢复原值。再在纸上画出 `Character → Personality → SpeechStyle → quirks` 的嵌套关系。

1. 为什么不要把角色名称当作唯一关联键？**答**：名称可能改变或重复；项目用稳定 id 关联地图、人物及外观。
2. 写错一个字段的类型一定会立刻报错吗？**答**：不一定，dataclass 的标注不是运行时类型验证。
