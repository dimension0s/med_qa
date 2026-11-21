# scripts/check_intent.py
"""验证意图识别：多类 query → 意图名。"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.modules.intent.detector import detect_intent


def main():
    tests = [
        ("胸痛伴冷汗，呼吸困难，快不行了", "emergency"),
        ("最近总是头晕，可能是什么原因", "symptom"),
        ("2型糖尿病的一线治疗方案是什么", "treatment"),
        ("二甲双胍一天吃几次，有什么副作用", "medication"),
        ("帮我看看这张化验单，白细胞偏高", "test"),
        ("什么是药物的半衰期", "knowledge"),
        ("如何预防高血压", "prevention"),
        ("我这种情况应该挂什么科", "referral"),
        ("你好，谢谢你", "chitchat"),
        ("今天天气怎么样", "default"),
    ]
    correct = 0
    for q, expected in tests:
        got = detect_intent(q)
        ok = got == expected
        correct += ok
        print(f"[{'✓' if ok else '✗'}] {q[:30]:30} 期望={expected:10} 实际={got}")
    print(f"\n准确率: {correct}/{len(tests)} = {correct/len(tests):.0%}")


if __name__ == "__main__":
    main()