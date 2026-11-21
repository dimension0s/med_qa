# app/modules/memory/null_store.py
"""
memory/null_store - 空记忆实现，供 pipeline 先跑通。
后续替换为真实长短记忆实现，pipeline 不动。
"""


class NullMemoryStore:
    def get_history_section(self, session_id: str) -> str:
        """返回空历史，第二轮改写跳过。"""
        return ""

    def save_turn(self, session_id: str, question: str, answer: str) -> None:
        """占位：不保存。"""
        return None