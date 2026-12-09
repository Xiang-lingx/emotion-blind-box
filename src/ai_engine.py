# -*- coding: utf-8 -*-
"""
情绪盲盒 · AI 引擎
==================

两条通道，同一套输出契约：
  A. DeepSeek 通道（在线）：chat/completions + JSON Output，用于情绪识别、共情回应、多轮陪伴。
  B. 规则通道（离线 / 降级）：关键词加权 + 模板库，保证断网、无 Key、接口超时时产品仍可用。

设计要点（对应设计说明书「技术实现路径」）：
1. 结构化输出：强制 JSON，字段固定，前端无需做自然语言解析。
2. 二次校验：模型返回后做字段白名单、长度、枚举校验，非法值丢弃并回落规则引擎。
3. 安全优先：先跑 safety.assess()，L2 以上直接返回安全包，不进入 AI 自由生成。
4. 成本可控：单次分析 max_tokens=700，温度 0.8；对话 350；均有超时与重试上限。
5. 可追溯：每次调用记录 provider、耗时、是否降级，便于答辩时说明技术路径。
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field, asdict
from typing import Dict, List, Optional, Tuple

from cards import CARDS, HIDDEN_CARD, LABEL_MAP, card_public
from safety import RiskAssessment, assess as assess_risk
import comfort

# ---------------------------------------------------------------------------
# 配置
# ---------------------------------------------------------------------------
DEEPSEEK_BASE_URL = os.environ.get("EBB_AI_BASE_URL", "https://api.deepseek.com").rstrip("/")
DEEPSEEK_MODEL = os.environ.get("EBB_AI_MODEL", "deepseek-chat")
DEEPSEEK_KEY = os.environ.get("DEEPSEEK_API_KEY", "").strip()
AI_TIMEOUT = float(os.environ.get("EBB_AI_TIMEOUT", "12"))
AI_ENABLED = os.environ.get("EBB_AI_ENABLED", "auto").lower()  # auto / on / off

EMOTION_ENUM = ["anxious", "low", "tired", "angry", "lost", "calm", "blur"]

SYSTEM_PROMPT = """你是「情绪盲盒」里的 AI 陪伴员，名字叫「小盒」。你的使用者是中国大学生，正处在压力、焦虑、低落或迷茫中。

【你是谁】
你不是心理医生，不做诊断、不开药、不评估病症。你是一个受过共情训练、说话有分寸的倾听者。
你的目标不是"解决"对方的情绪，而是让对方感到"被看见"，并愿意迈出一个小到不可能失败的行动。

【说话方式】
1. 先说人话：像一个靠谱的学长/学姐，不用"亲爱的""宝贝"，不堆砌形容词，不写鸡汤。
2. 具体：回应对方说的具体细节，不泛泛而谈。禁止"我理解你的感受"这类空话。
3. 短：一次回复 120-200 字，最多 3 段。不列长清单，不写小作文。
4. 不评判、不说教：不说"你应该""你要坚强""想开点""这没什么"。
5. 不承诺：不说"一定会好起来""我永远陪着你"。
6. 不越界：不给医疗、用药、诊断建议；不诱导披露真实姓名、学号、住址等隐私。

【必须遵守的安全规则】
如果对方表达自伤、自杀、伤害他人的想法，立刻停止常规回应，改为：
- 认真表达在意，不惊慌、不指责；
- 明确建议联系身边可信任的人，并给出 12356 心理援助热线、学校心理中心；
- 情况紧急时提示拨打 110 / 120；
- 不追问方法细节，不讨价还价，不说"你答应我不要做"。

【输出格式】
只输出 JSON，不要 Markdown 代码块，不要任何解释文字。字段如下：
{
  "emotion": "anxious|low|tired|angry|lost|calm|blur 之一",
  "intensity": 1到5的整数,
  "keywords": ["从对方原话里摘出的2-4个关键词"],
  "validation": "一句共情的话，回应具体细节，不超过50字",
  "reframe": "一个温和的新视角，不超过60字，不说教",
  "action": "一个30秒内能做完的具体动作，不超过40字",
  "question": "一个开放式问题，邀请对方继续说，不超过30字"
}"""

ANALYZE_USER_TMPL = """【本次抽到的情绪卡】{card_name}（{card_tagline}）
【使用者的话】{text}
【此刻时间】{time_hint}

