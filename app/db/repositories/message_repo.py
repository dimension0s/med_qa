# app/db/repositories/message_repo.py
"""
message_repo - chat_messages 表的数据访问层。

职责：
    封装会话消息的写入和查询，供 rag_pipeline、memory、API 层调用。
    不自行 commit，事务边界由调用方控制。
    不使用数据库外键，session_id 为逻辑关联。

设计约定：
    - role 只允许 'user' / 'assistant'，写入时校验；
    - list_by_session 按 created_time 升序返回，保证对话顺序；
    - get_recent 取最近 N 条，供 memory 短期记忆使用；
    - 扩展字段（改写后 query、检索 chunk ID、语义压缩等）等 memory 开发时
      单独建 message_meta 表或用 JSONB 列，当前主表不承载。
"""
import uuid

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db.models import ChatMessage

VALID_ROLES = {"user", "assistant"}


class MessageRepository:
    """chat_messages 表的数据访问层。"""

    def __init__(self, db: Session):
        self.db = db

    # ------------------------------------------------------------
    # 写入
    # ------------------------------------------------------------
    def create(self, session_id: str, role: str, content: str) -> ChatMessage:
        """
        写入一条消息。role 非法时抛 ValueError。
        返回新建的 ChatMessage（已 flush，message_id 和 created_time 已生成）。
        不 commit。
        """
        if role not in VALID_ROLES:
            raise ValueError(f"非法 role: {role}，只允许 {VALID_ROLES}")
        msg = ChatMessage(session_id=session_id, role=role, content=content)
        self.db.add(msg)
        self.db.flush()   # 拿到 message_id 和 created_time，但不提交事务
        return msg

    def create_turn(self, session_id: str, question: str, answer: str) -> tuple[ChatMessage, ChatMessage]:
        """
        写入一轮问答（user + assistant 两条）。
        返回 (user_msg, assistant_msg)。不 commit。
        """
        user_msg = self.create(session_id, "user", question)
        assistant_msg = self.create(session_id, "assistant", answer)
        return user_msg, assistant_msg

    # ------------------------------------------------------------
    # 查询
    # ------------------------------------------------------------
    def list_by_session(self, session_id: str, limit: int | None = None) -> list[ChatMessage]:
        """
        按会话查消息，created_time 升序（对话顺序）。
        limit 不为空时只取最近 limit 条，但仍按升序返回。
        """
        stmt = (
            select(ChatMessage)
            .where(ChatMessage.session_id == session_id)
            .order_by(ChatMessage.created_time.asc())
        )
        if limit:
            # 先按时间倒序取最近 N 条，再反转回升序
            sub = stmt.order_by(ChatMessage.created_time.desc()).limit(limit).subquery()
            stmt = select(ChatMessage).from_statement(
                select(sub).order_by(sub.c.created_time.asc())
            )
        return list(self.db.execute(stmt).scalars().all())

    def get_recent(self, session_id: str, limit: int = 10) -> list[ChatMessage]:
        """
        取最近 limit 条消息，按时间升序返回。
        供 memory 短期记忆使用。
        """
        stmt = (
            select(ChatMessage)
            .where(ChatMessage.session_id == session_id)
            .order_by(ChatMessage.created_time.desc())
            .limit(limit)
        )
        msgs = list(self.db.execute(stmt).scalars().all())
        return list(reversed(msgs))   # 反转回升序

    def count_by_session(self, session_id: str) -> int:
        """统计某会话的消息数。"""
        from sqlalchemy import func
        stmt = select(func.count()).select_from(ChatMessage).where(
            ChatMessage.session_id == session_id
        )
        return self.db.execute(stmt).scalar_one()

    # ------------------------------------------------------------
    # 删除
    # ------------------------------------------------------------
    def delete_by_session(self, session_id: str) -> int:
        """删除某会话所有消息。返回删除条数。不 commit。"""
        stmt = delete(ChatMessage).where(ChatMessage.session_id == session_id)
        return self.db.execute(stmt).rowcount

    def delete_by_id(self, message_id: uuid.UUID) -> bool:
        """删除单条消息。返回是否删除成功。"""
        stmt = delete(ChatMessage).where(ChatMessage.message_id == message_id)
        return self.db.execute(stmt).rowcount > 0