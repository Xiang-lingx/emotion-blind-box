# -*- coding: utf-8 -*-
"""
情绪盲盒 · 卡牌知识库
=====================

六种基础情绪 + 一张"隐藏款"。

设计原则（写进设计说明书时要对应得上）：
1. 不评判：卡牌只描述「此刻的状态」，不下定义、不贴标签。
2. 可执行：每张卡给一个 30 秒内能完成的微行动（micro-action），
   降低「知道但做不到」的落差。
3. 实体可承接：每张卡对应一件实体安抚物，线上抽卡 → 线下取物 → 扫码回流，
   形成「实体 + 数字」的闭环。
4. 有出口：每张卡都提供「呼吸引导 / 继续聊 / 寻求支持」三条路径。

卡牌编号与实体盲盒格子一一对应（A-F），实体卡片背面印对应二维码。
"""

from __future__ import annotations

import random
from dataclasses import dataclass, asdict
from typing import Dict, List, Optional


@dataclass(frozen=True)
class EmotionCard:
    code: str                  # 卡牌编号 A-F / X
    emotion: str               # 情绪名称（对外展示）
    label: str                 # 类别 key（用于统计）
    color: str                 # 主色
    color_soft: str            # 浅色
    emoji: str                 # 视觉符号
    tagline: str               # 一句话描述这种状态
    keywords: List[str]        # 规则引擎关键词
    body_cue: str              # 身体信号提示
    validation: str            # 被看见（共情句）
    reframe: str               # 换个角度
    micro_action: str          # 30 秒微行动
    breath: Dict[str, object]  # 呼吸引导参数
    physical_item: str         # 实体安抚物
    item_note: str             # 实体物使用说明
    starter: str               # 与 AI 继续聊的开场引导
    rarity: str = "normal"     # normal / hidden


