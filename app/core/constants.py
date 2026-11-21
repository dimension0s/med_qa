# app/core/constants.py
"""
core/constants - 全局常量。

职责：
    集中管理意图白名单、LLM 用途等跨模块共享的常量，避免多处硬编码不一致。
"""

# ---------- 意图 ----------
INTENT_EMERGENCY = "emergency"
INTENT_SYMPTOM = "symptom"
INTENT_TREATMENT = "treatment"
INTENT_MEDICATION = "medication"
INTENT_TEST = "test"
INTENT_KNOWLEDGE = "knowledge"
INTENT_PREVENTION = "prevention"
INTENT_REFERRAL = "referral"
INTENT_CHITCHAT = "chitchat"
INTENT_DEFAULT = "default"

ALL_INTENTS = {
    INTENT_EMERGENCY, INTENT_SYMPTOM, INTENT_TREATMENT, INTENT_MEDICATION,
    INTENT_TEST, INTENT_KNOWLEDGE, INTENT_PREVENTION, INTENT_REFERRAL,
    INTENT_CHITCHAT, INTENT_DEFAULT,
}

# 不需要参考资料即可回答的意图（检索层可跳过检索）
NO_CONTEXT_INTENTS = {INTENT_CHITCHAT}

# ---------- LLM 用途 ----------
LLM_PURPOSE_INTENT = "intent"
LLM_PURPOSE_CHAT = "chat"
LLM_PURPOSE_QUERY = "query"