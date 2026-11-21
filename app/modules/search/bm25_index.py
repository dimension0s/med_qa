# app/modules/search/bm25_index.py
"""
search/bm25_index - BM25 关键词检索索引。

职责：
    从 chunks 表加载所有 content，用 jieba 分词后构建 BM25Okapi 索引。
    提供 search(query, top_k) -> [(chunk_id, score), ...]。
    懒加载：首次调用才构建索引，避免 import 时扫全表。

注意：
    - 中文必须先用 jieba 分词，rank_bm25 默认按空格切词对中文无效；
    - 索引在内存中，chunks 表新增后需要调用 rebuild() 重建（当前 ingest 完成后不自动重建，
      后续可以在 ingest_pipeline 末尾加 rebuild，或定时重建）。
"""
import uuid
from functools import lru_cache

import jieba
from rank_bm25 import BM25Okapi

from app.db.models import Chunk
from app.db.session import get_session


class BM25Index:
    def __init__(self):
        self._chunk_ids: list[uuid.UUID] = []
        self._bm25: BM25Okapi | None = None

    def _tokenize(self, text: str) -> list[str]:
        return list(jieba.cut(text))

    def build(self) -> None:
        """从 PG 加载所有 chunk，构建 BM25 索引。"""
        with get_session() as db:
            chunks = db.query(Chunk.chunk_id, Chunk.content).all()

        self._chunk_ids = [c.chunk_id for c in chunks]
        tokenized = [self._tokenize(c.content) for c in chunks]
        self._bm25 = BM25Okapi(tokenized) if tokenized else None

    def search(self, query: str, top_k: int = 20) -> list[tuple[uuid.UUID, float]]:
        """返回 [(chunk_id, bm25_score), ...]，按分数降序。"""
        if self._bm25 is None:
            self.build()
        if not self._bm25 or not self._chunk_ids:
            return []

        tokens = self._tokenize(query)
        scores = self._bm25.get_scores(tokens)
        # 取 top_k
        ranked = sorted(enumerate(scores), key=lambda x: x[1], reverse=True)[:top_k]
        return [(self._chunk_ids[i], float(s)) for i, s in ranked if s > 0]


@lru_cache(maxsize=1)
def get_bm25_index() -> BM25Index:
    return BM25Index()