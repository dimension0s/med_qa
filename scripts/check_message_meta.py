# scripts/check_message_meta.py
"""验证 message_meta 表的 upsert 和查询。"""
import sys
import uuid
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.db.repositories.message_meta_repo import MessageMetaRepository
from app.db.repositories.message_repo import MessageRepository
from app.db.session import get_session


def main():
    session_id = f"test_meta_{uuid.uuid4().hex[:8]}"
    with get_session() as db:
        msg_repo = MessageRepository(db)
        meta_repo = MessageMetaRepository(db)

        user_msg, asst_msg = msg_repo.create_turn(session_id, "什么是半衰期", "半衰期是血浆药物浓度下降一半所需时间")
        # 给 assistant 写一条 meta
        meta_repo.upsert(
            asst_msg.message_id,
            semantic_compression="用户询问半衰期定义，助手解释了血浆药物浓度下降一半所需时间。",
            meta={"rewritten_query": "药物半衰期的定义", "chunk_ids": ["abc", "def"]},
        )

        # 读回来
        loaded = meta_repo.get(asst_msg.message_id)
        print(f"compression: {loaded.semantic_compression}")
        print(f"meta: {loaded.meta}")
        print(f"structured: {loaded.structured_content}")

        # upsert 更新
        meta_repo.upsert(asst_msg.message_id, structured_content={"diseases": ["高血压"]})
        loaded2 = meta_repo.get(asst_msg.message_id)
        print(f"structured after update: {loaded2.structured_content}")

        # 清理
        meta_repo.delete(asst_msg.message_id)
        msg_repo.delete_by_session(session_id)
        print("测试数据已清理")


if __name__ == "__main__":
    main()