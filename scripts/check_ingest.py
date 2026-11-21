# scripts/check_ingest.py
"""
scripts/check_ingest.py

功能：
    验证 ingest_pipeline 能跑通：PDF → 解析 → 清洗 → 切块 → 写入 chunks 表。
    不验证 embedding（当前占位）。
用法：
    python -m scripts.check_ingest /path/to/some.pdf
前提：
    - 已执行 ddl.sql 建表；
    - pip install pymupdf；
    - .env 配置正确。
"""
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.db.repositories.chunk_repo import ChunkRepository
from app.db.repositories.document_repo import DocumentRepository
from app.db.session import get_session
from app.pipeline.ingest_pipeline import ingest_pdf


def main(pdf_path: str) -> None:
    pdf = Path(pdf_path)
    if not pdf.exists():
        print(f"PDF 不存在: {pdf}")
        sys.exit(1)

    # 1. 先插入 document 记录（模拟上传）
    with get_session() as db:
        doc_repo = DocumentRepository(db)
        doc = doc_repo.create(
            file_name=pdf.name,
            file_size=pdf.stat().st_size,
            file_hash=f"test_{uuid.uuid4().hex}",
            page_count=0,
        )
        file_id = doc.file_id
        print(f"[1] document 已创建: {file_id}")

    # 2. 跑 ingest
    print("[2] 开始 ingest...")
    result = ingest_pdf(file_id, pdf)
    print(f"    写入 {result['chunks']} 条 chunk，{result['images']} 张图片")

    # 3. 验证
    with get_session() as db:
        doc = DocumentRepository(db).get_by_id(file_id)
        chunks = ChunkRepository(db).list_by_document(file_id)
        print(f"[3] document.parse_status = {doc.parse_status}")
        print(f"    chunk 数 = {len(chunks)}")
        for c in chunks[:3]:
            print(f"    - #{c.chunk_index} [{c.chunk_type}] {c.content[:50]!r}")

        # 清理（调试阶段注释掉，保留数据供 psql 检查）
        # ChunkRepository(db).delete_by_document(file_id)
        # DocumentRepository(db).delete(file_id)
        # print("[4] 测试数据已清理")
        print(f"[4] 测试数据已保留，file_id = {file_id}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("用法: python -m scripts.check_ingest <pdf_path>")
        sys.exit(1)
    main(sys.argv[1])