CARDS: List[EmotionCard] = [
    EmotionCard(
        code="A",
        emotion="焦虑",
        label="anxious",
        color="#7C6CF0",
        color_soft="#EDEAFE",
        emoji="🫧",
        tagline="脑子停不下来，像有好多只小鼓在敲",
        keywords=["焦虑", "紧张", "慌", "担心", "睡不着", "失眠", "心跳", "发抖",
                  "考试", "绩点", "考研", "面试", "来不及", "赶不上", "怕", "不安",
                  "压力", "内耗", "想太多", "万一"],
        body_cue="注意一下：肩膀是不是已经耸起来了？呼吸是不是停在胸口？",
        validation="你不是想太多，你是在乎得太多。在乎本身没有错，只是它现在有点超载。",
        reframe="焦虑常常出现在「你还没开始」和「你已经开始」之间。先把「全部」拆成「下一小步」。",
        micro_action="4-7-8 呼吸：吸气 4 秒，屏住 7 秒，呼气 8 秒，做 3 轮。",
        breath={"inhale": 4, "hold": 7, "exhale": 8, "rounds": 3,
                "guide": "把注意力放在呼气上，呼气比吸气长，身体会收到「可以放松」的信号。"},
        physical_item="一颗海盐太妃糖",
        item_note="含在嘴里，慢慢化开。用味觉把注意力从「未来」拉回「现在」。",
        starter="想说说是什么事让你悬着心吗？说清楚一点，我们一起把它拆小。",
    ),
    EmotionCard(
        code="B",
        emotion="低落",
        label="low",
        color="#5B8DEF",
        color_soft="#E8F0FE",
        emoji="🌧️",
        tagline="像被一层雾罩住，做什么都提不起劲",
        keywords=["难过", "低落", "沮丧", "想哭", "哭", "没意思", "没劲", "空虚",
                  "失败", "孤独", "一个人", "失望", "委屈", "失恋", "挂科", "不想动",
                  "抑郁", "emo", "麻木", "没希望"],
        body_cue="留意一下：你的呼吸是不是变浅了？身体是不是想缩起来？",
        validation="难过不需要被立刻修好。允许自己今天只是「低电量运行」，这也是一种照顾。",
        reframe="情绪不是天气预报里的「阴天」，它是身体在提醒你：最近消耗得有点多。",
        micro_action="把窗帘拉开一点，让光进来；然后喝一口温水，慢慢咽下去。",
        breath={"inhale": 4, "hold": 2, "exhale": 6, "rounds": 4,
                "guide": "不用努力开心。只把呼气放长一点，让身体先松下来。"},
        physical_item="一片暖宝宝 / 一条小毯子",
        item_note="给身体一点温度。温度是最原始的安抚信号，比讲道理管用。",
        starter="如果今天的心情有颜色，它是什么颜色？想从哪里说起都可以。",
    ),
    EmotionCard(
        code="C",
        emotion="疲惫",
        label="tired",
        color="#3FB6A8",
        color_soft="#E3F6F3",
        emoji="🪫",
        tagline="电量见底，连「回复消息」都要攒力气",
        keywords=["累", "疲惫", "困", "熬夜", "撑不住", "没力气", "好累", "心累",
                  "忙", "ddl", "作业", "卷", "不想说话", "摆烂", "躺平", "透支"],
        body_cue="感受一下：眼睛是不是发涩？后颈是不是发紧？",
        validation="你不是懒，你是真的累了。累到不想说话，是身体在替你踩刹车。",
        reframe="休息不是「完成任务后的奖励」，它是「继续生活」的必要成本。",
        micro_action="闭眼 60 秒，把手机屏幕朝下。只做这一件事。",
        breath={"inhale": 4, "hold": 4, "exhale": 6, "rounds": 3,
                "guide": "呼气时想像肩膀往下沉两厘米。不需要睡着，只需要停一下。"},
        physical_item="一包蒸汽眼罩",
        item_note="戴上，什么也不想。20 分钟不是浪费，是充电。",
        starter="最近是哪一件事最耗你？我们可以先不解决，只把它说出来。",
    ),
    EmotionCard(
        code="D",
        emotion="愤怒",
        label="angry",
        color="#F0736A",
        color_soft="#FDEAE8",
        emoji="🔥",
        tagline="心里有火，想摔东西，又觉得不该发火",
        keywords=["生气", "愤怒", "火大", "烦", "气死", "不公平", "凭什么",
                  "讨厌", "吵", "冲突", "室友", "被误解", "憋屈", "想骂", "忍不了"],
        body_cue="感受一下：下颌是不是咬紧了？拳头是不是握起来了？",
        validation="愤怒常常是「边界被踩到」的信号。它不丢人，它在替你说话。",
        reframe="先让身体降温，再决定要不要开口。情绪上头时说的话，往往不是你真的想说的。",
        micro_action="握紧拳头 5 秒，再完全松开，重复 3 次。把力气用在「松」上。",
        breath={"inhale": 4, "hold": 2, "exhale": 6, "rounds": 4,
                "guide": "吸气时握拳，呼气时松开。让身体先完成「用力—放下」的循环。"},
        physical_item="一个解压捏捏乐",
        item_note="捏到它变形为止。力气有地方去，话才能好好说。",
        starter="发生了什么？在这里你可以不用体面，先把想说的都说出来。",
    ),
    EmotionCard(
        code="E",
        emotion="迷茫",
        label="lost",
        color="#E0A33E",
        color_soft="#FDF3E2",
        emoji="🧭",
        tagline="站在路口，每条路都看不清，也不知道该问谁",
        keywords=["迷茫", "不知道", "方向", "意义", "未来", "选择", "纠结", "犹豫",
                  "怎么办", "适合", "专业", "转专业", "毕业", "工作", "考研", "考公",
                  "没目标", "空"],
        body_cue="留意一下：你是不是一直在刷手机找答案，却越刷越空？",
        validation="迷茫不是能力问题，是「选项太多 + 信息太少」时的正常反应。",
        reframe="你不需要一次想清楚四年。先找到「下一步不后悔」的那一小步就够了。",
        micro_action="写下三个问题：我在意什么？我擅长什么？我现在能试什么？每个写一个词。",
        breath={"inhale": 4, "hold": 4, "exhale": 6, "rounds": 3,
                "guide": "呼气时把「必须想清楚」这个念头吐出去一点。"},
        physical_item="一张空白卡片 + 一支笔",
        item_note="把脑子里打转的东西写下来。写出来，才有地方放。",
        starter="如果不用考虑「应该」，你此刻最想搞清楚的是什么？",
    ),
    EmotionCard(
        code="F",
        emotion="平静",
        label="calm",
        color="#6FA86F",
        color_soft="#EAF4E8",
        emoji="🌿",
        tagline="今天还不错，心里是稳的，想把这感觉留住",
        keywords=["平静", "开心", "还好", "不错", "放松", "舒服", "满足", "稳",
                  "有动力", "顺利", "感恩", "幸福", "充实"],
        body_cue="记住此刻：呼吸是顺的，肩膀是松的。身体会记住这种感觉。",
        validation="平静也值得被记录。我们常常只记得难过的日子，忘了自己也有过好状态。",
        reframe="把今天让你稳下来的那件小事写下来，下次低电量时，它就是你的「备用电源」。",
        micro_action="拍一张此刻的照片，或者写一句「今天让我舒服的一件事」。",
        breath={"inhale": 4, "hold": 4, "exhale": 4, "rounds": 3,
                "guide": "不用改变什么，只是陪自己待一会儿，把这份稳存下来。"},
        physical_item="一张种子纸",
        item_note="写下今天的一件好事，把它种下去。好情绪也可以被「养大」。",
        starter="今天是什么让你觉得「还可以」？多说一点，让这份感觉停久一点。",
    ),
]

