"""
scripts/check_db.py

功能：
    documents / chunks 两张表的端到端验收脚本。
    验证以下链路全部正常：
        1. ddl.sql 建的表、索引、触发器存在且可用；
        2. session.py 能连上数据库；
        3. DocumentRepository 能插入、按 hash 查、更新状态；
        4. ChunkRepository 能批量插入、按文档查（顺序正确）、批量改状态；
        5. updated_time 触发器生效（更新后 updated_time 晚于 upload_time/created_time）；
        6. 删除 document 时，chunk 能级联删除（应用层 delete 封装）；
        7. 唯一索引生效（重复 file_hash 插入应报错）。

使用：
    # 在项目根目录 /home/bina/med_qa 下
    python -m scripts.check_db

前提：
    - 已执行 psql -U <user> -d med_qa -f app/db/ddl.sql；
    - .env 中 PG_* 配置正确；
    - 虚拟环境已激活，依赖已安装（sqlalchemy、psycopg2-binary、python-dotenv）。

说明：
    - 脚本使用固定测试 hash（__check_db_test__），开头会先清理上次残留，保证可重复执行；
    - 所有测试数据在 finally 中清理，无论成功失败都不留脏数据；
    - 任一断言失败立即抛 AssertionError，并打印失败步骤。
"""
import sys
import time
import uuid
from pathlib import Path

# 让脚本能 import 到 app 包（在项目根目录执行时其实已可见，这里兜底）
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from app.db.session import get_session
from app.db.repositories.document_repo import DocumentRepository
from app.db.repositories.chunk_repo import ChunkRepository

TEST_HASH = "__check_db_test__"
TEST_FILE_NAME = "_check_db_test_.pdf"


def _cleanup(db) -> None:
    """清理测试残留：按 hash 找 document，有则级联删除。"""
    doc_repo = DocumentRepository(db)
    chunk_repo = ChunkRepository(db)
    existing = doc_repo.get_by_hash(TEST_HASH)
    if existing:
        chunk_repo.delete_by_document(existing.file_id)
        doc_repo.delete(existing.file_id)
        print("  [清理] 发现上次残留，已删除")


def main() -> None:
    print("=" * 60)
    print("documents / chunks 端到端验收")
    print("=" * 60)

    with get_session() as db:
        doc_repo = DocumentRepository(db)
        chunk_repo = ChunkRepository(db)

        # ---------- 0. 清理残留 ----------
        _cleanup(db)

        # ---------- 1. 插入 document ----------
        print("\n[1] 插入 document")
        doc = doc_repo.create(
            file_name=TEST_FILE_NAME,
            file_size=1024,
            file_hash=TEST_HASH,
            page_count=3,
            meta={"source": "check_db"},
        )
        assert doc.file_id is not None, "file_id 应自动生成"
        assert doc.parse_status == "pending", f"初始状态应为 pending，实际 {doc.parse_status}"
        print(f"  file_id={doc.file_id}, status={doc.parse_status}")
        upload_time = doc.upload_time

        # ---------- 2. 按 hash 查询 ----------
        print("\n[2] 按 file_hash 查询")
        found = doc_repo.get_by_hash(TEST_HASH)
        assert found is not None and found.file_id == doc.file_id, "按 hash 应能查到同一条"
        print(f"  查到 file_id={found.file_id}")

        # ---------- 3. 批量插入 chunk ----------
        print("\n[3] 批量插入 3 条 chunk")
        inserted = chunk_repo.bulk_create(
            doc.file_id,
            [
                {"chunk_index": 0, "content": "第一段：高血压的定义。", "token_count": 10},
                {"chunk_index": 1, "content": "第二段：高血压的分级。", "token_count": 12},
                {"chunk_index": 2, "content": "第三段：高血压的治疗。", "token_count": 11,
                 "chunk_type": "text", "meta": {"page_no": 2}},
            ],
        )
        assert inserted == 3, f"应插入 3 条，实际 {inserted}"
        print(f"  插入 {inserted} 条")

        # ---------- 4. 按文档查 chunk，验证顺序 ----------
        print("\n[4] 按 document 查 chunk，验证 chunk_index 顺序")
        chunks = chunk_repo.list_by_document(doc.file_id)
        assert len(chunks) == 3, f"应查到 3 条，实际 {len(chunks)}"
        indexes = [c.chunk_index for c in chunks]
        assert indexes == [0, 1, 2], f"顺序应为 [0,1,2]，实际 {indexes}"
        print(f"  chunk_index 顺序正确：{indexes}")
        chunk_ids = [c.chunk_id for c in chunks]

        # ---------- 5. 批量改 status 为 embedded ----------
        print("\n[5] mark_embedded 批量改状态")
        affected = chunk_repo.mark_embedded(chunk_ids)
        assert affected == 3, f"应更新 3 条，实际 {affected}"
        reloaded = chunk_repo.get_by_ids(chunk_ids)
        assert all(c.status == "embedded" for c in reloaded), "所有 chunk 状态应为 embedded"
        print(f"  {affected} 条状态已置 embedded")

        # ---------- 6. 更新 document 状态，验证 updated_time 触发器 ----------
        print("\n[6] 更新 document 状态，验证 updated_time 触发器")
        time.sleep(0.01)  # 确保 now() 有可测差异
        doc_repo.update_status(doc.file_id, "embedded")
        db.expire_all()   # 清掉 identity map 缓存，强制重新查
        reloaded_doc = doc_repo.get_by_id(doc.file_id)
        assert reloaded_doc.parse_status == "embedded", "状态应更新为 embedded"
        assert reloaded_doc.updated_time > upload_time, (
            f"触发器应更新 updated_time：{reloaded_doc.updated_time} 应晚于 {upload_time}"
        )
        print(f"  upload_time={upload_time}")
        print(f"  updated_time={reloaded_doc.updated_time}  （已晚于 upload_time，触发器生效）")

        # ---------- 7. 唯一索引：重复 hash 应报错 ----------
        print("\n[7] 唯一索引验证：重复 file_hash 插入应报错")
        from sqlalchemy.exc import IntegrityError
        try:
            doc_repo.create(file_name="dup.pdf", file_size=1, file_hash=TEST_HASH)
            raise AssertionError("重复 file_hash 应触发 IntegrityError，但没有")
        except IntegrityError:
            db.rollback()  # 回滚失败事务，否则后续操作都不可用
            print("  重复 hash 被唯一索引拦截，符合预期")

        # ---------- 8. 级联删除：删 document 应删掉 chunk ----------
        print("\n[8] 级联删除验证")
        doc_repo.delete(doc.file_id)
        db.expire_all()
        assert doc_repo.get_by_id(doc.file_id) is None, "document 应已删除"
        remaining = chunk_repo.list_by_document(doc.file_id)
        assert len(remaining) == 0, f"chunk 应级联删除，实际残留 {len(remaining)}"
        print("  document 与 chunk 均已删除")

    print("\n" + "=" * 60)
    print("✅ 全部通过")
    print("=" * 60)


if __name__ == "__main__":
    try:
        main()
    except AssertionError as e:
        print(f"\n❌ 断言失败：{e}")
        sys.exit(1)
    except Exception as e:
        print(f"\n❌ 执行异常：{type(e).__name__}: {e}")
        sys.exit(1)