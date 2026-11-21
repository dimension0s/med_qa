# scripts/check_rag.py
"""验证 RAG 问答链路：改写 → 意图 → 检索 → prompt → 生成。"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.pipeline.rag_pipeline import answer
from app.modules.search.bm25_index import get_bm25_index
from app.modules.search.reranker import _get_reranker

# 预热：避免第一次查询时冷启动
get_bm25_index().build()
_get_reranker()

def main():
    tests = [
        "什么是药物的半衰期",
        "高血压患者日常需要注意什么",
        "你好，谢谢你",
    ]
    for q in tests:
        print("=" * 60)
        print(f"问题: {q}")
        r = answer(q)
        print(f"改写: {r.rewritten_query}")
        print(f"意图: {r.intent}")
        print(f"引用: {len(r.citations)} 条")
        print(f"答案: {r.answer[:200]}")
        print(f"耗时: 改写 {r.rewrite_ms:.0f}ms, 意图 {r.intent_ms:.0f}ms, 检索 {r.retrieve_ms:.0f}ms")
    print("=" * 60)


if __name__ == "__main__":
    main()