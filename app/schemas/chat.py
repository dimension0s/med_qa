# app/schemas/chat.py
"""
chat 相关的请求/响应 schema。
"""
from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1, description="用户问题")
    session_id: str = Field(..., min_length=1, description="前端生成的会话 ID")
    top_k: int = Field(5, ge=1, le=20, description="检索返回的 chunk 数")


class Citation(BaseModel):
    chunk_id: str
    document_id: str
    page_no: int | None = None
    preview: str


class Timings(BaseModel):
    rewrite_ms: float
    intent_ms: float
    retrieve_ms: float
    generate_ms: float


class ChatResponse(BaseModel):
    session_id: str
    answer: str
    rewritten_query: str
    intent: str
    citations: list[Citation] = []
    timings: Timings