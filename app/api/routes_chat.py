# app/api/routes_chat.py
"""
/chat 接口：异步 RAG 问答。

流程：
    rag_pipeline.answer() 生成答案
      → message_repo.create_turn() 写入 user + assistant 两条消息
      → 返回 ChatResponse
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.repositories.message_repo import MessageRepository
from app.db.repositories.report_repo import ReportRepository
from app.db.models import MessageMeta, ChatMessage, ChatReport
from app.db.session import get_db
from app.pipeline.rag_pipeline import answer
from app.schemas.chat import ChatRequest, ChatResponse, Citation, Timings

import json
from fastapi.responses import StreamingResponse
from app.pipeline.rag_pipeline import answer_stream

router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("", response_model=ChatResponse)
async def chat(req: ChatRequest):
    result = await answer(req.question, req.session_id, top_k=req.top_k)

    # 不再写库
    return ChatResponse(
        session_id=req.session_id,
        answer=result.answer,
        rewritten_query=result.rewritten_query,
        intent=result.intent,
        citations=[Citation(**c) for c in result.citations],
        timings=Timings(
            rewrite_ms=result.rewrite_ms,
            intent_ms=result.intent_ms,
            retrieve_ms=result.retrieve_ms,
            generate_ms=result.generate_ms,
        ),
    )

@router.post("/stream")
async def chat_stream(req: ChatRequest):
    """
    SSE 流式问答。
    事件类型：meta / token / done / error。
    """
    async def event_generator():
        full_answer = ""
        try:
            async for evt in answer_stream(req.question, req.session_id, top_k=req.top_k):
                if evt["event"] == "token":
                    full_answer += evt["data"]["text"]
                # SSE 格式：event: xxx\ndata: {...}\n\n
                yield f"event: {evt['event']}\ndata: {json.dumps(evt['data'], ensure_ascii=False)}\n\n"
        finally:
            # 流结束后写库（user + assistant 两条）
            # 注意：这里用同步 session，和 /chat 一致
            from app.db.repositories.message_repo import MessageRepository
            from app.db.session import SessionLocal
            db = SessionLocal()
            try:
                MessageRepository(db).create_turn(req.session_id, req.question, full_answer)
                db.commit()
            except Exception:
                db.rollback()
            finally:
                db.close()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",   # 禁用 nginx 缓冲，确保逐条推送
        },
    )

@router.get("/history/{session_id}")
def get_chat_history(session_id: str, db: Session = Depends(get_db)):
    """获取某会话的历史消息"""
    repo = MessageRepository(db)
    msgs = repo.list_by_session(session_id)
    return [
        {"role": m.role, "content": m.content}
        for m in msgs
    ]


@router.delete("/history/{session_id}")
def delete_chat_session(session_id: str, db: Session = Depends(get_db)):
    """彻底删除指定的会话及所有聊天记录、元数据、档案报告"""

    # 1. 先查出该会话下所有的 message_id
    msg_ids = [row[0] for row in db.query(ChatMessage.message_id).filter(ChatMessage.session_id == session_id).all()]

    # 2. 只要存在 message_id，就优先删除 message_meta（必须在删主表之前）
    if msg_ids:
        db.query(MessageMeta).filter(MessageMeta.message_id.in_(msg_ids)).delete(synchronize_session=False)

    # 3. 删除 chat_messages 表
    repo = MessageRepository(db)
    repo.delete_by_session(session_id)

    # 4. 删除 chat_reports 表
    report_repo = ReportRepository(db)
    report_repo.delete_by_session(session_id)

    # 统一提交事务
    db.commit()

    return {"ok": True, "message": "会话及相关数据已彻底清理"}