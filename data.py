"""渔夫小镇的四位居民。

这里是"内容层"：只负责把人物设定写出来，不关心怎么画、怎么走、怎么说话。
所有字段都用 `characters.model` 里的 dataclass 构造。字段类型是标注，
不会自动验证传入值；应结合静态类型检查或显式校验检查数据。

想加第五位居民？
1. 仿照下面的函数写一个 `_你的角色()`；
2. 在 `load_characters()` 的列表里加进去；
3. 到 `game/tilemap.py` 给他安排一个住处和出生点。
"""

from __future__ import annotations

from characters.model import (
    Character,
    CharacterState,
    Education,
    Identity,
    LifeEvent,
    Personality,
    Relationship,
    SpeechStyle,
)


def _chen_haisheng() -> Character:
    """陈海生：老渔夫。话少、直，习惯用潮汐判断事情。"""
    # 这里组装嵌套对象：id 用于跨文件关联，identity 是显示信息，
    # personality/state 还会影响本地回复及发送给模型的上下文。
    return Character(
        id="chen_haisheng",
        identity=Identity(
            name="陈海生",
            age=58,
            gender="男",
            occupation="老渔夫",
            hometown="渔夫镇",
        ),
        personality=Personality(
            extraversion=0.32,
            agreeableness=0.56,
            conscientiousness=0.82,
            openness=0.38,
            stability=0.74,
            values=["survival", "craft", "family"],
            speech_style=SpeechStyle(
                length="terse",
                tone="blunt",
                quirks=["爱用潮汐和鱼汛打比方", "开口前习惯先哼一声"],
            ),
        ),
        education=Education(
            level="小学",
            institutions=[],
            fields=["近海捕捞", "看天识潮"],
        ),
        relationships=[
            Relationship(
                target_id="lin_xiaoman",
                type="friend",
                affinity=0.62,
                trust=0.74,
                history=[
                    LifeEvent(
                        time="Y6-M1",
                        type="reconciled",
                        description="雨天赊给林小满一筐鲱鱼，两人从此熟络。",
                        participants=["chen_haisheng", "lin_xiaoman"],
                    )
                ],
            ),
            Relationship(
                target_id="amu",
                type="neighbor",
                affinity=0.38,
                trust=0.62,
                history=[
                    LifeEvent(
                        time="Y6-M3",
                        type="job_change",
                        description="请阿木给‘归潮’号补过一块船板。",
                        participants=["chen_haisheng", "amu"],
                    )
                ],
            ),
            Relationship(
                target_id="su_yao",
                type="acquaintance",
                affinity=0.08,
                trust=0.35,
            ),
        ],
        life_events=[
            LifeEvent(
                time="Y0-M1",
                type="born",
                description="出生在渔夫镇的老船屋。",
            ),
            LifeEvent(
                time="Y2-M7",
                type="job_change",
                description="第一次独自驾船出海，在大雾里摸回港口。",
            ),
            LifeEvent(
                time="Y3-M5",
                type="death",
                description="父亲在风暴里失踪，只找回一只旧船桨。",
                participants=["chen_haisheng"],
            ),
            LifeEvent(
                time="Y3-M9",
                type="married",
                description="和林秀兰成家。",
                participants=["chen_haisheng"],
            ),
            LifeEvent(
                time="Y4-M2",
                type="child_born",
                description="女儿陈汐出生。",
                participants=["chen_haisheng"],
            ),
            LifeEvent(
                time="Y6-M4",
                type="job_change",
                description="把父亲留下的旧船修好，取名‘归潮’，准备再出一次海。",
                participants=["chen_haisheng", "amu"],
            ),
        ],
        state=CharacterState(
            location="旧码头",
            mood="沉静里带一点紧绷",
            current_goal="赶在涨潮前检查‘归潮’号的缆绳",
        ),
    )


def _lin_xiaoman() -> Character:
    """林小满：码头鱼贩。热络、算得清，也愿意照应人。"""
    return Character(
        id="lin_xiaoman",
        identity=Identity(
            name="林小满",
            age=29,
            gender="女",
            occupation="鱼贩",
            hometown="邻镇青沙湾",
        ),
        personality=Personality(
            extraversion=0.86,
            agreeableness=0.64,
            conscientiousness=0.7,
            openness=0.46,
            stability=0.58,
            values=["wealth", "community", "family"],
            speech_style=SpeechStyle(
                length="normal",
                tone="warm",
                quirks=["说话像吆喝，句尾常带‘哎——’", "算账时喜欢掰手指"],
            ),
        ),
        education=Education(
            level="高中",
            institutions=["青沙湾中学"],
            fields=["集市买卖", "记账"],
        ),
        relationships=[
            Relationship(
                target_id="chen_haisheng",
                type="friend",
                affinity=0.34,
                trust=0.58,
                history=[
                    LifeEvent(
                        time="Y6-M1",
                        type="reconciled",
                        description="雨天收下陈海生赊的一筐鲱鱼，撑过了最冷清的一周。",
                        participants=["lin_xiaoman", "chen_haisheng"],
                    )
                ],
            ),
            Relationship(
                target_id="amu",
                type="colleague",
                affinity=0.52,
                trust=0.66,
                history=[
                    LifeEvent(
                        time="Y6-M2",
                        type="job_change",
                        description="请阿木给鱼摊钉了一块新招牌。",
                        participants=["lin_xiaoman", "amu"],
                    )
                ],
            ),
            Relationship(
                target_id="su_yao",
                type="neighbor",
                affinity=0.24,
                trust=0.42,
            ),
        ],
        life_events=[
            LifeEvent(
                time="Y0-M3",
                type="born",
                description="出生在青沙湾的一个鱼贩家庭。",
            ),
            LifeEvent(
                time="Y5-M2",
                type="moved",
                description="从邻镇搬到渔夫镇，在码头支起第一个鱼摊。",
            ),
            LifeEvent(
                time="Y6-M2",
                type="job_change",
                description="盘下码头边的旧鱼摊，挂上自己的木牌。",
                participants=["lin_xiaoman", "amu"],
            ),
            LifeEvent(
                time="Y6-M5",
                type="fought",
                description="和压价的鱼贩吵了一架，最后把鲱鱼按公道价卖给了阿婆们。",
                participants=["lin_xiaoman"],
            ),
        ],
        state=CharacterState(
            location="码头鱼市",
            mood="忙碌又兴奋",
            current_goal="把今天最后一筐鲱鱼卖完，再给自己留一条",
        ),
    )


