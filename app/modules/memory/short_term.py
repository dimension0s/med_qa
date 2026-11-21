# app/modules/memory/short_term.py
"""
memory/short_term - 短期记忆。

职责：
    取某会话最近 N 轮对话，assistant 内容截断，拼成文本供第二轮改写使用。
    用户问题完整保留，只截断 assistant 答案（答案开头通常是核心结论）。
"""
from app.db.models import ChatMessage

_SHORT_TERM_TURNS = 3       # 短期记忆保留的轮数
_ASSISTANT_TRUNCATE = 300   # assistant 内容截断长度


def build_short_term(messages: list[ChatMessage], turns: int = _SHORT_TERM_TURNS) -> str:
    """
    从消息列表（按时间升序）中取最近 turns 轮，拼成文本。
    一轮 = user + assistant 两条。assistant 内容截断到 _ASSISTANT_TRUNCATE 字符。
    """
    # 按 role 配对成轮次：找最近的 assistant，向前找对应的 user
    turns_data: list[tuple[str, str]] = []
    i = len(messages) - 1
    while i >= 0 and len(turns_data) < turns:
        if messages[i].role == "assistant":
            answer = messages[i].content
            if len(answer) > _ASSISTANT_TRUNCATE:
                answer = answer[:_ASSISTANT_TRUNCATE] + "...(已截断)"
            # 向前找最近的 user
            question = ""
            j = i - 1
            while j >= 0:
                if messages[j].role == "user":
                    question = messages[j].content
                    break
                j -= 1
            turns_data.append((question, answer))
            i = j - 1
        else:
            i -= 1

    if not turns_data:
        return ""

    # 反转回升序（从早到晚）
    turns_data.reverse()
    lines = []
    for q, a in turns_data:
        lines.append(f"用户：{q}\n助手：{a}")
    return "\n\n".join(lines)