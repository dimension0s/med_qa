# scripts/check_embedding.py
"""
验证 embedding 链路：读 chunks 表 → 向量化 → 写 Chroma → 检索测试。
用法：python -m scripts.check_embedding <file_id>
"""
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.db.repositories.chunk_repo import ChunkRepository
from app.db.session import get_session
from app.db.vectorstore import get_vector_store
from app.modules.embedding.embedder import encode


def main(file_id: str) -> None:
    fid = uuid.UUID(file_id)
    with get_session() as db:
        chunks = ChunkRepository(db).list_by_document(fid)
        pending = [c for c in chunks if c.status == "pending"]
        print(f"pending chunks: {len(pending)}")

        if pending:
            texts = [c.content for c in pending]
            vectors = encode(texts)
            print(f"vectors: {len(vectors)} x {len(vectors[0]) if vectors else 0}")

            vs = get_vector_store()
            vs.add(
                chunk_ids=[c.chunk_id for c in pending],
                texts=texts,
                embeddings=vectors,
                metadatas=[
                    {"document_id": str(fid), "chunk_index": c.chunk_index,
                     "page_no": (c.meta or {}).get("page_no", 0)}
                    for c in pending
                ],
            )
            ChunkRepository(db).mark_embedded([c.chunk_id for c in pending])
            print("已写入 Chroma 并标记 embedded")

    # 检索测试
    q = "什么是药物的半衰期"
    qv = encode([q])[0]
    results = get_vector_store().query(qv, top_k=3)
    print(f"\n查询: {q}")
    for cid, sim in results:
        with get_session() as db:
            c = ChunkRepository(db).get_by_id(uuid.UUID(cid))
            if c:
                print(f"  [{sim:.3f}] #{c.chunk_index} {c.content[:60]!r}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("用法: python -m scripts.check_embedding <file_id>")
        sys.exit(1)
    main(sys.argv[1])