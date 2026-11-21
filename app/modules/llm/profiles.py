# app/modules/llm/profiles.py
"""
llm/profiles - 不同用途的 LLM 参数配置。
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class LLMProfile:
    name: str
    max_tokens: int
    temperature: float


INTENT = LLMProfile("intent", max_tokens=20, temperature=0.0)
CHAT = LLMProfile("chat", max_tokens=1024, temperature=0.3)
QUERY = LLMProfile("query", max_tokens=100, temperature=0.0)