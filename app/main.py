# app/main.py
"""
FastAPI 入口：装配路由、CORS、异常处理、启动预热。
"""
import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import routes_chat, routes_health
from app.modules.query.rewriter import FirstRoundRewriter
from app.modules.search.bm25_index import get_bm25_index
from app.modules.search.reranker import _get_reranker
from app.api import routes_doc
from fastapi.staticfiles import StaticFiles


@asynccontextmanager
async def lifespan(app: FastAPI):
    """启动时预热重组件，避免首次请求冷启动。"""
    await asyncio.to_thread(FirstRoundRewriter()._load)   # LoRA 改写模型
    await asyncio.to_thread(get_bm25_index().build)       # BM25 索引
    await asyncio.to_thread(_get_reranker)                # 重排模型
    yield


app = FastAPI(title="Med QA", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(routes_health.router)
app.include_router(routes_chat.router)
app.include_router(routes_doc.router)

app.mount("/media/images", StaticFiles(directory="data/images"), name="images")

@app.get("/")
def root():
    return {"service": "med_qa", "status": "ok"}