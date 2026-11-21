# app/modules/data_clean/cleaner.py
"""
data_clean - 文本清洗模块。

职责：
    对 pdf_parser 提取的原始文本做清洗，输出可直接切块入库的干净文本。
    所有“脏数据”问题都在本模块解决，parser 只负责提取，不做清洗。

当前清洗规则（参考原项目 is_valid_line + 新增 NUL 兜底）：
    1. 去除 NUL 字节（0x00）和不可打印控制字符，保留 \n \r \t；
    2. 按行过滤：过短行、纯数字行、页眉页脚关键词行；
    3. 合并连续空行，去掉首尾空白。

设计约定：
    - 规则以模块级常量/函数声明，新增规则只改本文件；
    - clean_text 是纯函数，不依赖数据库、不依赖 parser，可独立单测；
    - 保留行结构（不把全文压成一行），chunker 依赖换行/空行切分。
"""
import re

# 需要过滤的页眉页脚/水印关键词（按需扩展）
EXCLUDE_KEYWORDS = ["本章数字资源", "本章思维导图"]

# 纯数字行（页码）正则
_PURE_NUMBER_RE = re.compile(r"^\d+$")


def _strip_control_chars(text: str) -> str:
    """去掉 NUL 和不可打印控制字符，保留 \n \r \t。"""
    return "".join(
        ch for ch in text
        if ch in "\n\r\t" or (ord(ch) >= 32 and ord(ch) != 127)
    )


def _is_valid_line(line: str) -> bool:
    """行级过滤：过短、纯数字、含排除关键词的行丢弃。"""
    line = line.strip()
    if len(line) < 4:
        return False
    if any(kw in line for kw in EXCLUDE_KEYWORDS):
        return False
    if _PURE_NUMBER_RE.match(line):
        return False
    return True


def clean_text(text: str) -> str:
    if not text:
        return ""
    text = _strip_control_chars(text)
    filtered = [l.strip() for l in text.split("\n") if _is_valid_line(l)]
    return "\n".join(filtered)