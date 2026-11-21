# app/modules/pdf_parser/schema.py
"""
pdf_parser 的输入输出数据结构。

职责：
    定义 PDF 解析的统一产出格式，供 data_clean、chunk、ingest_pipeline 消费。
    三个 extractor（文字/图片/表格）都产出这里的结构，parser.py 负责组装。
"""
from pydantic import BaseModel, Field


class ParsedImage(BaseModel):
    """单张图片的解析结果。二进制由 ingest_images 写入磁盘。"""
    page_no: int
    xref: int
    width: int
    height: int
    ext: str
    image_bytes: bytes
    context_text: str = ""


class ParsedTable(BaseModel):
    """单张表格的解析结果（占位，pdf_chart_manage 开发后填充）。"""
    page_no: int
    bbox: tuple[float, float, float, float] | None = None
    rows: list[list[str]] = Field(default_factory=list)
    caption: str | None = None


class ParsedPage(BaseModel):
    """单页解析结果。"""
    page_no: int
    text: str = ""                           # 原始文本（未清洗）
    has_table: bool = False
    images: list[ParsedImage] = Field(default_factory=list)
    tables: list[ParsedTable] = Field(default_factory=list)


class ParsedDoc(BaseModel):
    """整份 PDF 的解析结果。"""
    file_name: str
    page_count: int
    pages: list[ParsedPage] = Field(default_factory=list)

    def full_text(self) -> str:
        """按页拼接全文，供调试或整体清洗使用。"""
        return "\n".join(p.text for p in self.pages if p.text)

    def all_images(self) -> list[ParsedImage]:
        """扁平化所有图片，供图片链路使用。"""
        return [img for p in self.pages for img in p.images]

    def all_tables(self) -> list[ParsedTable]:
        """扁平化所有表格，供表格链路使用。"""
        return [tbl for p in self.pages for tbl in p.tables]