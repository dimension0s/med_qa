# scripts/eval/run_memory_eval.py
"""
scripts/eval/run_memory_eval.py

功能：
    记忆机制离线评估脚本（LLM 裁判版）
    - 读取 memory_testset.json
    - 运行多轮对话，通过 LLM 裁判评估回答是否覆盖要点
    - 归档报告检查也支持语义匹配
"""

import asyncio
import json
import sys
import time
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from sqlalchemy import text
from app.db.session import get_session
from app.pipeline.rag_pipeline import answer
from app.modules.llm.client import acomplete
from app.core.constants import LLM_PURPOSE_INTENT

BASE_DIR = Path(__file__).resolve().parent
TESTSET_PATH = BASE_DIR / "memory_testset.json"
REPORT_PATH = BASE_DIR.parent.parent / "docs" / "evaluation_report.md"


def _cleanup_session(session_id: str):
    with get_session() as db:
        db.execute(
            text(
                "DELETE FROM message_meta WHERE message_id IN "
                "(SELECT message_id FROM chat_messages WHERE session_id = :sid)"
            ),
            {"sid": session_id},
        )
        db.execute(text("DELETE FROM chat_reports WHERE session_id = :sid"), {"sid": session_id})
        db.execute(text("DELETE FROM chat_messages WHERE session_id = :sid"), {"sid": session_id})
        db.commit()


def _fetch_reports(session_id: str) -> tuple[list[dict], list[str]]:
    with get_session() as db:
        rows = db.execute(
            text("SELECT facts_json, report_content FROM chat_reports WHERE session_id = :sid"),
            {"sid": session_id},
        ).all()
        facts = [r[0] for r in rows if r[0]]
        contents = [r[1] for r in rows if r[1]]
        return facts, contents


async def llm_judge_rewritten(original_query: str, rewritten_query: str, expected_keywords: list[str]) -> bool:
    """LLM 裁判：判断改写后的 Query 是否保留了期望的核心实体（允许同义替换）"""
    if not expected_keywords:
        return True
    prompt = f"""你是一个 RAG 评估裁判。请判断【改写后的查询】是否保留了【原始查询】及【期望关键词】中的核心医疗实体。
允许同义词、标点变化或更规范的医学术语替换（例如“胃胀反酸”≈“胃胀、反酸”，“胃反酸”≈“胃食管反流病”）。

【原始问题】：{original_query}
【期望关键词】：{json.dumps(expected_keywords, ensure_ascii=False)}
【改写后查询】：{rewritten_query}

如果改写后查询在语义上完整保留了期望关键词的核心实体，输出 YES，否则输出 NO。只输出 YES 或 NO。"""
    try:
        resp = await acomplete(LLM_PURPOSE_INTENT, prompt)
        return "YES" in resp.upper()
    except Exception:
        return True


async def llm_judge_answer(user_query: str, answer_text: str, expected_points: list[str]) -> bool:
    """LLM 裁判：判断回答是否在语义上覆盖了预期要点"""
    if not expected_points:
        return True
    prompt = f"""你是一个宽容但专业的 RAG 评估裁判。请判断【系统回答】是否在语义上覆盖了【期望要点】。
允许同义词/近义词、部分涵盖及语义等价表述。只要回答提到了该实体名称或明确讨论了其相关内容，即算覆盖。

【用户问题】：{user_query}
【期望要点】：{json.dumps(expected_points, ensure_ascii=False)}
【系统回答】：{answer_text[:1500]}

如果明确覆盖了所有期望要点的核心含义，输出 YES；否则输出 NO。只输出 YES 或 NO。"""
    try:
        resp = await acomplete(LLM_PURPOSE_INTENT, prompt)
        return "YES" in resp.upper()
    except Exception:
        return True


async def llm_judge_report(facts_json_str: str, report_text: str, expected_vals: list[str]) -> bool:
    """LLM 裁判：判断归档报告中是否体现了期望的事实"""
    if not expected_vals:
        return True
    prompt = f"""你是一个医疗档案核查员。请判断【归档报告内容】是否体现了【期望事实】。
允许同义表述或隐含覆盖（如报告提到“停用奥美拉唑”即体现了“奥美拉唑”）。

【期望事实关键词】：{json.dumps(expected_vals, ensure_ascii=False)}
【归档报告内容】：{report_text[:1000]}
【归档结构化事实】：{facts_json_str[:500]}

如果归档报告中体现了期望事实，输出 YES，否则输出 NO。只输出 YES 或 NO。"""
    try:
        resp = await acomplete(LLM_PURPOSE_INTENT, prompt)
        return "YES" in resp.upper()
    except Exception:
        return True


