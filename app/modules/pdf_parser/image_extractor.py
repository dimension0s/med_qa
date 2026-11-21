# app/modules/pdf_parser/image_extractor.py
"""
image_extractor - 从已打开的 PDF 文档中提取图片。

职责：
    接收 fitz.Document，逐页提取图片，做尺寸过滤，截取上下文，
    返回 list[ParsedImage]。图片二进制放在 image_bytes 中，落盘由 ingest_images 负责。

约定：
    不自己 open/close 文档，由 parser.py 统一管理生命周期。
    只读操作，不影响文档状态，可与文字/表格提取在同一 doc 上依次调用。
"""
from app.modules.pdf_parser.schema import ParsedImage

# 图片尺寸过滤阈值（与原项目一致）
_MIN_IMAGE_WIDTH = 150
_MIN_IMAGE_HEIGHT = 150

# 上下文截取长度（前页尾部、后页头部）
_CONTEXT_PREV_LEN = 300
_CONTEXT_NEXT_LEN = 300


def _build_context(page_texts: list[str], page_idx: int) -> str:
    """截取图片所在页的上下文：前页尾部 + 本页全文 + 后页头部。"""
    prev_c = page_texts[page_idx - 1] if page_idx > 0 else ""
    curr_c = page_texts[page_idx]
    next_c = page_texts[page_idx + 1] if page_idx < len(page_texts) - 1 else ""
    return (
        f"{prev_c[-_CONTEXT_PREV_LEN:]}\n"
        f"[本页开始]\n{curr_c}\n[本页结束]\n"
        f"{next_c[:_CONTEXT_NEXT_LEN]}"
    )


def extract_images(doc) -> list[ParsedImage]:
    """
    从已打开的 fitz.Document 提取图片。
    返回 ParsedImage 列表，page_no 从 1 开始。
    """
    # 先拿到每页文本，用于图片上下文关联（与 text_extractor 的提取逻辑一致）
    page_texts: list[str] = []
    for page in doc:
        try:
            page_texts.append(page.get_text("text") or "")
        except Exception:
            page_texts.append("")

    images: list[ParsedImage] = []
    for page_idx, page in enumerate(doc):
        try:
            image_list = page.get_images(full=True)
        except Exception:
            continue

        for img in image_list:
            xref = img[0]
            try:
                base_image = doc.extract_image(xref)
            except Exception:
                continue

            width = base_image.get("width", 0)
            height = base_image.get("height", 0)
            if width < _MIN_IMAGE_WIDTH or height < _MIN_IMAGE_HEIGHT:
                continue

            images.append(
                ParsedImage(
                    page_no=page_idx + 1,
                    xref=xref,
                    width=width,
                    height=height,
                    ext=base_image.get("ext", "png"),
                    image_bytes=base_image["image"],
                    context_text=_build_context(page_texts, page_idx),
                )
            )
    return images