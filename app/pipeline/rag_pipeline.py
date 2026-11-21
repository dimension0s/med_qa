# app/pipeline/rag_pipeline.py
"""
rag_pipeline - RAG 问答编排。

链路：
    query 改写（第一轮 LoRA + 第二轮历史占位）
      → 意图识别（用改写后的 query）
      → 检索（chitchat 跳过）
      → 回表取 chunk 内容，拼 context_text
      → prompt 渲染
      → LLM 生成
      → 写记忆（占位）

当前占位：
    - memory 用 NullMemoryStore，第二轮改写跳过、不保存对话；
    - LLM 用 DeepSeek，同步 / 流式两种调用方式。
"""
import asyncio
import time
import uuid
from dataclasses import dataclass, field
from typing import AsyncGenerator

from app.core.constants import LLM_PURPOSE_CHAT, NO_CONTEXT_INTENTS
from app.db.repositories.chunk_repo import ChunkRepository
from app.db.session import get_session
from app.modules.intent.detector import detect_intent_async
from app.modules.llm.client import acomplete, astream
from app.modules.prompt.registry import render
from app.modules.query.rewriter import QueryRewriter
from app.modules.search.retriever import retrieve
from app.modules.memory.store import MemoryStore
_memory = MemoryStore()

@dataclass
class RAGResult:
    original_query: str
    rewritten_query: str
    intent: str
    context_text: str = ""
    answer: str = ""
    citations: list[dict] = field(default_factory=list)
    retrieval_hit: bool = False          # 新增：是否检索到结果
    rewrite_ms: float = 0.0
    intent_ms: float = 0.0
    retrieve_ms: float = 0.0
    generate_ms: float = 0.0


_rewriter = QueryRewriter(enable_first_round=True, enable_second_round=True)



def _build_context(chunk_ids: list[str]) -> tuple[str, list[dict]]:
    """
    回表取 chunk 内容，拼 context_text，同时返回引用列表。
    context_text 带序号，便于模型引用；citations 供前端展示来源。
    """
    with get_session() as db:
        repo = ChunkRepository(db)
        chunks = repo.get_by_ids([uuid.UUID(cid) for cid in chunk_ids])

    by_id = {str(c.chunk_id): c for c in chunks}
    parts, citations = [], []
    for i, cid in enumerate(chunk_ids, start=1):
        c = by_id.get(cid)
        if not c:
            continue
        parts.append(f"[资料{i}] {c.content}")
        citations.append({
            "chunk_id": cid,
            "document_id": str(c.document_id),
            "page_no": (c.meta or {}).get("page_no"),
            "preview": c.content[:100],
        })
    return "\n\n".join(parts), citations


async def answer(question: str, session_id: str, top_k: int = 5) -> RAGResult:
    """异步 RAG 问答。"""
    result = RAGResult(original_query=question, rewritten_query=question, intent="default")

    # 1. 改写（异步）
    t0 = time.time()
    history =  await _memory.get_history_section(session_id)
    rewrite_res = await _rewriter.arewrite(question, history_section=history or None)
    result.rewritten_query = rewrite_res.final
    result.rewrite_ms = (time.time() - t0) * 1000

    # 2. 意图识别（异步，用改写后的 query）
    t0 = time.time()
    result.intent = await detect_intent_async(result.rewritten_query)
    result.intent_ms = (time.time() - t0) * 1000

    # 3. 检索（同步 CPU 计算，放线程池）
    if result.intent not in NO_CONTEXT_INTENTS:
        t0 = time.time()
        hits = await asyncio.to_thread(retrieve, result.rewritten_query, top_k)
        result.retrieve_ms = (time.time() - t0) * 1000
        if hits:
            context_text, citations = _build_context([h["chunk_id"] for h in hits])
            result.context_text = context_text
            result.citations = citations
            result.retrieval_hit = True   # 新增：检索到结果

    # 4. prompt 渲染
    prompt = render(result.intent, result.rewritten_query, result.context_text)

    # 5. LLM 生成（异步）
    t0 = time.time()
    result.answer = (await acomplete(LLM_PURPOSE_CHAT, prompt)).strip()
    result.generate_ms = (time.time() - t0) * 1000

    # 6. 写记忆
    await _memory.save_turn(
        session_id, question, result.answer,
        rewritten_query=result.rewritten_query,
        intent=result.intent,
        chunk_ids=[c["chunk_id"] for c in result.citations],
    )

    return result


async def answer_stream(
    question: str,
    session_id: str,
    top_k: int = 5,
) -> AsyncGenerator[dict, None]:
    """
    流式 RAG 问答。
    yield 的事件：
        {"event": "meta", "data": {rewritten_query, intent, citations, retrieval_hit, timings_partial}}
        {"event": "token", "data": {"text": "..."}}
        {"event": "done", "data": {timings_full}}
        {"event": "error", "data": {"message": "..."}}
    """
    result = RAGResult(original_query=question, rewritten_query=question, intent="default")

    try:
        # 1. 改写
        t0 = time.time()
        history = await _memory.get_history_section(session_id)
        rewrite_res = await _rewriter.arewrite(question, history_section=history or None)
        result.rewritten_query = rewrite_res.final
        result.rewrite_ms = (time.time() - t0) * 1000

        # 2. 意图（用改写后的 query）
        t0 = time.time()
        result.intent = await detect_intent_async(result.rewritten_query)
        result.intent_ms = (time.time() - t0) * 1000

        # 3. 检索
        if result.intent not in NO_CONTEXT_INTENTS:
            t0 = time.time()
            hits = await asyncio.to_thread(retrieve, result.rewritten_query, top_k)
            result.retrieve_ms = (time.time() - t0) * 1000
            if hits:
                context_text, citations = _build_context([h["chunk_id"] for h in hits])
                result.context_text = context_text
                result.citations = citations
                result.retrieval_hit = True   # 新增：检索到结果

        # 4. 先发 meta 事件，前端立刻拿到引用、意图、是否命中
        yield {
            "event": "meta",
            "data": {
                "session_id": session_id,
                "rewritten_query": result.rewritten_query,
                "intent": result.intent,
                "citations": result.citations,
                "retrieval_hit": result.retrieval_hit,   # 新增
                "timings_partial": {
                    "rewrite_ms": result.rewrite_ms,
                    "intent_ms": result.intent_ms,
                    "retrieve_ms": result.retrieve_ms,
                },
            },
        }

        # 5. 渲染 prompt + 流式生成
        prompt = render(result.intent, result.rewritten_query, result.context_text)
        t0 = time.time()
        full_answer_parts: list[str] = []
        async for token in astream(LLM_PURPOSE_CHAT, prompt):
            full_answer_parts.append(token)
            yield {"event": "token", "data": {"text": token}}

        result.answer = "".join(full_answer_parts).strip()
        result.generate_ms = (time.time() - t0) * 1000

        # 6. 写记忆
        await _memory.save_turn(
            session_id, question, result.answer,
            rewritten_query=result.rewritten_query,
            intent=result.intent,
            chunk_ids=[c["chunk_id"] for c in result.citations],
        )

        yield {
            "event": "done",
            "data": {
                "timings": {
                    "rewrite_ms": result.rewrite_ms,
                    "intent_ms": result.intent_ms,
                    "retrieve_ms": result.retrieve_ms,
                    "generate_ms": result.generate_ms,
                },
            },
        }
    except Exception as e:
        yield {"event": "error", "data": {"message": str(e)}}