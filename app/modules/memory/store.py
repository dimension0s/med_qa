# app/modules/memory/store.py
"""
memory/store - 记忆模块统一入口。

职责：
    组合短期记忆（近 3 轮截断）和长期记忆（3~6 轮压缩），
    提供 get_history_section 和 save_turn 两个接口，替换 NullMemoryStore。

与 rag_pipeline 的契约：
    - get_history_section(session_id) -> str：异步，返回拼好的历史文本；
    - save_turn(...) -> None：异步，写 chat_messages + message_meta，统一管理对话落库。
"""
from app.db.repositories.message_meta_repo import MessageMetaRepository
from app.db.repositories.message_repo import MessageRepository
from app.db.session import get_session
from app.modules.memory.long_term import build_long_term
from app.modules.memory.short_term import build_short_term

_LONG_TERM_WINDOW = 6   # 总共取最近 6 轮，其中近 3 轮短期、3~6 轮长期


class MemoryStore:
    """对话记忆的读写入口。"""

    async def get_history_section(self, session_id: str) -> str:
        """
        返回拼好的历史文本，供第二轮改写使用。
        近 3 轮：原文（assistant 截断 300 字符）；
        3~6 轮：语义压缩。
        无历史时返回空串。
        """
        with get_session() as db:
            repo = MessageRepository(db)
            messages = repo.get_recent(session_id, limit=_LONG_TERM_WINDOW * 2)

        if not messages:
            return ""

        short_text = build_short_term(messages)
        long_text = await build_long_term(messages)

        parts = []
        if long_text:
            parts.append(f"【更早对话摘要】\n{long_text}")
        if short_text:
            parts.append(f"【最近对话】\n{short_text}")
        return "\n\n".join(parts)

    async def save_turn(
        self,
        session_id: str,
        question: str,
        answer: str,
        rewritten_query: str = "",
        intent: str = "",
        chunk_ids: list[str] | None = None,
    ) -> None:
        """
        写一轮问答：
            1. chat_messages 的 user + assistant 两条；
            2. assistant 那条的 message_meta（存 rewritten_query / intent / chunk_ids）。
        统一在 memory 模块写库，路由不再写。
        """
        with get_session() as db:
            msg_repo = MessageRepository(db)
            meta_repo = MessageMetaRepository(db)

            user_msg, asst_msg = msg_repo.create_turn(session_id, question, answer)
            meta_repo.upsert(
                asst_msg.message_id,
                meta={
                    "rewritten_query": rewritten_query,
                    "intent": intent,
                    "chunk_ids": chunk_ids or [],
                },
            )
            db.commit()