# 隐藏款：抽中概率低，制造「被幸运看见」的惊喜感
HIDDEN_CARD = EmotionCard(
    code="X",
    emotion="说不清",
    label="blur",
    color="#B07CC6",
    color_soft="#F5EAF9",
    emoji="🎁",
    tagline="情绪像一团毛线，理不出头，但你知道它在那儿",
    keywords=["不知道", "说不上来", "复杂", "乱", "mixed", "说不清", "奇怪"],
    body_cue="不用急着给它命名。说不清，也是一种真实的状态。",
    validation="不是每种情绪都需要一个准确的名字。你可以只是「感觉不太对」。",
    reframe="当情绪说不清时，先描述身体：哪里紧、哪里沉、哪里空。身体比语言诚实。",
    micro_action="从「紧、沉、空、热、麻」里选一个词，形容你现在的身体。",
    breath={"inhale": 4, "hold": 4, "exhale": 6, "rounds": 3,
            "guide": "不用想明白。跟着呼吸，让那团毛线松一点点就好。"},
    physical_item="一小瓶柑橘精油（或一颗橘子）",
    item_note="闻一闻。气味会绕过语言，直接到达情绪。",
    starter="不用组织语言。想到什么说什么，哪怕只是「今天很怪」。",
    rarity="hidden",
)

CARD_MAP: Dict[str, EmotionCard] = {c.code: c for c in CARDS}
CARD_MAP[HIDDEN_CARD.code] = HIDDEN_CARD
LABEL_MAP: Dict[str, EmotionCard] = {c.label: c for c in CARDS}
LABEL_MAP[HIDDEN_CARD.label] = HIDDEN_CARD

# 抽卡权重：六种基础情绪等概率，隐藏款 4%
DRAW_WEIGHTS = [0.16, 0.16, 0.16, 0.16, 0.16, 0.16, 0.04]


def draw_card(rng: Optional[random.Random] = None) -> EmotionCard:
    """按权重抽取一张卡。隐藏款概率 4%。"""
    rng = rng or random
    return rng.choices(CARDS + [HIDDEN_CARD], weights=DRAW_WEIGHTS, k=1)[0]


def card_public(card: EmotionCard) -> dict:
    """输出给前端的卡牌数据（不含内部提示词字段）。"""
    data = asdict(card)
    data.pop("keywords", None)
    return data


def all_cards_public() -> List[dict]:
    return [card_public(c) for c in CARDS + [HIDDEN_CARD]]
