# app/modules/search/reranker.py
"""
search/reranker - Cross-Encoder 重排。

职责：
    对 RRF 融合后的候选 chunk，用 bge-reranker-base 重新打分排序。
    重排只对少量候选（如 20 条）做，开销可控。
"""
from functools import lru_cache

from app.core.config import settings


@lru_cache(maxsize=1)
def _get_reranker():
    from FlagEmbedding import FlagReranker
    return FlagReranker(settings.reranker_model_dir, use_fp16=True)


def rerank(
    query: str,
    candidates: list[tuple[str, str]],
    top_k: int = 5,
    score_threshold: float = 0.5,
) -> list[tuple[str, float]]:
    """
    重排。
    输入：candidates = [(chunk_id, content), ...]
    输出：[(chunk_id, rerank_score), ...]，按分数降序，低于阈值的不返回。
    """
    if not candidates:
        return []
    reranker = _get_reranker()
    pairs = [(query, content) for _, content in candidates]
    scores = reranker.compute_score(pairs, normalize=True)
    ranked = sorted(zip([cid for cid, _ in candidates], scores), key=lambda x: x[1], reverse=True)
    filtered = [(cid, float(s)) for cid, s in ranked if float(s) >= score_threshold]
    return filtered[:top_k]