def _amu() -> Character:
    """阿木：修船匠。手上活细，嘴上只谈木头。"""
    return Character(
        id="amu",
        identity=Identity(
            name="阿木",
            age=34,
            gender="男",
            occupation="修船匠",
            hometown="渔夫镇",
        ),
        personality=Personality(
            extraversion=0.4,
            agreeableness=0.6,
            conscientiousness=0.88,
            openness=0.44,
            stability=0.78,
            values=["craft", "honor", "community"],
            speech_style=SpeechStyle(
                length="normal",
                tone="neutral",
                quirks=["三句话不离榫卯和木料"],
            ),
        ),
        education=Education(
            level="自学",
            institutions=[],
            fields=["木工", "船体修补"],
        ),
        relationships=[
            Relationship(
                target_id="chen_haisheng",
                type="neighbor",
                affinity=0.56,
                trust=0.7,
                history=[
                    LifeEvent(
                        time="Y6-M3",
                        type="job_change",
                        description="替陈海生检查‘归潮’号的龙骨，没收工钱。",
                        participants=["amu", "chen_haisheng"],
                    )
                ],
            ),
            Relationship(
                target_id="lin_xiaoman",
                type="colleague",
                affinity=0.48,
                trust=0.6,
                history=[
                    LifeEvent(
                        time="Y6-M2",
                        type="job_change",
                        description="用一块旧杉木给林小满钉了新招牌。",
                        participants=["amu", "lin_xiaoman"],
                    )
                ],
            ),
            Relationship(
                target_id="su_yao",
                type="friend",
                affinity=0.3,
                trust=0.48,
            ),
        ],
        life_events=[
            LifeEvent(
                time="Y0-M8",
                type="born",
                description="出生在修船棚后面的小屋。",
            ),
            LifeEvent(
                time="Y3-M2",
                type="job_change",
                description="跟老木匠学修船，第一次独立补好一条漏水的小舢板。",
                participants=["amu"],
            ),
            LifeEvent(
                time="Y6-M3",
                type="job_change",
                description="师父病重，把修船棚的钥匙交到他手里。",
                participants=["amu"],
            ),
        ],
        state=CharacterState(
            location="修船棚",
            mood="专注",
            current_goal="给‘归潮’号换一块被蛀空的船板",
        ),
    )


def _su_yao() -> Character:
    """苏遥：外来写生客。看得多、说得多，偶尔有点扎人。"""
    return Character(
        id="su_yao",
        identity=Identity(
            name="苏遥",
            age=26,
            gender="女",
            occupation="画家",
            hometown="省城",
        ),
        personality=Personality(
            extraversion=0.58,
            agreeableness=0.42,
            conscientiousness=0.52,
            openness=0.92,
            stability=0.4,
            values=["freedom", "curiosity", "love"],
            speech_style=SpeechStyle(
                length="verbose",
                tone="sarcastic",
                quirks=[
                    "喜欢把人和光影、颜色作比较",
                    "说完正事会突然走神看海",
                ],
            ),
        ),
        education=Education(
            level="大学",
            institutions=["省城美术学院"],
            fields=["油画", "风景写生"],
        ),
        relationships=[
            Relationship(
                target_id="chen_haisheng",
                type="acquaintance",
                affinity=0.18,
                trust=0.38,
                history=[
                    LifeEvent(
                        time="Y6-M1",
                        type="moved",
                        description="想画‘归潮’号，被陈海生一句‘船还没下水’挡了回来。",
                        participants=["su_yao", "chen_haisheng"],
                    )
                ],
            ),
            Relationship(
                target_id="lin_xiaoman",
                type="friend",
                affinity=0.5,
                trust=0.58,
                history=[
                    LifeEvent(
                        time="Y6-M2",
                        type="reconciled",
                        description="用一幅鱼摊速写换到林小满留的一条鲱鱼。",
                        participants=["su_yao", "lin_xiaoman"],
                    )
                ],
            ),
            Relationship(
                target_id="amu",
                type="friend",
                affinity=0.36,
                trust=0.5,
            ),
        ],
        life_events=[
            LifeEvent(
                time="Y0-M11",
                type="born",
                description="出生在省城一个临街的旧公寓。",
            ),
            LifeEvent(
                time="Y6-M1",
                type="moved",
                description="和画廊解约后，带着画箱从省城搬到渔夫镇写生。",
            ),
            LifeEvent(
                time="Y6-M2",
                type="separated",
                description="把画室钥匙寄回城里，决定在海边住满一个冬天。",
                participants=["su_yao"],
            ),
        ],
        state=CharacterState(
            location="防波堤",
            mood="好奇，也有点没着落",
            current_goal="画下退潮后码头真正的颜色",
        ),
    )


def load_characters() -> list[Character]:
    """返回一组全新的预设角色，避免调用方之间共享可变状态。"""
    # 每次调用工厂重新构造嵌套对象；修改返回值不会修改另一次调用的结果。
    return [
        _chen_haisheng(),
        _lin_xiaoman(),
        _amu(),
        _su_yao(),
    ]
