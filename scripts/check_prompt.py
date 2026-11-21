# scripts/check_prompt.py
"""验证 10 个意图模板都能渲染。"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.constants import ALL_INTENTS, NO_CONTEXT_INTENTS
from app.modules.prompt.registry import render


def main():
    for intent in sorted(ALL_INTENTS):
        ctx = "" if intent in NO_CONTEXT_INTENTS else "【参考资料】高血压的诊断标准……"
        out = render(intent, "测试问题", ctx)
        assert "{{" not in out and "}}" not in out, f"{intent} 渲染后仍有未替换占位符"
        print(f"[✓] {intent:12} 渲染 {len(out)} 字符")
    print("\n全部模板渲染通过")


if __name__ == "__main__":
    main()