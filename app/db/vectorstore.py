# app/db/vectorstore.py
"""
vectorstore - 向量库抽象与 Chroma 实现。

职责：
    定义 VectorStore Protocol（接口），ChromaVectorStore 是当前实现。
    将来换 pgvector 时，新增 PgVectorStore 实现同一 Protocol，pipeline 不动。

当前使用 ChromaDB PersistentClient（嵌入式，无 Docker）。
collection 初始化时 metadata 指定 hnsw:space=cosine，与 BGE 归一化向量匹配。
"""
import uuid
from pathlib import Path
from typing import Protocol, runtime_checkable

import chromadb

from app.core.config import settings


@runtime_checkable
class VectorStore(Protocol):
    """向量库接口。实现类需提供这些方法，pipeline 只依赖接口。"""

    def add(self, chunk_ids: list[uuid.UUID], texts: list[str],
            embeddings: list[list[float]], metadatas: list[dict]) -> None: ...

    def query(self, embedding: list[float], top_k: int = 10,
              where: dict | None = None) -> list[tuple[str, float]]: ...

    def delete_by_document(self, document_id: uuid.UUID) -> int: ...


class ChromaVectorStore:
    """ChromaDB 嵌入式实现。"""

    def __init__(
        self,
        persist_dir: str | None = None,
        collection_name: str | None = None,
    ):
        self._persist_dir = persist_dir or settings.chroma_dir
        self._collection_name = collection_name or settings.chroma_collection

        Path(self._persist_dir).mkdir(parents=True, exist_ok=True)
        self._client = chromadb.PersistentClient(path=self._persist_dir)
        self._collection = self._client.get_or_create_collection(
            name=self._collection_name,
            metadata={"hnsw:space": "cosine"},   # 余弦距离，与归一化向量匹配
        )

    def reset_collection(self) -> None:
        """
        删除并重建当前的 collection。
        用于在切换 Embedding 模型（如维度变化）时彻底清理。
        """
        try:
            self._client.delete_collection(name=self._collection_name)
        except Exception:
            pass  # 如果不存在就算了
        # 重新创建
        self._collection = self._client.get_or_create_collection(
            name=self._collection_name,
            metadata={"hnsw:space": "cosine"},
        )

    def add(
        self,
        chunk_ids: list[uuid.UUID],
        texts: list[str],
        embeddings: list[list[float]],
        metadatas: list[dict],
    ) -> None:
        """
        写入向量。用 upsert 而非 add，重复 ingest 同一文档时不会报错。
        ids 用 chunk_id 字符串，保证幂等。
        """
        if not chunk_ids:
            return
        self._collection.upsert(
            ids=[str(cid) for cid in chunk_ids],
            documents=texts,
            embeddings=embeddings,
            metadatas=metadatas,
        )

    def query(
        self,
        embedding: list[float],
        top_k: int = 10,
        where: dict | None = None,
    ) -> list[tuple[str, float]]:
        """
        检索。返回 [(chunk_id, cosine_similarity), ...]。
        Chroma 返回的是 distance（1 - cosine_similarity），这里转成相似度。
        """
        results = self._collection.query(
            query_embeddings=[embedding],
            n_results=top_k,
            where=where,
            include=["distances"],
        )
        ids = results.get("ids", [[]])[0]
        distances = results.get("distances", [[]])[0]
        # cosine distance → similarity
        return [(cid, 1.0 - dist) for cid, dist in zip(ids, distances)]

    def delete_by_document(self, document_id: uuid.UUID) -> int:
        """按 document_id 删除该文档所有向量。"""
        existing = self._collection.get(
            where={"document_id": str(document_id)},
            include=[],
        )
        ids = existing.get("ids", [])
        if ids:
            self._collection.delete(ids=ids)
        return len(ids)


def get_vector_store() -> VectorStore:
    """工厂函数。当前返回 Chroma，将来可切换实现。"""
    return ChromaVectorStore()