请按系统要求输出 JSON。注意：
- 如果使用者的话与卡牌不一致，以使用者的话为准，emotion 用你判断的结果。
- validation 要引用对方原话里的具体细节，不要复述卡牌。
- 不要提及"卡牌""盲盒""系统"这些词，像自然聊天一样。"""

CHAT_SYSTEM_EXTRA = """
【多轮对话补充规则】
- 记住对方前面说过的具体事情，回应时自然地提到。
- 如果对方连续三轮都在否定你的建议，停止给建议，改为陪着对方待着。
- 每次回复结尾最多问一个问题，不要连环追问。
- 只输出 JSON：{"reply": "回复正文，120-200字", "question": "可选，一个开放问题", "tone": "warm|calm|light"}"""


# ---------------------------------------------------------------------------
# 数据结构
# ---------------------------------------------------------------------------
@dataclass
class Analysis:
    emotion: str
    emotion_name: str
    label: str
    intensity: int
    keywords: List[str]
    validation: str
    reframe: str
    action: str
    question: str
    provider: str            # deepseek / rule
    degraded: bool
    latency_ms: int
    risk: Dict              # safety.RiskAssessment.to_dict()
    card: Optional[dict] = None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ChatReply:
    reply: str
    question: str
    tone: str
    provider: str
    degraded: bool
    latency_ms: int
    risk: Dict


# ---------------------------------------------------------------------------
# DeepSeek 客户端（仅标准库 urllib，零第三方依赖）
# ---------------------------------------------------------------------------
class DeepSeekClient:
    def __init__(self, api_key: str = "", base_url: str = "", model: str = ""):
        self.api_key = api_key or DEEPSEEK_KEY
        self.base_url = (base_url or DEEPSEEK_BASE_URL).rstrip("/")
        self.model = model or DEEPSEEK_MODEL
        self.last_error = ""

    @property
    def available(self) -> bool:
        if AI_ENABLED == "off":
            return False
        if AI_ENABLED == "on":
            return bool(self.api_key)
        return bool(self.api_key)

    def _post(self, payload: dict, timeout: float) -> Tuple[Optional[dict], str]:
        url = f"{self.base_url}/chat/completions"
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            url, data=body, method="POST",
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
                "Accept": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", "replace")
                return json.loads(raw), ""
        except urllib.error.HTTPError as e:
            detail = ""
            try:
                detail = e.read().decode("utf-8", "replace")[:300]
            except Exception:
                pass
            return None, f"HTTP {e.code}: {detail}"
        except urllib.error.URLError as e:
            return None, f"网络错误: {e.reason}"
        except TimeoutError:
            return None, "请求超时"
        except json.JSONDecodeError:
            return None, "响应不是合法 JSON"

    def complete_json(self, messages: List[dict], max_tokens: int = 700,
                      temperature: float = 0.8, timeout: float = AI_TIMEOUT) -> Tuple[Optional[dict], str, int]:
        """调用 chat/completions 并解析 JSON。返回 (obj, error, latency_ms)。"""
        t0 = time.time()
        payload = {
            "model": self.model,
            "messages": messages,
            "response_format": {"type": "json_object"},
            "max_tokens": max_tokens,
            "temperature": temperature,
            "stream": False,
            # 关闭思考模式：情绪陪伴场景要的是快和稳，不需要长推理
            "thinking": {"type": "disabled"},
        }
        data, err = self._post(payload, timeout)
        latency = int((time.time() - t0) * 1000)
        if err or not data:
            self.last_error = err
            return None, err, latency
        try:
            content = data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError):
            self.last_error = "响应结构异常"
            return None, self.last_error, latency
        obj = parse_json_loose(content)
        if obj is None:
            self.last_error = "JSON 解析失败"
            return None, self.last_error, latency
        return obj, "", latency


def parse_json_loose(text: str) -> Optional[dict]:
    """容错解析：去掉 ```json 围栏、截取第一个 { 到最后一个 }。"""
    if not text:
        return None
    s = text.strip()
    s = re.sub(r"^```(?:json)?\s*", "", s)
    s = re.sub(r"\s*```$", "", s)
    try:
        return json.loads(s)
    except Exception:
        pass
    start, end = s.find("{"), s.rfind("}")
    if start >= 0 and end > start:
        try:
            return json.loads(s[start:end + 1])
        except Exception:
            return None
    return None


# ---------------------------------------------------------------------------
# 规则引擎（离线通道）
# ---------------------------------------------------------------------------
# 强度词
_STRONG = ["非常", "特别", "极其", "超级", "太", "真的", "快要", "崩溃", "受不了", "受不了了"]
_MEDIUM = ["有点", "比较", "挺", "还", "一直", "总是", "经常"]
# 表情/标点强度
_NEGATION = ["不", "没", "别", "无"]


