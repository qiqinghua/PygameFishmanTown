"""角色数据模型：组合式、可序列化、为未来人生模拟预留扩展点。"""
from __future__ import annotations
from dataclasses import dataclass, field, asdict
from typing import Literal

# ---------- 预设词表（固定 + other 兜底） ----------
VALUE_TAGS = (
    "family", "faith", "survival", "freedom", "wealth",
    "honor", "curiosity", "community", "craft", "love", "other",
)

RELATION_TYPES = (
    # 家庭
    "spouse", "parent", "child", "sibling",
    # 社交
    "friend", "neighbor", "colleague", "acquaintance",
    # 浪漫
    "partner", "crush", "ex",
    # 冲突
    "rival", "enemy",
    # 权威
    "employer", "employee", "teacher", "student",
)

LIFE_EVENT_TYPES = (
    "born", "moved", "married", "divorced", "child_born",
    "job_change", "fought", "reconciled", "betrayed", "separated", "death",
)

# ---------- 模块 ----------
# dataclass 根据字段生成 __init__ 等方法；类型标注供阅读和静态检查，
# 本身不会在运行时验证类型或数值范围。
@dataclass
class Identity:
    name: str
    age: int
    gender: str
    occupation: str
    hometown: str

@dataclass
class SpeechStyle:
    length: Literal["terse", "normal", "verbose"] = "normal"
    tone: Literal["warm", "neutral", "blunt", "sarcastic"] = "neutral"
    # default_factory 为每个实例创建独立列表，避免多个角色共享同一个可变默认值。
    quirks: list[str] = field(default_factory=list)   # 如 ["爱用渔业比喻"]

@dataclass
class Personality:
    # Big Five，0~1
    extraversion: float = 0.5
    agreeableness: float = 0.5
    conscientiousness: float = 0.5
    openness: float = 0.5
    stability: float = 0.5
    values: list[str] = field(default_factory=list)   # 取自 VALUE_TAGS
    speech_style: SpeechStyle = field(default_factory=SpeechStyle)

@dataclass
class Education:
    level: str = ""                    # 如 "高中/大学/自学"
    institutions: list[str] = field(default_factory=list)
    fields: list[str] = field(default_factory=list)

@dataclass
class LifeEvent:
    time: str                          # 世界内时间，如 "Y3-M5"
    type: str                          # 取自 LIFE_EVENT_TYPES
    description: str
    participants: list[str] = field(default_factory=list)  # 角色 id

@dataclass
class Relationship:
    target_id: str
    type: str                          # 取自 RELATION_TYPES
    affinity: float = 0.0              # -1.0 ~ 1.0
    trust: float = 0.5                 # 0.0 ~ 1.0
    history: list[LifeEvent] = field(default_factory=list)  # 只追加

@dataclass
class CharacterState:
    location: str = ""
    mood: str = "neutral"
    current_goal: str = ""

@dataclass
class Character:
    id: str
    identity: Identity
    personality: Personality
    education: Education
    relationships: list[Relationship] = field(default_factory=list)
    life_events: list[LifeEvent] = field(default_factory=list)  # 只追加
    state: CharacterState = field(default_factory=CharacterState)

# ---------- 辅助函数 ----------
def find_relationship(character: Character, target_id: str) -> Relationship | None:
    # 生成器按顺序查找；next 的第二个参数 None 是找不到时的默认值。
    return next((r for r in character.relationships if r.target_id == target_id), None)

def mutual_affinity(a: Character, b: Character) -> float:
    """双向平均好感，用于判断两人整体关系温度。"""
    # 关系是有向的：a 对 b 的记录不自动等于 b 对 a 的记录。
    ab = find_relationship(a, b.id)
    ba = find_relationship(b, a.id)
    vals = [r.affinity for r in (ab, ba) if r is not None]
    # 只平均存在的记录；两边都没有时避免除以零，按中立 0.0 处理。
    return sum(vals) / len(vals) if vals else 0.0

def to_dict(character: Character) -> dict:
    # asdict 递归转换嵌套 dataclass，而不只是复制最外层字段。
    return asdict(character)

def render_stable_card(c: Character) -> str:
    """稳定前缀：用于 prompt 最前面，命中缓存。不含随时间变化的 state。"""
    p = c.personality
    traits = (
        f"外向{p.extraversion:.1f} 宜人{p.agreeableness:.1f} "
        f"尽责{p.conscientiousness:.1f} 开放{p.openness:.1f} 稳定{p.stability:.1f}"
    )
    return (
        f"[角色卡] {c.identity.name}，{c.identity.age}岁，{c.identity.gender}，"
        f"{c.identity.occupation}，来自{c.identity.hometown}。\n"
        f"性格：{traits}；价值观：{', '.join(p.values) or '无'}。\n"
        f"说话风格：{p.speech_style.length}/{p.speech_style.tone}，"
        f"{'；'.join(p.speech_style.quirks) or '无特殊习惯'}。\n"
        f"学历：{c.education.level}，领域：{', '.join(c.education.fields) or '无'}。\n"
        # [-5:] 取末尾最多五条；join 把多段描述连接为一段。
        f"重要经历：" + ("；".join(e.description for e in c.life_events[-5:]) or "无")
    )

def render_dynamic_state(c: Character) -> str:
    """变化部分：放在稳定前缀之后，不破坏缓存。"""
    return (
        f"[当前状态] 位置：{c.state.location}；心情：{c.state.mood}；"
        f"当前目标：{c.state.current_goal or '无'}。"
    )
