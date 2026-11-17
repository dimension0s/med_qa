# app/db/repositories/document_repo.py
"""对 documents 表的增删改查"""
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Document


class DocumentRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, file_id: uuid.UUID) -> Document | None:
        return self.db.get(Document, file_id)

    def get_by_hash(self, file_hash: str) -> Document | None:
        stmt = select(Document).where(Document.file_hash == file_hash)
        return self.db.execute(stmt).scalar_one_or_none()

    def create(self, **kwargs) -> Document:
        doc = Document(**kwargs)
        self.db.add(doc)
        self.db.commit()
        self.db.refresh(doc)
        return doc

    def update_status(self, file_id: uuid.UUID, status: str,
                      error_message: str | None = None) -> None:
        doc = self.db.get(Document, file_id)
        if doc is None:
            return
        doc.parse_status = status
        doc.error_message = error_message
        self.db.commit()

    def delete(self, file_id: uuid.UUID) -> None:
        """应用层级联：先删 chunks，再删 document（无 DB 外键）。"""
        from app.db.models import Chunk
        self.db.query(Chunk).filter(Chunk.document_id == file_id).delete()
        self.db.query(Document).filter(Document.file_id == file_id).delete()
        self.db.commit()