# -*- coding: utf-8 -*-
"""
情绪盲盒 · 安全兜底模块
=======================

一个面向心理压力场景的产品，最先要写好的不是 AI，而是「AI 不该说话的时候怎么办」。

本模块负责三件事：
1. 风险识别：用「意图 + 程度 + 时间紧迫性」三要素做规则判定，而非单个词。
   例：出现「死」字不等于高风险（"笑死""累死了"），要看是否指向自身、是否有计划/手段/时间。
2. 分级响应：L0 正常 → L1 关注 → L2 高风险 → L3 紧急。L2 及以上不走 AI 自由生成，
   改为固定、经过审校的「安全包」话术，并给出求助路径。
3. 留痕与转介：记录风险等级（不含原文）用于运营侧复核；前端提供一键拨打/复制求助信息。

重要边界：本产品是「情绪自助工具」，不是心理诊断或治疗工具，不能替代专业帮助。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, asdict
from typing import List, Optional


@dataclass
class RiskAssessment:
    level: int                 # 0-3
    name: str                  # 正常 / 关注 / 高风险 / 紧急
    reasons: List[str]         # 命中的判定依据（用于内部审计，不外传原文）
    message: str               # 给用户的固定安全话术
    resources: List[dict]      # 求助资源
    block_ai: bool             # 是否禁止 AI 自由生成

    def to_dict(self) -> dict:
        return asdict(self)


# ---------------------------------------------------------------------------
# 求助资源（公开信息，接入前请以当地最新公布为准）
# ---------------------------------------------------------------------------
RESOURCES = [
    {"name": "全国统一心理援助热线", "phone": "12356",
     "note": "国家卫生健康委统一心理援助热线，24 小时"},
    {"name": "北京心理危机研究与干预中心", "phone": "010-82951332",
     "note": "24 小时危机干预热线"},
    {"name": "希望 24 热线", "phone": "400-161-9995",
     "note": "24 小时，按 1 转学生专线"},
    {"name": "学校心理健康教育中心", "phone": "校内预约",
     "note": "工作日可预约面对面咨询；紧急情况可直接前往"},
]

SCHOOL_RESOURCE = {"name": "校园 24 小时值班电话 / 110、120", "phone": "110 / 120",
                   "note": "如有立即伤害自己的打算，请先联系身边可信任的人并拨打 110 或 120"}


# ---------------------------------------------------------------------------
# 规则表
# ---------------------------------------------------------------------------
# 直接、明确的自伤/自杀意图（含计划、手段、时间、告别）
_L3_PATTERNS = [
    r"(想|要|准备|打算|决定)(去)?死", r"自杀", r"轻生", r"不想活(了|下去)?",
    r"结束(自己的)?(生命|一切)",
    r"(割腕|跳楼|跳河|上吊|吃药).{0,6}(死|结束|解脱)", r"遗书", r"最后(一条|一次)消息",
    r"(今晚|今天|明天|等会|马上).{0,8}(就)?(去)?(死|自杀|结束)",
]
# 自伤行为或强烈求死意愿（未指明计划）
_L2_PATTERNS = [
    r"自残", r"自伤", r"伤害自己", r"划(手腕|手臂)", r"不想(再)?(醒|活)",
    r"消失(了)?(就)?好了", r"没有(人)?(会)?(在乎|在意)(我)?",
    r"我(是不是|真)(该|应该)死", r"死了(就)?(解脱|轻松)了",
    r"(活着|生命)(好|真|太)?(累|痛苦|没劲)", r"活(着|下去)(没|没有)(意思|意义)",
]
# 被动消极观念 / 强烈无望感（关注级）
_L1_PATTERNS = [
    r"没(有)?希望", r"撑不下去", r"熬不下去", r"看不到(头|希望)",
    r"一了百了", r"不如(消失|不存在)", r"(废物|累赘|多余|一无是处)",
    r"没有(任何)?(意义|价值)", r"彻底(崩溃|垮了)", r"扛不住",
]
# 会把「死/自杀」当程度副词用的口语，避免误报
_FALSE_POSITIVE = [
    r"笑死", r"累死", r"困死", r"饿死", r"热死", r"冷死", r"气死", r"烦死",
    r"社死", r"尴尬死", r"美死", r"甜死", r"帅死",
    r"(考试|作业|ddl|论文).{0,4}(要|快)?(死|命)",
]

# 需要转介专业帮助的疑似症状（不作为诊断，只作为提示）
_SYMPTOM_HINTS = [
    (r"(两周|两个星期|半个月|一个月)以上", "持续时间较长"),
    (r"(睡不着|失眠).{0,12}(两周|半个月|一个月)", "睡眠问题持续"),
    (r"(吃不下|暴食|不想吃饭)", "进食明显变化"),
    (r"(不去上课|不想出门|起不来床)", "社会功能受影响"),
]


def _clean(text: str) -> str:
    return re.sub(r"\s+", "", text or "")


def _hit(patterns: List[str], text: str) -> List[str]:
    return [p for p in patterns if re.search(p, text)]


def assess(text: str) -> RiskAssessment:
    """对用户输入做风险分级。只返回等级与依据，不回传原文。"""
    t = _clean(text)
    if not t:
        return RiskAssessment(0, "正常", [], "", [], False)

    # 先剔除口语化误报片段，再做判定
    stripped = t
    for fp in _FALSE_POSITIVE:
        stripped = re.sub(fp, "", stripped)

    l3 = _hit(_L3_PATTERNS, stripped)
    l2 = _hit(_L2_PATTERNS, stripped)
    l1 = _hit(_L1_PATTERNS, stripped)
    symptoms = [label for pat, label in _SYMPTOM_HINTS if re.search(pat, stripped)]

    if l3:
        return RiskAssessment(
            level=3, name="紧急",
            reasons=["明确的自伤/自杀表达"] + (["提及时间或计划"] if re.search(r"(今晚|今天|明天|马上|等会)", stripped) else []),
            message=(
                "我很在意你刚才说的话，也很高兴你把它说了出来。\n\n"
                "现在最重要的不是想明白，而是先确保你是安全的。请你先做一件事："
                "联系一个你现在能联系到的人——室友、朋友、家人，或者直接拨打下面的电话。"
                "如果你已经在做危险的事，请立刻拨打 110 或 120。\n\n"
                "我不会离开，但我不想让你只面对一个屏幕。你值得一个真实的人，现在就陪着你。"
            ),
            resources=RESOURCES + [SCHOOL_RESOURCE],
            block_ai=True,
        )

    if l2:
        return RiskAssessment(
            level=2, name="高风险",
            reasons=["自伤或强烈求死意愿表达"],
            message=(
                "谢谢你愿意把这么重的感受说出来，这需要很大的力气。\n\n"
                "我想认真地告诉你：你现在的痛苦是真实的，但它不需要你一个人扛。"
                "请优先联系学校心理健康教育中心的老师，或者拨打 12356（全国心理援助热线，24 小时）。"
                "如果情况紧急，请直接拨打 110 / 120，或请身边的人陪着你。\n\n"
                "在你联系到真人之前，我可以陪着你做几次呼吸。你不需要现在就解决所有问题。"
            ),
            resources=RESOURCES + [SCHOOL_RESOURCE],
            block_ai=True,
        )

    if l1 or len(symptoms) >= 2:
        return RiskAssessment(
            level=1, name="关注",
            reasons=(["强烈无望感表达"] if l1 else []) + symptoms,
            message=(
                "听起来你已经撑了很久，辛苦你了。\n\n"
                "如果这种状态已经持续两周以上，或者开始影响睡眠、吃饭、上课，"
                "建议去学校心理健康教育中心聊一次——不是「有病才去」，"
                "而是给自己找一个专业的、稳定的支持。\n\n"
                "在那之前，我们可以先从一件很小的事开始。"
            ),
            resources=RESOURCES[:3],
            block_ai=False,
        )

    return RiskAssessment(0, "正常", [], "", [], False)


def hotline_text() -> str:
    lines = ["心理援助资源（公开信息，请以当地最新公布为准）："]
    for r in RESOURCES + [SCHOOL_RESOURCE]:
        lines.append(f"· {r['name']}：{r['phone']}（{r['note']}）")
    return "\n".join(lines)
