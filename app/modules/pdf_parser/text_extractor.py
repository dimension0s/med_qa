# app/modules/pdf_parser/text_extractor.py
"""
text_extractor - 从已打开的 PDF 文档中提取文字。

职责：
    接收 fitz.Document，逐页提取原始文本，返回 list[ParsedPage]。
    只做“提取”，不做行级过滤（过滤由 data_clean 负责）。
    只丢弃明显乱码页（控制字符占比过高），防止二进制内容进入下游。

约定：
    不自己 open/close 文档，由 parser.py 统一管理生命周期。
"""
from app.modules.pdf_parser.schema import ParsedPage

# 乱码判定阈值：控制字符（除 \n\r\t）和替换字符占比超过 5% 视为乱码页
_GARBAGE_RATIO = 0.05


def _is_garbage(text: str) -> bool:
    """判断提取的文本是否为二进制乱码。"""
    if not text:
        return False
    bad = sum(1 for ch in text if ord(ch) < 32 and ch not in "\n\r\t")
    bad += text.count("\ufffd")
    return bad / max(len(text), 1) > _GARBAGE_RATIO


def _extract_page_text(page) -> str:
    """提取单页原始文本；乱码页返回空字符串。"""
    try:
        text = page.get_text("text") or ""
    except Exception:
        return ""
    if _is_garbage(text):
        return ""
    return text


def extract_text(doc) -> list[ParsedPage]:
    """
    从已打开的 fitz.Document 提取逐页文本。
    返回 ParsedPage 列表，page_no 从 1 开始。
    """
    pages: list[ParsedPage] = []
    for i, page in enumerate(doc):
        text = _extract_page_text(page)
        pages.append(ParsedPage(page_no=i + 1, text=text))
    return pages