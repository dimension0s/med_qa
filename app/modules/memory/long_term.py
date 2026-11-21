# app/modules/memory/long_term.py
"""
memory/long_term - 长期记忆。

职责：
    取第 4~6 轮对话（滑出短期窗口的部分），读 message_meta.semantic_compression；
    没有压缩则懒压缩（异步调 LLM），写回 message_meta，下次直接复用。
"""
import uuid

from app.db.models import ChatMessage
from app.db.repositories.message_meta_repo import MessageMetaRepository
from app.db.session import get_session
from app.core.constants import LLM_PURPOSE_CHAT
from app.modules.llm.client import acomplete

_LONG_TERM_START = 3   # 第 4 轮开始（索引从 0 算，第 4 轮是 index 3）
_LONG_TERM_END = 6     # 到第 6 轮
_COMPRESS_MAX_TOKENS = 150

_COMPRESS_PROMPT = """请将以下医疗问答压缩为 100 字以内的摘要，保留疾病、症状、药物、治疗、检查等关键信息。只输出摘要，不要解释。

用户问题：{question}
助手回答：{answer}

摘要："""


def _pair_turns(messages: list[ChatMessage]) -> list[tuple[ChatMessage, ChatMessage]]:
    """把消息列表按 (user, assistant) 配对，按时间升序返回。"""
    pairs = []
    i = 0
    while i < len(messages) - 1:
        if messages[i].role == "user" and messages[i + 1].role == "assistant":
            pairs.append((messages[i], messages[i + 1]))
            i += 2
        else:
            i += 1
    return pairs


async def _lazy_compress(question: str, answer: str) -> str:
    """调 LLM 压缩一轮问答。失败时返回截断原文。"""
    try:
        prompt = _COMPRESS_PROMPT.format(question=question, answer=answer[:_COMPRESS_MAX_TOKENS * 4])
        return (await acomplete(LLM_PURPOSE_CHAT, prompt)).strip()
    except Exception:
        # 压缩失败降级：截断原文
        return f"用户问：{question}；助手答：{answer[:150]}"


async def build_long_term(messages: list[ChatMessage]) -> str:
    """
    从消息列表中取第 4~6 轮，返回压缩后的历史文本。
    messages 按时间升序。没有对应轮次时返回空串。
    """
    pairs = _pair_turns(messages)
    # 取第 4~6 轮（索引 3~5）
    target = pairs[_LONG_TERM_START:_LONG_TERM_END]
    if not target:
        return ""

    assistant_ids = [a.message_id for _, a in target]
    with get_session() as db:
        meta_repo = MessageMetaRepository(db)
        metas = meta_repo.get_many(assistant_ids)

        parts = []
        for q_msg, a_msg in target:
            meta = metas.get(a_msg.message_id)
            if meta and meta.semantic_compression:
                summary = meta.semantic_compression
            else:
                # 懒压缩：调 LLM，写回 message_meta
                summary = await _lazy_compress(q_msg.content, a_msg.content)
                meta_repo.upsert(a_msg.message_id, semantic_compression=summary)
                db.commit()
            parts.append(f"用户：{q_msg.content}\n摘要：{summary}")

        return "\n\n".join(parts)