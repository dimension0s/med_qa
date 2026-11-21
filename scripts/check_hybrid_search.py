# scripts/check_hybrid_search.py
"""验证混合检索：向量 + BM25 + RRF + 重排。"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.modules.search.bm25_index import get_bm25_index
from app.modules.search.retriever import retrieve


def main():
    # 首次构建 BM25 索引
    print("构建 BM25 索引...")
    get_bm25_index().build()
    print("完成\n")

    for q in ["什么是药物的半衰期", "高血压一线治疗药物"]:
        print(f"查询: {q}")
        hits = retrieve(q, top_k=3)
        for h in hits:
            print(f"  [{h['score']:.4f}] {h['chunk_id'][:8]}...")
        print()


if __name__ == "__main__":
    main()