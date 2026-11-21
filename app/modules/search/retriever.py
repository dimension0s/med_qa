# app/modules/search/retriever.py
"""
search/retriever - 混合检索。

链路：
    向量检索（Chroma） + BM25 关键词检索
      → RRF 融合
      → 回表取 content
      → bge-reranker-base 重排
      → 返回 top_k
"""
import uuid

from app.db.repositories.chunk_repo import ChunkRepository
from app.db.session import get_session
from app.db.vectorstore import get_vector_store
from app.modules.embedding.embedder import encode_one
from app.modules.search.bm25_index import get_bm25_index
from app.modules.search.fusion import reciprocal_rank_fusion
from app.modules.search.reranker import rerank


def retrieve(query: str, top_k: int = 5, candidate_k: int = 20) -> list[dict]:
    """
    混合检索 + 重排。
    返回 [{"chunk_id", "score"}, ...]，按重排分数降序。
    """
    # 1. 向量检索
    qv = encode_one(query)
    vector_hits = get_vector_store().query(qv, top_k=candidate_k)
    vector_ranked = [(cid, sim) for cid, sim in vector_hits]

    # 2. BM25 检索
    bm25_hits = get_bm25_index().search(query, top_k=candidate_k)
    bm25_ranked = [(str(cid), score) for cid, score in bm25_hits]

    # 3. RRF 融合
    fused = reciprocal_rank_fusion([vector_ranked, bm25_ranked])
    fused_ids = [cid for cid, _ in fused[:candidate_k]]

    # 4. 回表取 content
    with get_session() as db:
        chunks = ChunkRepository(db).get_by_ids([uuid.UUID(cid) for cid in fused_ids])
    by_id = {str(c.chunk_id): c for c in chunks}
    candidates = [(cid, by_id[cid].content) for cid in fused_ids if cid in by_id]

    # 5. 重排
    reranked = rerank(query, candidates, top_k=top_k)
    return [{"chunk_id": cid, "score": score} for cid, score in reranked]