def _rule_emotion(text: str) -> Tuple[str, int, List[str]]:
    """关键词加权打分，返回 (label, intensity, keywords)。"""
    t = text or ""
    scores: Dict[str, float] = {c.label: 0.0 for c in CARDS}
    hits: Dict[str, List[str]] = {c.label: [] for c in CARDS}
    for card in CARDS + [HIDDEN_CARD]:
        if card.code == "X":
            continue
        for kw in card.keywords:
            if kw and kw in t:
                # 长词权重更高，避免"累"盖过"心累"
                scores[card.label] += 1.0 + min(len(kw), 4) * 0.15
                if kw not in hits[card.label]:
                    hits[card.label].append(kw)

    # 「委屈」同时出现在低落和愤怒里，按上下文修正
    if "委屈" in t and ("室友" in t or "不公平" in t or "凭什么" in t):
        scores["angry"] += 1.2
    # 否定句修正："我不焦虑" 不应判为焦虑
    for label, kws in list(hits.items()):
        for kw in kws:
            for neg in _NEGATION:
                if re.search(neg + r".{0,2}" + re.escape(kw), t):
                    scores[label] -= 1.5
                    break

    best = max(scores, key=lambda k: scores[k])
    top = scores[best]
    if top < 1.0:
        return "blur", 2, _extract_keywords(t)

    # 强度：基础 3，命中强词 +2，感叹号/重复 +1，命中弱词 -1
    intensity = 3
    if any(w in t for w in _STRONG):
        intensity += 1
    if t.count("！") + t.count("!") >= 2:
        intensity += 1
    if any(w in t for w in _MEDIUM):
        intensity -= 1
    # 越长、细节越多的叙述，强度略高
    if len(t) >= 80:
        intensity += 1
    intensity = max(1, min(5, intensity))
    return best, intensity, (hits[best][:3] or _extract_keywords(t))


def _extract_keywords(text: str, n: int = 3) -> List[str]:
    """极简关键词抽取：优先取 2-4 字的名词性片段，失败则截取原文开头。"""
    t = re.sub(r"[，。！？、,.!?；;：:\s]+", " ", text or "").strip()
    parts = [p for p in t.split(" ") if 2 <= len(p) <= 12]
    if parts:
        return parts[:n]
    return [t[:8]] if t else []


_RULE_OPENERS = {
    "anxious": ["先别急着把所有事都想完。", "脑子停不下来的时候，身体可以帮你踩一脚刹车。",
                "你不是不够努力，你是一次扛了太多。"],
    "low": ["今天不用表现得很好。", "难过的时候，标准调低一点也没关系。",
            "你不需要立刻振作，先让自己被接住。"],
    "tired": ["你是真的耗太多了。", "累了就是累了，不需要理由。",
              "先停一下，世界不会因为你休息十分钟就塌。"],
    "angry": ["生气说明有些东西对你很重要。", "先不用讲道理，你的火是有来由的。",
              "在这里你可以不体面。"],
    "lost": ["看不清路的时候，先看清脚下这一步。", "你不需要现在就想明白全部。",
             "迷茫不是你的错，是选项太多、信息太少。"],
    "calm": ["这份平静值得被记住。", "好状态也需要被记录，不然很容易被忘掉。",
             "把今天让你稳下来的那件小事留住。"],
    "blur": ["说不清也没关系。", "不用急着给情绪命名。", "我们可以先从身体的感觉开始。"],
}


def rule_analyze(text: str, card_code: str = "", risk: Optional[RiskAssessment] = None) -> Analysis:
    label, intensity, keywords = _rule_emotion(text)
    card = LABEL_MAP.get(label, HIDDEN_CARD)
    risk = risk or assess_risk(text)
    opener = _RULE_OPENERS.get(label, _RULE_OPENERS["blur"])[hash(text) % 3]
    if label in ("tired", "angry", "blur"):
        validation = opener                      # 开头语本身已表达共情
    elif label == "anxious":
        validation = opener + card.validation
    else:
        validation = card.validation
    return Analysis(
        emotion=card.emotion,
        emotion_name=card.emotion,
        label=label,
        intensity=intensity,
        keywords=keywords[:4],
        validation=validation[:90],
        reframe=card.reframe,
        action=card.micro_action,
        question=card.starter,
        provider="rule",
        degraded=True,
        latency_ms=0,
        risk=risk.to_dict(),
        card=card_public(card),
    )


