# app/modules/search/fusion.py
"""
search/fusion - RRF 融合。

职责：
    合并多个有序列表（向量检索、BM25 检索）的排名，输出融合后的排序。
    RRF 只用排名，不需要对不同检索方法的分数做归一化，适合混合检索。
"""

RRF_K = 60  # 业界标准默认值


def reciprocal_rank_fusion(
    ranked_lists: list[list[tuple[str, float]]],
    k: int = RRF_K,
) -> list[tuple[str, float]]:
    """
    RRF 融合。
    输入：多个 [(id, score), ...] 列表，每个列表内部已按相关性降序。
    输出：[(id, fused_score), ...]，按 fused_score 降序。
    """
    scores: dict[str, float] = {}
    for ranked in ranked_lists:
        for rank, (item_id, _) in enumerate(ranked, start=1):
            scores[item_id] = scores.get(item_id, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda x: x[1], reverse=True)