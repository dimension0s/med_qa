# app/modules/pdf_parser/table_extractor.py
"""
table_extractor - 从已打开的 PDF 文档中提取表格（占位）。

职责：
    接收 fitz.Document，返回 list[ParsedTable]。
    当前未实现，返回空列表，保证 parse_pdf 链路可跑通。
    后续接入 pdf_chart_manage 或 PyMuPDF 的 find_tables 后填充实现。

约定：
    不自己 open/close 文档，由 parser.py 统一管理生命周期。
"""
from app.modules.pdf_parser.schema import ParsedTable


def extract_tables(doc) -> list[ParsedTable]:
    """
    占位：表格识别待开发，当前返回空列表。
    将来实现时，逐页检测表格区域、结构化输出 rows/bbox/caption。
    """
    return []