# app/modules/chunk/chunker.py
"""
chunk - 文本切块模块。

职责：
    把清洗后的长文本切成适合 embedding 和检索的 chunk。
当前策略：
    按字符长度切分，带重叠。不依赖空行/段落，因为 data_clean 已去掉空行。
    后续可替换为按 token 切分（需接 tokenizer）。
"""
from typing import List

from app.core.config import settings

# 兜底默认值，防止 settings 未配置时得到 None
_DEFAULT_CHUNK_SIZE = 600
_DEFAULT_CHUNK_OVERLAP = 100


def split_text(text: str, chunk_size: int | None = None, overlap: int | None = None) -> List[str]:
    """
    按字符长度切分，带重叠。返回非空 chunk 列表。
    chunk_size / overlap 未传时读 settings，settings 也没配置时用模块默认值。
    """
    chunk_size = chunk_size if chunk_size is not None else (settings.chunk_size or _DEFAULT_CHUNK_SIZE)
    overlap = overlap if overlap is not None else (settings.chunk_overlap or _DEFAULT_CHUNK_OVERLAP)
    chunk_size = int(chunk_size)
    overlap = int(overlap)

    text = text.strip()
    if not text:
        return []
    if len(text) <= chunk_size:
        return [text]

    chunks: List[str] = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        chunks.append(text[start:end])
        if end >= len(text):
            break
        start = end - overlap
    return chunks