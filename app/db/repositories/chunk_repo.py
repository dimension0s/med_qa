"""
app/db/repositories/chunk_repo.py

功能：
    封装对 chunks 表的读写操作，供 ingest_pipeline、search、chat 等模块调用。
    - 业务层只调方法名，不直接写 SQLAlchemy 查询；
    - 所有 chunk 相关查询集中在此，改查询只改一处；
    - 删除文档时的级联清理（删 chunks）也在这里，避免调用方漏删。

职责边界：
    - 本文件不建表、不执行 DDL。chunks 表结构以 app/db/ddl.sql 为准。
    - 本文件不自行 commit。事务边界由调用方控制（通常用 session.py 的 get_session）。
    - 不使用数据库外键，document_id 与 documents.file_id 为逻辑关联。

设计约定：
    - 批量插入用 bulk_insert_mappings，比逐条 add 快；
    - 重建 chunk（重新切块）时，先 delete_by_document 再 bulk_create，在调用方事务内完成；
    - status 只管 embedding 状态（pending/embedded/failed），不承载表格解析状态；
      表格解析失败标记在 meta.table_parse_failed，不影响 status；
    - chunk_type 不做封闭白名单校验，未知类型按 text 处理。

典型调用方：
    - ingest_pipeline：bulk_create 写入切块结果，mark_embedded 更新向量化状态
    - search/retriever：get_by_ids 按检索命中的 chunk_id 回表取 content 和 meta
    - document_repo.delete：调用 delete_by_document 级联清理

使用示例：
    from app.db.session import get_session
    from app.db.repositories.chunk_repo import ChunkRepository

    with get_session() as db:
        repo = ChunkRepository(db)
        repo.bulk_create(document_id, chunks_data)
        repo.mark_embedded([chunk_id1, chunk_id2])
"""
import uuid
from typing import Iterable, Sequence

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.db.models import Chunk


class ChunkRepository:
    """chunks 表的数据访问层。所有方法不自行 commit，由调用方的事务控制。"""

    def __init__(self, db: Session):
        self.db = db

    # ------------------------------------------------------------
    # 查询
    # ------------------------------------------------------------
    def get_by_id(self, chunk_id: uuid.UUID) -> Chunk | None:
        """按 chunk_id 查单条。检索命中后回表取 content/meta 时用。"""
        return self.db.get(Chunk, chunk_id)

    def get_by_ids(self, chunk_ids: Sequence[uuid.UUID]) -> list[Chunk]:
        """
        按一批 chunk_id 查。向量检索返回 id 列表后一次性回表，避免 N+1。
        返回顺序不保证与传入顺序一致，调用方如需保持顺序请自行按 id 重排。
        """
        if not chunk_ids:
            return []
        stmt = select(Chunk).where(Chunk.chunk_id.in_(chunk_ids))
        return list(self.db.execute(stmt).scalars().all())

    def list_by_document(
        self, document_id: uuid.UUID, order_by_index: bool = True
    ) -> list[Chunk]:
        """
        查某文档下所有 chunk。order_by_index=True 时按 chunk_index 升序，
        用于还原原文顺序、做相邻 chunk 扩展。
        """
        stmt = select(Chunk).where(Chunk.document_id == document_id)
        if order_by_index:
            stmt = stmt.order_by(Chunk.chunk_index.asc())
        return list(self.db.execute(stmt).scalars().all())

    # ------------------------------------------------------------
    # 写入
    # ------------------------------------------------------------
    def bulk_create(self, document_id: uuid.UUID, chunks: Iterable[dict]) -> int:
        """
        批量插入 chunk。chunks 每项是 dict，至少包含 chunk_index、content；
        可选 chunk_type、token_count、meta、status。

        document_id 由参数统一注入，调用方不需要在每个 dict 里重复写，
        避免"某个 chunk 的 document_id 写错"导致数据挂到别的文档下。

        返回插入条数。不 commit，由调用方事务控制。
        """
        mappings = [
            {
                "document_id": document_id,
                "chunk_index": c["chunk_index"],
                "content": c["content"],
                "chunk_type": c.get("chunk_type", "text"),
                "token_count": c.get("token_count", 0),
                "status": c.get("status", "pending"),
                "meta": c.get("meta", {}),
            }
            for c in chunks
        ]
        if not mappings:
            return 0
        self.db.bulk_insert_mappings(Chunk, mappings)
        return len(mappings)

    def mark_embedded(self, chunk_ids: Sequence[uuid.UUID]) -> int:
        """
        把一批 chunk 的 status 置为 embedded。向量写入成功后在调用方事务内调用。
        返回受影响行数。
        """
        if not chunk_ids:
            return 0
        stmt = update(Chunk).where(Chunk.chunk_id.in_(chunk_ids)).values(status="embedded")
        return self.db.execute(stmt).rowcount

    def mark_failed(self, chunk_ids: Sequence[uuid.UUID]) -> int:
        """把一批 chunk 的 status 置为 failed。embedding 失败时调用，供补偿任务重试。"""
        if not chunk_ids:
            return 0
        stmt = update(Chunk).where(Chunk.chunk_id.in_(chunk_ids)).values(status="failed")
        return self.db.execute(stmt).rowcount

    # ------------------------------------------------------------
    # 删除
    # ------------------------------------------------------------
    def delete_by_document(self, document_id: uuid.UUID) -> int:
        """
        删除某文档下所有 chunk。document_repo.delete 级联清理时调用。
        返回删除条数。注意：向量库中的对应向量需由调用方另行删除，本方法不管。
        """
        stmt = delete(Chunk).where(Chunk.document_id == document_id)
        return self.db.execute(stmt).rowcount

    def delete_by_id(self, chunk_id: uuid.UUID) -> bool:
        """删除单条 chunk。返回是否删除成功。"""
        stmt = delete(Chunk).where(Chunk.chunk_id == chunk_id)
        return self.db.execute(stmt).rowcount > 0