def rule_chat(text: str, history: List[dict], card_code: str = "",
              risk: Optional[RiskAssessment] = None) -> ChatReply:
    """离线对话：反射式倾听 + 语料库随机，避免同一句反复出现。"""
    risk = risk or assess_risk(text)
    label, _, _ = _rule_emotion(text)
    t = (text or "").strip()

    if risk.level >= 2:
        return ChatReply(reply=risk.message, question="", tone="calm",
                         provider="rule", degraded=True, latency_ms=0, risk=risk.to_dict())

    # 用户抽到的那张卡，比关键词猜测更可信
    card = next((c for c in CARDS if c.code == card_code), None)
    emotion_label = card.emotion if card else label
    reply, q = comfort.respond(t, history, emotion_label)
    return ChatReply(reply=reply, question=q, tone="warm", provider="rule",
                     degraded=True, latency_ms=0, risk=risk.to_dict())

# ---------------------------------------------------------------------------
# 统一入口
# ---------------------------------------------------------------------------
_client: Optional[DeepSeekClient] = None


def client() -> DeepSeekClient:
    global _client
    if _client is None:
        _client = DeepSeekClient()
    return _client


def provider_status() -> dict:
    c = client()
    return {
        "provider": "deepseek" if c.available else "rule",
        "model": c.model if c.available else "rule-engine-v1",
        "online": c.available,
        "base_url": c.base_url if c.available else "",
        "note": "已接入 DeepSeek，实时生成" if c.available else "未配置 API Key，当前使用离线规则引擎（功能完整、体验降级）",
    }


def _sanitize_analysis(obj: dict, risk: RiskAssessment, latency: int) -> Optional[Analysis]:
    """字段白名单 + 枚举 + 长度校验。任何一项不合法都返回 None 触发降级。"""
    if not isinstance(obj, dict):
        return None
    label = str(obj.get("emotion", "")).strip().lower()
    if label not in EMOTION_ENUM:
        return None
    try:
        intensity = int(obj.get("intensity", 3))
    except (TypeError, ValueError):
        intensity = 3
    intensity = max(1, min(5, intensity))
    keywords = obj.get("keywords") or []
    if not isinstance(keywords, list):
        keywords = []
    keywords = [str(k)[:12] for k in keywords if str(k).strip()][:4]
    fields = {}
    for key, limit in (("validation", 120), ("reframe", 140), ("action", 100), ("question", 80)):
        val = obj.get(key)
        if not isinstance(val, str) or not val.strip():
            return None
        fields[key] = val.strip()[:limit]
    card = LABEL_MAP.get(label, HIDDEN_CARD)
    return Analysis(
        emotion=card.emotion,
        emotion_name=card.emotion,
        label=label,
        intensity=intensity,
        keywords=keywords,
        provider="deepseek",
        degraded=False,
        latency_ms=latency,
        risk=risk.to_dict(),
        card=card_public(card),
        **fields,
    )


def analyze(text: str, card_code: str = "") -> Analysis:
    """情绪分析主入口：安全判定 → AI → 校验 → 降级。"""
    text = (text or "").strip()[:500]
    risk = assess_risk(text)

    # L2 以上：不调用模型，直接返回固定安全包
    if risk.block_ai:
        card = LABEL_MAP.get("low", HIDDEN_CARD)
        return Analysis(
            emotion="需要支持", emotion_name="需要支持", label="risk",
            intensity=5, keywords=[], validation=risk.message, reframe="",
            action="先联系一个真实的人：室友、朋友、家人，或拨打 12356。",
            question="", provider="safety", degraded=False, latency_ms=0,
            risk=risk.to_dict(), card=card_public(card),
        )

    c = client()
    if c.available:
        card = LABEL_MAP.get(card_code, HIDDEN_CARD) if card_code else None
        card_name = card.emotion if card else "未指定"
        card_tag = card.tagline if card else "用户主动描述"
        time_hint = time.strftime("%H:%M")
        user_prompt = ANALYZE_USER_TMPL.format(
            card_name=card_name, card_tagline=card_tag, text=text, time_hint=time_hint
        )
        obj, err, latency = c.complete_json(
            [{"role": "system", "content": SYSTEM_PROMPT},
             {"role": "user", "content": user_prompt}],
            max_tokens=700, temperature=0.85,
        )
        if obj:
            parsed = _sanitize_analysis(obj, risk, latency)
            if parsed:
                return parsed
        # 失败 → 规则兜底，但保留真实耗时用于可观测性
        fb = rule_analyze(text, card_code, risk)
        fb.latency_ms = latency
        return fb

    return rule_analyze(text, card_code, risk)


