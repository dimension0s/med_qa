# app/db/repositories/message_meta_repo.py
"""
message_meta_repo - message_meta 表的数据访问层。

职责：
    与 chat_messages 一对一，存长期记忆的语义压缩和结构化信息。
    不自行 commit，事务边界由调用方控制。
"""
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import MessageMeta


class MessageMetaRepository:
    def __init__(self, db: Session):
        self.db = db

    def get(self, message_id: uuid.UUID) -> MessageMeta | None:
        return self.db.get(MessageMeta, message_id)

    def get_many(self, message_ids: list[uuid.UUID]) -> dict[uuid.UUID, MessageMeta]:
        """批量查，返回 {message_id: MessageMeta}，供长记忆一次取多条压缩。"""
        if not message_ids:
            return {}
        stmt = select(MessageMeta).where(MessageMeta.message_id.in_(message_ids))
        rows = self.db.execute(stmt).scalars().all()
        return {r.message_id: r for r in rows}

    def upsert(
        self,
        message_id: uuid.UUID,
        semantic_compression: str | None = None,
        structured_content: dict | None = None,
        meta: dict | None = None,
        rewritten_query: str | None = None,
    ) -> MessageMeta:
        """
        插入或更新。已存在则只更新传入的非 None 字段。
        不 commit。
        """
        obj = self.db.get(MessageMeta, message_id)
        if obj is None:
            obj = MessageMeta(
                message_id=message_id,
                semantic_compression=semantic_compression,
                structured_content=structured_content or {},
                meta=meta or {},
                rewritten_query=rewritten_query,
            )
            self.db.add(obj)
        else:
            if semantic_compression is not None:
                obj.semantic_compression = semantic_compression
            if structured_content is not None:
                obj.structured_content = structured_content
            if meta is not None:
                obj.meta = meta
            if rewritten_query is not None:
                obj.rewritten_query = rewritten_query
        self.db.flush()
        return obj

    def delete(self, message_id: uuid.UUID) -> bool:
        obj = self.db.get(MessageMeta, message_id)
        if obj is None:
            return False
        self.db.delete(obj)
        return True