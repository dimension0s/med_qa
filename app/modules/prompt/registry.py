# app/modules/prompt/registry.py
"""
prompt/registry - Prompt 模板注册与渲染。

职责：
    按意图加载对应的 jinja 模板，渲染 query 和 context_text。
    chitchat 不需要 context，渲染时不传该变量。
    非法意图 fallback 到 default。
"""
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from app.core.constants import ALL_INTENTS, INTENT_CHITCHAT, INTENT_DEFAULT, NO_CONTEXT_INTENTS

TEMPLATE_DIR = Path(__file__).parent / "templates"

_env = Environment(
    loader=FileSystemLoader(TEMPLATE_DIR),
    undefined=StrictUndefined,   # 占位符缺失直接报错，早暴露
    trim_blocks=True,
    lstrip_blocks=True,
    autoescape=False,
)


def render(intent: str, query: str, context_text: str = "") -> str:
    """
    按意图渲染 prompt。
    - 非法意图 fallback 到 default；
    - chitchat 等 NO_CONTEXT_INTENTS 不传 context_text，避免模板缺变量报错。
    """
    if intent not in ALL_INTENTS:
        intent = INTENT_DEFAULT

    template = _env.get_template(f"{intent}.jinja")

    if intent in NO_CONTEXT_INTENTS:
        return template.render(query=query)
    return template.render(query=query, context_text=context_text)