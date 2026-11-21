# app/modules/intent/detector.py
"""
intent/detector - 意图识别。

核心逻辑：调 LLM → 解析 → 白名单校验 → fallback

职责：
    调用 LLM 对用户 query 做意图分类，输出白名单内的意图名。
    解析失败、LLM 异常、非法意图一律 fallback 到 default，不阻塞主链路。
"""
import re

from app.core.constants import (
    ALL_INTENTS, INTENT_DEFAULT, LLM_PURPOSE_INTENT,
)
from app.modules.intent.prompt import build_intent_prompt
from app.modules.llm.client import acomplete


# 匹配英文单词，去掉标点、解释
_WORD_RE = re.compile(r"[a-zA-Z_]+")


def _parse_intent(raw: str) -> str:
    """从 LLM 输出中提取意图名，非法则返回 default。"""
    if not raw:
        return INTENT_DEFAULT
    # 取第一个英文单词，转小写
    m = _WORD_RE.search(raw)
    if not m:
        return INTENT_DEFAULT
    candidate = m.group(0).lower()
    return candidate if candidate in ALL_INTENTS else INTENT_DEFAULT


async def detect_intent_async(user_query: str) -> str:
    """异步版意图识别。"""
    if not user_query or not user_query.strip():
        return INTENT_DEFAULT
    try:
        prompt = build_intent_prompt(user_query)
        raw = await acomplete(LLM_PURPOSE_INTENT, prompt)
        return _parse_intent(raw)
    except Exception:
        return INTENT_DEFAULT