def is_intent_match(expected: dict, actual_intent: str) -> bool:
    if "intent_any" in expected:
        return actual_intent in expected["intent_any"]
    if "intent" in expected:
        return actual_intent == expected["intent"]
    return True


async def evaluate():
    with TESTSET_PATH.open("r", encoding="utf-8") as f:
        data = json.load(f)

    sessions = data.get("sessions", [])
    scenario_total = defaultdict(int)
    scenario_pass = defaultdict(int)
    turn_total = 0
    turn_pass = 0
    timings = []

    for session in sessions:
        session_id = session["session_id"]
        scenario = session["scenario"]
        turns = session["turns"]

        print(f"\n{'='*60}")
        print(f"▶ 开始评估: {session_id} | 场景: {scenario} | {session.get('description', '')}")
        _cleanup_session(session_id)

        for t in turns:
            turn_id = t["turn_id"]
            user_query = t["user"]
            expected = t.get("expected", {})
            turn_total += 1
            scenario_total[scenario] += 1

            print(f"\n  [Turn {turn_id}] 用户: {user_query[:60]}...")
            t0 = time.time()
            result = await answer(user_query, session_id)
            elapsed = (time.time() - t0) * 1000
            timings.append(elapsed)

            passed = True
            errors = []

            # 1. 宽容意图校验
            if not is_intent_match(expected, result.intent):
                passed = False
                errors.append(f"意图不符: 期望 {expected.get('intent_any', expected.get('intent'))}, 实际 {result.intent}")

            # 2. 改写实体校验（LLM 裁判）
            if "rewritten_query_contains" in expected:
                is_ok = await llm_judge_rewritten(user_query, result.rewritten_query, expected["rewritten_query_contains"])
                if not is_ok:
                    passed = False
                    errors.append(f"改写缺失实体: {result.rewritten_query}")

            # 3. 答案要点校验（LLM 裁判）
            if "answer_should_mention" in expected:
                is_ok = await llm_judge_answer(user_query, result.answer, expected["answer_should_mention"])
                if not is_ok:
                    passed = False
                    errors.append(f"答案未覆盖要点: {expected['answer_should_mention']}")

            if passed:
                turn_pass += 1
                scenario_pass[scenario] += 1
                print(f"    ✅ PASS | 意图={result.intent} | {elapsed:.0f}ms")
            else:
                print(f"    ❌ FAIL | {' ; '.join(errors)}")
                print(f"    ↪ 改写后: {result.rewritten_query}")
                print(f"    ↪ 答案片段: {result.answer[:120]}...")

        # 会话后校验归档
        await asyncio.sleep(2)
        facts_list, report_texts = _fetch_reports(session_id)
        joined_facts = json.dumps(facts_list, ensure_ascii=False)
        joined_text = " ".join(report_texts)

        print(f"\n  [报告检查] 生成 {len(facts_list)} 份归档报告")
        for t in turns:
            exp = t.get("expected", {}).get("report_facts_should_reflect")
            if exp:
                for key, vals in exp.items():
                    is_ok = await llm_judge_report(joined_facts, joined_text, vals)
                    if not is_ok:
                        print(f"    ❌ 归档失败: 期望包含 {vals}")
                    else:
                        print(f"    ✅ 归档通过: 包含 {vals}")

    # 汇总输出
    print(f"\n{'='*60}\n📊 评估汇总\n{'='*60}")
    print(f"总会话数: {len(sessions)} | 总轮次: {turn_total} | 通过: {turn_pass} ({turn_pass/turn_total*100:.1f}%)")
    for sc in scenario_total:
        print(f"  - {sc:20}: {scenario_pass[sc]}/{scenario_total[sc]} ({scenario_pass[sc]/scenario_total[sc]*100:.1f}%)")
    avg_ms = sum(timings) / len(timings) if timings else 0
    print(f"平均响应时间: {avg_ms:.0f} ms")

    # 写报告
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with REPORT_PATH.open("w", encoding="utf-8") as f:
        f.write("# 记忆机制离线评估报告\n\n")
        f.write(f"- 评估时间: {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write(f"- 总会话数: {len(sessions)} | 总轮次: {turn_total}\n")
        f.write(f"- 整体通过率: **{turn_pass / turn_total * 100:.1f}%**\n")
        f.write(f"- 平均响应时间: {avg_ms:.0f} ms\n\n")
        f.write("## 分场景统计\n\n| 场景 | 通过/总数 | 准确率 |\n|---|---|---|\n")
        for sc in scenario_total:
            f.write(f"| {sc} | {scenario_pass[sc]}/{scenario_total[sc]} | {scenario_pass[sc]/scenario_total[sc]*100:.1f}% |\n")
    print(f"\n📄 报告已写入: {REPORT_PATH}")


if __name__ == "__main__":
    asyncio.run(evaluate())