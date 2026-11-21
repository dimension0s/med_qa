# app/pipeline/ingest_pipeline.py
import uuid
from pathlib import Path

from app.db.repositories.chunk_repo import ChunkRepository
from app.db.repositories.document_repo import DocumentRepository
from app.db.session import get_session
from app.modules.chunk.chunker import split_text
from app.modules.data_clean.cleaner import clean_text
from app.modules.pdf_parser.parser import parse_pdf
from app.db.repositories.image_repo import ImageRepository
from app.modules.pdf_parser.schema import ParsedDoc
from app.db.vectorstore import get_vector_store
from app.modules.embedding.embedder import encode



def ingest_text(file_id: uuid.UUID, parsed: ParsedDoc) -> int:
    """文字链路：清洗 → 切块 → 写 chunks。接收已解析的 ParsedDoc。"""
    with get_session() as db:
        doc_repo = DocumentRepository(db)
        chunk_repo = ChunkRepository(db)
        try:
            doc_repo.update_status(file_id, "cleaned")
            cleaned_pages = [(p.page_no, clean_text(p.text)) for p in parsed.pages]

            doc_repo.update_status(file_id, "chunked")
            chunk_dicts = []
            idx = 0
            for page_no, page_text in cleaned_pages:
                for piece in split_text(page_text):
                    chunk_dicts.append({
                        "chunk_index": idx,
                        "content": piece,
                        "chunk_type": "text",
                        "token_count": len(piece),
                        "meta": {"page_no": page_no},
                    })
                    idx += 1

            inserted = chunk_repo.bulk_create(file_id, chunk_dicts)
            # embedding
            chunks = chunk_repo.list_by_document(file_id)
            pending = [c for c in chunks if c.status == "pending"]
            if pending:
                texts = [c.content for c in pending]
                embeddings = encode(texts)
                vs = get_vector_store()
                vs.add(
                    chunk_ids=[c.chunk_id for c in pending],
                    texts=texts,
                    embeddings=embeddings,
                    metadatas=[
                        {
                            "document_id": str(file_id),
                            "chunk_index": c.chunk_index,
                            "page_no": (c.meta or {}).get("page_no", 0),
                        }
                        for c in pending
                    ],
                )
                chunk_repo.mark_embedded([c.chunk_id for c in pending])

            doc_repo.update_status(file_id, "embedded")
            return inserted
        except Exception as e:
            db.rollback()
            doc_repo.update_status(file_id, "failed", error_message=str(e))
            raise


# 图片磁盘根目录（相对项目根）
IMAGE_ROOT = Path("data/images")

def ingest_images(file_id: uuid.UUID, parsed: ParsedDoc) -> int:
    """
    图片链路：把 ParsedDoc 里的图片写入磁盘，并写 document_images 表。
    返回写入的图片数。失败时清理已写文件并抛异常。
    """
    images = parsed.all_images()
    if not images:
        return 0

    doc_dir = IMAGE_ROOT / str(file_id)
    doc_dir.mkdir(parents=True, exist_ok=True)

    written_files: list[Path] = []
    try:
        image_dicts = []
        for img in images:
            # 文件名：image_id 由数据库生成，这里先用 xref+page 拼临时名
            # 更稳妥的做法是先生成 uuid 作为文件名，再把 uuid 写进表
            image_id = uuid.uuid4()
            ext = img.ext or "png"
            file_path = doc_dir / f"{image_id}.{ext}"
            file_path.write_bytes(img.image_bytes)
            written_files.append(file_path)

            image_dicts.append({
                "image_id": image_id,           # 注意：bulk_create 需支持显式 id
                "page_no": img.page_no,
                "file_path": str(file_path.relative_to(IMAGE_ROOT.parent)),
                "width": img.width,
                "height": img.height,
                "context_text": img.context_text,
                "meta": {"xref": img.xref},
            })

        with get_session() as db:
            repo = ImageRepository(db)
            inserted = repo.bulk_create(file_id, image_dicts)
        return inserted

    except Exception:
        # 失败时清理已写文件，避免磁盘残留
        for f in written_files:
            try:
                f.unlink(missing_ok=True)
            except Exception:
                pass
        raise


def ingest_pdf(file_id, pdf_path, include_images=True, include_tables=False):
    with get_session() as db:
        DocumentRepository(db).update_status(file_id, "parsing")

    parsed = parse_pdf(
        pdf_path,
        include_images=include_images,
        include_tables=include_tables,
    )

    # 回填page_count
    with get_session() as db:
        doc = DocumentRepository(db).get_by_id(file_id)
        if doc:
            doc.page_count = parsed.page_count
            db.commit()

    text_count = ingest_text(file_id, parsed)
    image_count = ingest_images(file_id, parsed) if include_images else 0
    return {"chunks": text_count, "images": image_count}