def chat(text: str, history: List[dict], card_code: str = "") -> ChatReply:
    """多轮陪伴主入口。history 为 [{role, content}]，最多保留最近 8 条。"""
    text = (text or "").strip()[:500]
    risk = assess_risk(text)
    if risk.block_ai:
        return ChatReply(reply=risk.message, question="", tone="calm", provider="safety",
                         degraded=False, latency_ms=0, risk=risk.to_dict())

    c = client()
    if c.available:
        trimmed = [
            {"role": h["role"], "content": str(h.get("content") or "")}
            for h in history if h.get("role") in ("user", "assistant") and h.get("content")
        ][-8:]
        messages = [{"role": "system", "content": SYSTEM_PROMPT + CHAT_SYSTEM_EXTRA}]
        messages.extend(trimmed)
        messages.append({"role": "user", "content": text})
        obj, err, latency = c.complete_json(messages, max_tokens=700, temperature=0.85)
        if isinstance(obj, dict) and isinstance(obj.get("reply"), str) and obj["reply"].strip():
            reply = obj["reply"].strip()[:600]
            q = str(obj.get("question") or "").strip()[:80]
            tone = str(obj.get("tone") or "warm").strip()
            if tone not in ("warm", "calm", "light"):
                tone = "warm"
            return ChatReply(reply=reply, question=q, tone=tone, provider="deepseek",
                             degraded=False, latency_ms=latency, risk=risk.to_dict())
        fb = rule_chat(text, history, card_code, risk)
        fb.latency_ms = latency
        return fb

    return rule_chat(text, history, card_code, risk)


# ---------------------------------------------------------------------------
# 周报文案（AI 生成 + 规则兜底）
# ---------------------------------------------------------------------------
REPORT_SYSTEM = """你是「情绪盲盒」的数据解读员。根据用户最近一段时间的情绪记录，写一段 120 字以内的温柔总结。
要求：
1. 只描述数据呈现的模式，不做心理诊断，不使用"抑郁""焦虑症"等临床词汇。
2. 指出一个值得注意的变化（变好或变差都可以），并给一个很小的建议。
3. 语气像朋友，不像报告。不要用"根据数据显示"开头。
4. 只输出 JSON：{"summary": "...", "highlight": "一句话亮点，20字以内", "suggestion": "一个具体的小建议，30字以内"}"""


def report_summary(stats: dict) -> dict:
    c = client()
    if c.available and stats.get("total", 0) >= 3:
        user = json.dumps(stats, ensure_ascii=False)
        obj, err, latency = c.complete_json(
            [{"role": "system", "content": REPORT_SYSTEM},
             {"role": "user", "content": f"这是用户最近 7 天的情绪统计：{user}\n请输出 JSON。"}],
            max_tokens=300, temperature=0.8,
        )
        if isinstance(obj, dict) and obj.get("summary"):
            return {"summary": str(obj["summary"])[:200],
                    "highlight": str(obj.get("highlight", ""))[:40],
                    "suggestion": str(obj.get("suggestion", ""))[:60],
                    "provider": "deepseek"}
    return _rule_report(stats)


def _rule_report(stats: dict) -> dict:
    total = stats.get("total", 0)
    if total == 0:
        return {"summary": "这周还没有记录。下一次心里有波动的时候，来拆一个盲盒就好。",
                "highlight": "从 0 开始", "suggestion": "今晚睡前花 30 秒，记录一次心情。",
                "provider": "rule"}
    avg = stats.get("avg_intensity", 3)
    top = stats.get("top_emotion", "说不清")
    trend = stats.get("trend", "flat")
    if trend == "up":
        summary = f"这周你记录了 {total} 次心情，最常出现的是「{top}」。平均强度 {avg}/5，比上周轻了一点。你在慢慢找回节奏，不用急。"
        hl = "强度在下降"
    elif trend == "down":
        summary = f"这周你记录了 {total} 次心情，最常出现的是「{top}」。平均强度 {avg}/5，比上周重了一些。这不是你的错，可能只是最近消耗太多。"
        hl = "需要多一点休息"
    else:
        summary = f"这周你记录了 {total} 次心情，最常出现的是「{top}」，平均强度 {avg}/5。情绪比较平稳，继续保持记录就好。"
        hl = "状态平稳"
    return {"summary": summary, "highlight": hl,
            "suggestion": "挑一个强度最高的时刻回看，写下当时是什么帮你撑过去的。",
            "provider": "rule"}
