# app/api/routes_doc.py
"""
文档管理接口（开发者后台）：文件上传/列表、图片列表与修正、chunk 配置读写、重新 ingest。
"""
import hashlib
import uuid
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.models import Document, DocumentImage, Chunk
from app.db.repositories.chunk_repo import ChunkRepository
from app.db.repositories.document_repo import DocumentRepository
from app.db.repositories.image_repo import ImageRepository
from app.db.session import get_db
from app.db.vectorstore import get_vector_store

router = APIRouter(prefix="/admin", tags=["admin"])

UPLOAD_DIR = Path("data/raw")


# ------------------------------------------------------------
# Schemas
# ------------------------------------------------------------
class DocumentItem(BaseModel):
    file_id: str
    file_name: str
    parse_status: str
    page_count: int
    upload_time: str
    error_message: str | None = None
    chunk_size: int | None = None
    chunk_overlap: int | None = None


class DocumentListResponse(BaseModel):
    total: int
    items: list[DocumentItem]


class UploadResponse(BaseModel):
    file_id: str
    file_name: str
    parse_status: str
    duplicated: bool = False


class ImageItem(BaseModel):
    image_id: str
    page_no: int
    file_path: str
    caption: str | None = None
    context_text: str | None = None


class CaptionUpdate(BaseModel):
    caption: str = Field(..., min_length=0)


class ChunkConfig(BaseModel):
    chunk_size: int = Field(..., ge=100, le=4000)
    chunk_overlap: int = Field(..., ge=0, le=1000)


class EmbeddingConfig(BaseModel):
    model_name: str = Field(..., description="bge-small-zh-v1.5 或 bge-large-zh-v1.5")


class ReingestRequest(BaseModel):
    chunk_size: int | None = Field(None, ge=100, le=4000)
    chunk_overlap: int | None = Field(None, ge=0, le=1000)


# ------------------------------------------------------------
# 文件列表
# ------------------------------------------------------------
@router.get("/documents", response_model=DocumentListResponse)
def list_documents(
        page: int = Query(1, ge=1),
        size: int = Query(20, ge=1, le=100),
        status: str | None = Query(None, description="按 parse_status 过滤"),
        db: Session = Depends(get_db),
):
    q = db.query(Document)
    if status:
        q = q.filter(Document.parse_status == status)
    total = q.count()
    rows = (
        q.order_by(Document.upload_time.desc())
        .offset((page - 1) * size)
        .limit(size)
        .all()
    )
    return DocumentListResponse(
        total=total,
        items=[
            DocumentItem(
                file_id=str(r.file_id),
                file_name=r.file_name,
                parse_status=r.parse_status,
                page_count=r.page_count,
                upload_time=r.upload_time.isoformat(),
                error_message=r.error_message,
                chunk_size=r.chunk_size,
                chunk_overlap=r.chunk_overlap,
            )
            for r in rows
        ],
    )


# ------------------------------------------------------------
# 上传 PDF
# ------------------------------------------------------------
@router.post("/documents/upload", response_model=UploadResponse)
async def upload_document(
        background_tasks: BackgroundTasks,
        file: UploadFile = File(...),
        db: Session = Depends(get_db),
):
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(400, "只支持 PDF 文件")

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    safe_name = f"{uuid.uuid4().hex[:8]}_{file.filename}"
    save_path = UPLOAD_DIR / safe_name

    hasher = hashlib.sha256()
    with save_path.open("wb") as f:
        while chunk := await file.read(1024 * 1024):
            f.write(chunk)
            hasher.update(chunk)
    file_hash = hasher.hexdigest()

    doc_repo = DocumentRepository(db)
    existing = doc_repo.get_by_hash(file_hash)
    if existing:
        save_path.unlink(missing_ok=True)
        return UploadResponse(
            file_id=str(existing.file_id),
            file_name=existing.file_name,
            parse_status=existing.parse_status,
            duplicated=True,
        )

    doc = doc_repo.create(
        file_name=file.filename,
        file_size=save_path.stat().st_size,
        file_hash=file_hash,
        page_count=0,
        file_path=str(save_path),
    )

    background_tasks.add_task(_run_ingest, doc.file_id, save_path)
    return UploadResponse(
        file_id=str(doc.file_id),
        file_name=doc.file_name,
        parse_status=doc.parse_status,
        duplicated=False,
    )


def _run_ingest(file_id: uuid.UUID, pdf_path: Path):
    from app.pipeline.ingest_pipeline import ingest_pdf
    try:
        ingest_pdf(file_id, pdf_path)
    except Exception as e:
        from app.db.session import SessionLocal
        db = SessionLocal()
        try:
            DocumentRepository(db).update_status(file_id, "failed", error_message=str(e))
        finally:
            db.close()


# ------------------------------------------------------------
# 图片列表 & 修正
# ------------------------------------------------------------
@router.get("/documents/{file_id}/images", response_model=list[ImageItem])
def list_images(file_id: uuid.UUID, db: Session = Depends(get_db)):
    repo = ImageRepository(db)
    images = repo.list_by_document(file_id)
    return [
        ImageItem(
            image_id=str(img.image_id),
            page_no=img.page_no,
            file_path=img.file_path,
            caption=img.caption,
            context_text=img.context_text,
        )
        for img in images
    ]


@router.patch("/documents/{file_id}/images/{image_id}")
def update_caption(
        file_id: uuid.UUID,
        image_id: uuid.UUID,
        body: CaptionUpdate,
        db: Session = Depends(get_db),
):
    img = db.get(DocumentImage, image_id)
    if img is None or img.document_id != file_id:
        raise HTTPException(404, "图片不存在")
    img.caption = body.caption
    db.commit()
    return {"ok": True, "image_id": str(image_id), "caption": body.caption}


