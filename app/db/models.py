"""
app/db/models.py

功能：
    定义 PostgreSQL 中 documents 和 chunks 两张表的 SQLAlchemy ORM 模型。
    - models.py 只描述“表长什么样”（字段、类型、约束、索引），不负责连接数据库，也不负责读写数据。
    - 连接管理见 app/db/session.py；增删改查封装见 app/db/repositories/。
    - 实际建表以 app/db/ddl.sql 为准（DDL 包含触发器、全文检索索引等 ORM 无法完整表达的对象）。

注意：
    - 不使用数据库外键，chunks.document_id 与 documents.file_id 为逻辑关联，级联删除由应用层 repository 负责。
    - chunk_type 使用 VARCHAR 而非 ENUM，未知类型一律按 text 处理，保证表格识别模块未完成时链路不受影响。
    - updated_time 由 PostgreSQL 触发器 set_updated_time() 自动维护，见 ddl.sql。
"""
import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger, DateTime, Index, Integer, String, Text, UniqueConstraint, text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Document(Base):
    __tablename__ = "documents"

    file_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_size: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default="0")
    file_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    page_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    parse_status: Mapped[str] = mapped_column(String(32), nullable=False, server_default="pending")
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    meta: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    upload_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    updated_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    __table_args__ = (
        UniqueConstraint("file_hash", name="uq_documents_file_hash"),
        Index("idx_documents_parse_status", "parse_status"),
        Index("idx_documents_upload_time", text("upload_time DESC")),
        Index("idx_documents_meta", "meta", postgresql_using="gin"),
    )


class Chunk(Base):
    __tablename__ = "chunks"

    chunk_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    document_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    chunk_type: Mapped[str] = mapped_column(String(32), nullable=False, server_default="text")
    content: Mapped[str] = mapped_column(Text, nullable=False)
    token_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    status: Mapped[str] = mapped_column(String(32), nullable=False, server_default="pending")
    meta: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    created_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    updated_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    __table_args__ = (
        UniqueConstraint("document_id", "chunk_index", name="uq_chunks_doc_index"),
        Index("idx_chunks_document_id", "document_id"),
        Index("idx_chunks_status", "status"),
        Index("idx_chunks_type", "chunk_type"),
        Index("idx_chunks_meta", "meta", postgresql_using="gin"),
        Index(
            "idx_chunks_content_fts",
            text("to_tsvector('simple', content)"),
            postgresql_using="gin",
        ),
    )