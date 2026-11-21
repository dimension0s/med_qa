# app/modules/llm/client.py
"""
llm/client - DeepSeek 客户端封装。

职责：
    按用途（intent/chat/query）提供 LLM 实例，懒加载 + 缓存。
    业务代码只调 complete(purpose, prompt)，不直接依赖 langchain。
"""
from functools import lru_cache

from langchain_openai import ChatOpenAI

from app.core.config import settings
from app.modules.llm import profiles

from typing import AsyncGenerator


@lru_cache(maxsize=None)
def _build(profile: profiles.LLMProfile) -> ChatOpenAI:
    return ChatOpenAI(
        model=settings.deepseek_model,
        openai_api_key=settings.deepseek_api_key,
        openai_api_base=settings.deepseek_base_url,
        max_tokens=profile.max_tokens,
        temperature=profile.temperature,
        timeout=settings.llm_timeout,
        max_retries=settings.llm_max_retries,
    )


def get_llm(purpose: str) -> ChatOpenAI:
    """purpose: 'intent' | 'chat' | 'query'"""
    return _build(getattr(profiles, purpose.upper()))


async def acomplete(purpose: str, prompt: str) -> str:
    """异步调用，返回文本内容。"""
    llm = get_llm(purpose)
    resp = await llm.ainvoke(prompt)
    return resp.content

async def astream(purpose: str, prompt: str) -> AsyncGenerator[str, None]:
    """
    异步流式调用，逐 token yield 文本片段。
    用于 /chat/stream 的 SSE 输出。
    """
    llm = get_llm(purpose)
    async for chunk in llm.astream(prompt):
        if chunk.content:
            yield chunk.content