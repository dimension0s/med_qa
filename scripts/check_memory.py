# scripts/check_memory.py
"""验证多轮记忆：连续 4 轮对话，看第 4 轮改写是否结合历史。"""
import asyncio
import sys
import uuid
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.pipeline.rag_pipeline import answer


async def main():
    session_id = f"mem_{uuid.uuid4().hex[:8]}"
    questions = [
        "高血压患者日常需要注意什么",
        "那吃什么药比较好",
        "这种药有什么副作用",
        "需要长期吃吗",
    ]
    for i, q in enumerate(questions, start=1):
        r = await answer(q, session_id)
        print(f"[第{i}轮] 原始: {q}")
        print(f"        改写: {r.rewritten_query}")
        print(f"        意图: {r.intent}")
        print("-" * 50)


if __name__ == "__main__":
    asyncio.run(main())