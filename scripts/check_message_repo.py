# scripts/check_message_repo.py
"""验证 chat_messages 表的写入和查询。"""
import sys
import uuid
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.db.repositories.message_repo import MessageRepository
from app.db.session import get_session


def main():
    session_id = f"test_{uuid.uuid4().hex[:8]}"
    with get_session() as db:
        repo = MessageRepository(db)
        # 写三轮问答
        repo.create_turn(session_id, "什么是半衰期", "半衰期是血浆药物浓度下降一半所需时间")
        repo.create_turn(session_id, "高血压注意什么", "低盐饮食、规律运动、按时服药")
        repo.create_turn(session_id, "谢谢", "不客气")

    with get_session() as db:
        repo = MessageRepository(db)
        msgs = repo.list_by_session(session_id)
        print(f"会话 {session_id} 共 {len(msgs)} 条消息：")
        for m in msgs:
            print(f"  [{m.role:9}] {m.content[:30]}")

        recent = repo.get_recent(session_id, limit=4)
        print(f"\n最近 4 条（升序）：")
        for m in recent:
            print(f"  [{m.role:9}] {m.content[:30]}")

        count = repo.count_by_session(session_id)
        print(f"\ncount = {count}")

        # 清理
        repo.delete_by_session(session_id)
        print("测试数据已清理")


if __name__ == "__main__":
    main()