# app/modules/pdf_parser/parser.py
"""
pdf_parser - PDF 解析编排层。

职责：
    统一管理 fitz.Document 的 open/close，依次调用三个独立 extractor，
    组装成 ParsedDoc 返回。PDF 只打开一次，三个提取共享同一个 doc。

三个 extractor（互相独立、只读、不自己 open）：
    text_extractor.extract_text(doc)     → 文字
    image_extractor.extract_images(doc)  → 图片
    table_extractor.extract_tables(doc)  → 表格（占位）

开关：
    parse_pdf 支持 include_images / include_tables，默认全开。
    只需文字时传 include_images=False, include_tables=False，跳过无用提取。

使用：
    from app.modules.pdf_parser.parser import parse_pdf
    doc = parse_pdf("/path/to/file.pdf")                 # 全量
    doc = parse_pdf(path, include_images=False)          # 只要文字+表格
    doc = parse_pdf(path, include_tables=False)          # 只要文字+图片
"""
from pathlib import Path

import pymupdf as fitz

from app.modules.pdf_parser.image_extractor import extract_images
from app.modules.pdf_parser.schema import ParsedDoc, ParsedImage, ParsedTable
from app.modules.pdf_parser.table_extractor import extract_tables
from app.modules.pdf_parser.text_extractor import extract_text


def _attach_images(pages: list, images: list[ParsedImage]) -> None:
    """把图片按 page_no 挂到对应 ParsedPage.images。"""
    page_map = {p.page_no: p for p in pages}
    for img in images:
        if img.page_no in page_map:
            page_map[img.page_no].images.append(img)


def _attach_tables(pages: list, tables: list[ParsedTable]) -> None:
    """把表格按 page_no 挂到对应 ParsedPage.tables，并标记 has_table。"""
    page_map = {p.page_no: p for p in pages}
    for tbl in tables:
        if tbl.page_no in page_map:
            page = page_map[tbl.page_no]
            page.tables.append(tbl)
            page.has_table = True


def parse_pdf(
    pdf_path: str | Path,
    include_images: bool = True,
    include_tables: bool = True,
) -> ParsedDoc:
    """
    一次性打开 PDF，依次提取文字、图片、表格，组装 ParsedDoc。
    三个 extractor 在同一 doc 上只读调用，互不影响。
    """
    pdf_path = Path(pdf_path)
    if not pdf_path.exists():
        raise FileNotFoundError(f"PDF 不存在: {pdf_path}")

    with fitz.open(str(pdf_path)) as doc:
        # 文字提取先做，拿到页结构；图片/表格随后挂到对应页
        pages = extract_text(doc)
        images = extract_images(doc) if include_images else []
        tables = extract_tables(doc) if include_tables else []

    _attach_images(pages, images)
    _attach_tables(pages, tables)

    return ParsedDoc(
        file_name=pdf_path.name,
        page_count=len(pages),
        pages=pages,
    )