# app/modules/embedding/embedder.py
"""
embedder - BGE 向量化封装。

职责：
    加载本地 bge-large-zh-v1.5，提供 encode() 接口。
    懒加载：首次调用才加载模型，避免 import 时占用内存。
    normalize_embeddings=True 对 BGE 系列是必须的，余弦相似度依赖归一化。

输出维度：1024（bge-large-zh-v1.5）。
"""
from functools import lru_cache

from app.core.config import settings
from sentence_transformers import SentenceTransformer

# bge-large-zh-v1.5 输出维度
EMBEDDING_DIM = 1024
# 用一个字典缓存已加载的模型，支持同时加载 small 和 large
_model_cache = {}


@lru_cache(maxsize=1)
def get_model(model_name: str):
    if model_name in _model_cache:
        return _model_cache[model_name]

    from sentence_transformers import SentenceTransformer

    # 根据名字匹配路径
    path = settings.embedding_model_small
    if "large" in model_name:
        path = settings.embedding_model_large

    model = SentenceTransformer(path, model_kwargs={"use_safetensors": True})
    _model_cache[model_name] = model
    return model


def encode(texts: list[str], model_name: str | None = None, batch_size: int = 32) -> list[list[float]]:
    if not texts:
        return []
    if not model_name:
        model_name = settings.current_embedding_model

    model = get_model(model_name)
    vectors = model.encode(
        texts,
        batch_size=batch_size,
        normalize_embeddings=True,
        show_progress_bar=False,
    )
    return vectors.tolist()


def encode_one(text: str) -> list[float]:
    """单条文本编码，检索时用。"""
    return encode([text])[0]