# app/pipeline/rag_pipeline.py
"""
rag_pipeline - RAG 问答编排。

链路：
    query 改写（第一轮 LoRA + 第二轮历史记忆融合）
      → 意图识别
      → 检索（chitchat 和 history_query 跳过常规医疗检索）
      → 回表取 chunk 内容，拼 context_text
      → prompt 渲染
      → LLM 生成（同步 / 流式）
      → 记忆存储（异步提取压缩+实体）
"""
import asyncio
import time
import uuid
from dataclasses import dataclass, field
from typing import AsyncGenerator

from app.core.constants import LLM_PURPOSE_CHAT, NO_CONTEXT_INTENTS,LLM_PURPOSE_QUERY
from app.db.repositories.chunk_repo import ChunkRepository
from app.db.session import get_session
from app.modules.intent.detector import detect_intent_async
from app.modules.llm.client import acomplete, astream
from app.modules.memory.store import get_history_section, save_turn
from app.modules.prompt.registry import render
from app.modules.query.rewriter import QueryRewriter
from app.modules.search.retriever import retrieve
from app.modules.memory.reporter import search_facts_by_query


@dataclass
class RAGResult:
    original_query: str
    rewritten_query: str
    intent: str
    context_text: str = ""
    answer: str = ""
    citations: list[dict] = field(default_factory=list)
    retrieval_hit: bool = False
    rewrite_ms: float = 0.0
    intent_ms: float = 0.0
    retrieve_ms: float = 0.0
    generate_ms: float = 0.0


# 全局单例：启用第一轮 LoRA 和第二轮历史融合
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


async def _prepare_context(question: str, session_id: str, top_k: int = 5) -> tuple[RAGResult, str]:
    result = RAGResult(original_query=question, rewritten_query=question, intent="default")

    # 1. 第一次拉取：短期记忆（供初步改写）
    history_for_rewrite = await get_history_section(session_id, current_query="")

    # 2. 初步改写与意图识别（用短期记忆）
    rewrite_res = await _rewriter.arewrite(question, history_section=history_for_rewrite)
    result.intent = await detect_intent_async(rewrite_res.final)

    # 3. 根据意图进行【深度改写】（方案一核心）
    if result.intent == "history_query":
        # 如果是历史追问，去捞长期报告
        facts_text = await search_facts_by_query(session_id, question)
        if facts_text:
            # 利用大模型结合报告进行二次改写
            deep_prompt = f"""你是一名医疗助手。用户正在进行历史追问。
【历史档案摘要】：
{facts_text}

【当前用户原始提问】：
{question}

任务：请结合【历史档案摘要】，把用户的【当前用户原始提问】改写为一个包含具体疾病、药物或症状名称的独立查询。如果档案中完全没有相关信息，保持原问题不变。只输出改写后的结果。"""

            # 用大模型做一次深度改写
            deep_rewritten = await acomplete(LLM_PURPOSE_QUERY, deep_prompt)
            result.rewritten_query = deep_rewritten.strip()
        else:
            result.rewritten_query = rewrite_res.final
    else:
        result.rewritten_query = rewrite_res.final

    # 4. 第二次拉取：根据深度改写后的 query，获取最终上下文
    history_for_context = await get_history_section(session_id, current_query=result.rewritten_query)

    # 5. 检索（正常 RAG 流程）
    rag_context = ""
    if result.intent not in NO_CONTEXT_INTENTS:
        if result.intent == "history_query":
            rag_context = "【系统提示：用户正在追问历史记录，请结合历史档案进行回答。】"
        else:
            hits = await asyncio.to_thread(retrieve, result.rewritten_query, top_k)
            if hits:
                rag_context, citations = _build_context([h["chunk_id"] for h in hits])
                result.citations = citations
                result.retrieval_hit = True

    # 6. 组装最终 Prompt
    final_context_parts = []
    if history_for_context:
        final_context_parts.append(f"=== 患者历史医疗档案 ===\n{history_for_context}")
    if rag_context:
        final_context_parts.append(f"=== 医学参考知识库 ===\n{rag_context}")

    result.context_text = "\n\n".join(final_context_parts)
    prompt = render(result.intent, result.rewritten_query, result.context_text)
    return result, prompt


async def answer(question: str, session_id: str, top_k: int = 5) -> RAGResult:
    """同步（非流式）RAG 问答。"""
    result, prompt = await _prepare_context(question, session_id, top_k)

    # 6. LLM 生成
    t0 = time.time()
    result.answer = (await acomplete(LLM_PURPOSE_CHAT, prompt)).strip()
    result.generate_ms = (time.time() - t0) * 1000

    # 7. 异步写入记忆 (后台提取语义压缩和实体)
    await save_turn(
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
    yield 事件：meta / token / done / error
    """
    try:
        # 1-5 步：准备上下文 (改写->意图->检索->Prompt)
        result, prompt = await _prepare_context(question, session_id, top_k)

        # 发送 meta 事件，前端立刻拿到引用、意图、是否命中
        yield {
            "event": "meta",
            "data": {
                "session_id": session_id,
                "rewritten_query": result.rewritten_query,
                "intent": result.intent,
                "citations": result.citations,
                "retrieval_hit": result.retrieval_hit,
                "timings_partial": {
                    "rewrite_ms": result.rewrite_ms,
                    "intent_ms": result.intent_ms,
                    "retrieve_ms": result.retrieve_ms,
                },
            },
        }

        # 6. 流式生成
        t0 = time.time()
        full_answer_parts: list[str] = []
        async for token in astream(LLM_PURPOSE_CHAT, prompt):
            full_answer_parts.append(token)
            yield {"event": "token", "data": {"text": token}}

        result.answer = "".join(full_answer_parts).strip()
        result.generate_ms = (time.time() - t0) * 1000

        # 7. 异步写入记忆
        await save_turn(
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