# ------------------------------------------------------------
# 全局配置读写
# ------------------------------------------------------------
@router.get("/config/chunk", response_model=ChunkConfig)
def get_chunk_config():
    return ChunkConfig(chunk_size=settings.chunk_size, chunk_overlap=settings.chunk_overlap)


@router.put("/config/chunk", response_model=ChunkConfig)
def update_chunk_config(body: ChunkConfig):
    settings.chunk_size = body.chunk_size
    settings.chunk_overlap = body.chunk_overlap
    return body


@router.get("/config/embedding")
def get_embedding_config():
    return {"model_name": settings.current_embedding_model}


@router.put("/config/embedding")
def update_embedding_config(body: EmbeddingConfig):
    settings.current_embedding_model = body.model_name
    return {"model_name": settings.current_embedding_model}


# ------------------------------------------------------------
# 核心重解析逻辑
# ------------------------------------------------------------
def _do_reingest_single(doc: Document, db: Session):
    """
    真正干活的核心函数：解析、切块、清库、向量化。
    自动判断使用单文件独立参数还是全局参数。
    """
    from app.modules.pdf_parser.parser import parse_pdf
    from app.modules.data_clean.cleaner import clean_text
    from app.modules.chunk.chunker import split_text
    from app.modules.embedding.embedder import encode

    c_size = doc.chunk_size or settings.chunk_size
    c_overlap = doc.chunk_overlap or settings.chunk_overlap
    model_name = settings.current_embedding_model

    pdf_path = Path("data/raw") / doc.file_name
    if not pdf_path.exists():
        candidates = list(Path("data/raw").glob(f"*_{doc.file_name}"))
        if candidates:
            pdf_path = candidates[0]
        else:
            raise Exception(f"PDF 不存在: {doc.file_name}")

    parsed = parse_pdf(pdf_path, include_images=False, include_tables=False)
    chunk_dicts = []
    idx = 0
    for p in parsed.pages:
        for piece in split_text(clean_text(p.text), chunk_size=c_size, overlap=c_overlap):
            chunk_dicts.append({
                "chunk_index": idx,
                "content": piece,
                "chunk_type": "text",
                "token_count": len(piece),
                "meta": {"page_no": p.page_no},
            })
            idx += 1

    chunk_repo = ChunkRepository(db)
    chunk_repo.delete_by_document(doc.file_id)
    get_vector_store().delete_by_document(doc.file_id)
    db.commit()

    chunk_repo.bulk_create(doc.file_id, chunk_dicts)
    chunks = chunk_repo.list_by_document(doc.file_id)
    pending = [c for c in chunks if c.status == "pending"]

    if pending:
        vectors = encode([c.content for c in pending], model_name=model_name)
        get_vector_store().add(
            chunk_ids=[c.chunk_id for c in pending],
            texts=[c.content for c in pending],
            embeddings=vectors,
            metadatas=[
                {"document_id": str(doc.file_id), "chunk_index": c.chunk_index,
                 "page_no": (c.meta or {}).get("page_no", 0)}
                for c in pending
            ],
        )
        chunk_repo.mark_embedded([c.chunk_id for c in pending])

    doc.parse_status = "embedded"
    db.commit()


# ------------------------------------------------------------
# 重解析接口
# ------------------------------------------------------------
@router.post("/documents/{file_id}/reingest")
def reingest_document(file_id: uuid.UUID, body: ReingestRequest, db: Session = Depends(get_db)):
    """单文件重解析：可覆盖 Chunk 参数，强制使用全局模型。"""
    doc = db.get(Document, file_id)
    if doc is None:
        raise HTTPException(404, "文档不存在")

    doc.chunk_size = body.chunk_size
    doc.chunk_overlap = body.chunk_overlap
    db.commit()

    _do_reingest_single(doc, db)
    return {"ok": True}


@router.post("/documents/reingest_chunk_all")
def reingest_chunk_all(db: Session = Depends(get_db)):
    """全局 Chunk 重新解析：清空全库，清空单文件覆盖参数，用新全局 Chunk 参数重建。"""
    docs = db.query(Document).all()
    if not docs:
        return {"ok": True, "message": "没有文档"}

    get_vector_store().reset_collection()
    db.query(Chunk).delete()

    # ⚠️ 核心修复：全局重建时，强制清空所有文件的独立参数，让它们跟随最新的全局设置
    for doc in docs:
        doc.chunk_size = None
        doc.chunk_overlap = None
    db.commit()

    for doc in docs:
        try:
            _do_reingest_single(doc, db)
        except Exception as e:
            doc.parse_status = "failed"
            db.commit()
    return {"ok": True, "message": "全局 Chunk 重新解析完成"}


@router.post("/documents/reingest_embedding_all")
def reingest_embedding_all(db: Session = Depends(get_db)):
    """全局 Embedding 重新解析：清空全库，用新全局模型重建。"""
    docs = db.query(Document).all()
    if not docs:
        return {"ok": True, "message": "没有文档"}

    get_vector_store().reset_collection()
    db.query(Chunk).delete()

    # 这里同样清空独立参数，以保证在切换新模型时，全库基准一致
    for doc in docs:
        doc.chunk_size = None
        doc.chunk_overlap = None
    db.commit()

    for doc in docs:
        try:
            _do_reingest_single(doc, db)
        except Exception as e:
            doc.parse_status = "failed"
            db.commit()
    return {"ok": True, "message": "全局 Embedding 重新解析完成"}