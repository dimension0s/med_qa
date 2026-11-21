# app/db/repositories/image_repo.py
"""
image_repo - document_images 表的数据访问层。

职责：
    封装 document_images 表的增删查，供 ingest_images、chat 等模块调用。
    不自行 commit，事务边界由调用方控制。
    不使用数据库外键，document_id 与 documents.file_id 为逻辑关联。

设计约定：
    - 图片二进制不存 PG，存磁盘；表里只存 file_path。
    - caption 初始为 NULL，后续由 LLM/人工校正回填。
    - context_text 存图片上下文（前后页截取），用于后续 caption 生成和检索。
"""
import uuid
from typing import Iterable, Sequence

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db.models import DocumentImage


class ImageRepository:
    """document_images 表的数据访问层。"""

    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, image_id: uuid.UUID) -> DocumentImage | None:
        return self.db.get(DocumentImage, image_id)

    def list_by_document(self, document_id: uuid.UUID) -> list[DocumentImage]:
        stmt = (
            select(DocumentImage)
            .where(DocumentImage.document_id == document_id)
            .order_by(DocumentImage.page_no.asc(), DocumentImage.created_time.asc())
        )
        return list(self.db.execute(stmt).scalars().all())

    def bulk_create(self, document_id, images):
        mappings = []
        for img in images:
            m = {
                "document_id": document_id,
                "page_no": img["page_no"],
                "file_path": img["file_path"],
                "width": img.get("width", 0),
                "height": img.get("height", 0),
                "caption": img.get("caption"),
                "context_text": img.get("context_text"),
                "meta": img.get("meta", {}),
            }
            if img.get("image_id"):
                m["image_id"] = img["image_id"]
            mappings.append(m)
        if not mappings:
            return 0
        self.db.bulk_insert_mappings(DocumentImage, mappings)
        return len(mappings)

    def delete_by_document(self, document_id: uuid.UUID) -> int:
        """删除某文档下所有图片记录。返回删除条数。磁盘文件由调用方另行清理。"""
        stmt = delete(DocumentImage).where(DocumentImage.document_id == document_id)
        return self.db.execute(stmt).rowcount