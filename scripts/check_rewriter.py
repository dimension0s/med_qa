# scripts/check_rewriter.py
"""验证 query 改写：第一轮 LoRA 改写是否生效。"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.modules.query.rewriter import QueryRewriter


def main():
    rw = QueryRewriter(enable_first_round=True, enable_second_round=False)
    tests = [
        "29岁，痔疮漏疮，病史4-5年，用药效果不好",
        "需要吃什么药？",
        "高血压需要注意什么？",
    ]
    for q in tests:
        r = rw.rewrite(q)
        print(f"原始: {r.original}")
        print(f"改写: {r.first_round}")
        print(f"最终: {r.final}  耗时: {r.first_round_time_ms:.1f}ms  status: {r.status.value}")
        print("-" * 50)


if __name__ == "__main__":
    main()