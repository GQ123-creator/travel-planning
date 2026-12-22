"""多格式文档解析：把上传的 txt / md / doc / docx / pdf 统一转成纯文本。

设计原则：
1. 纯文本优先，缺第三方依赖时给出可操作的提示，而不是静默失败
2. 解析后统一做轻量归一化（补标题层级、去多余空行），适配下游 _chunk_document
3. 每个格式独立函数，便于单独测试与扩展
"""

from __future__ import annotations

from pathlib import Path

SUPPORTED_EXTENSIONS = {".txt", ".md", ".doc", ".docx", ".pdf"}
MAX_FILE_BYTES = 10 * 1024 * 1024  # 单文件上限 10MB

# 归一化时识别为「章节标题」的常见词，用于给无 markdown 结构的文档补 ## 层级
_SECTION_KEYWORDS = (
    "核心景点", "景点介绍", "景点推荐", "必去景点", "热门景点",
    "美食推荐", "特色美食", "美食", "小吃",
    "住宿区域", "住宿推荐", "酒店推荐", "住宿",
    "交通", "交通指南", "出行方式",
    "季节", "最佳季节", "出行时间",
    "避坑", "注意事项", "旅行贴士", "温馨提示", "避坑指南",
    "经典路线", "行程路线", "推荐路线",
)


class ParseError(Exception):
    """文档解析失败，message 面向用户可读。"""


def _decode_bytes(data: bytes) -> str:
    """按 utf-8 → utf-8-sig → gbk → gb18030 顺序尝试解码纯文本。"""
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    raise ParseError("文本编码无法识别，请另存为 UTF-8 或 GBK 编码后重试")


def _normalize(text: str) -> str:
    """清洗解析结果：统一换行、去尾部空格、给常见章节词补 ## 标题。"""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines: list[str] = []
    for raw in text.splitlines():
        line = raw.rstrip()
        stripped = line.strip()
        # 已经是 markdown 标题的保留原样
        if stripped.startswith("#"):
            lines.append(stripped)
            continue
        # 独立成行的短句且命中章节词 → 补成二级标题
        if stripped and len(stripped) <= 12 and any(k in stripped for k in _SECTION_KEYWORDS):
            lines.append(f"## {stripped}")
            continue
        lines.append(line)
    # 压缩 3 行以上连续空行为 1 行
    result: list[str] = []
    blank = 0
    for line in lines:
        if not line.strip():
            blank += 1
            if blank > 1:
                continue
        else:
            blank = 0
        result.append(line)
    return "\n".join(result).strip()


def parse_txt(path: Path) -> str:
    """纯文本 / Markdown，自动识别常见中文编码。"""
    return _decode_bytes(path.read_bytes())


def parse_docx(path: Path) -> str:
    """解析 .docx（Office Open XML）。"""
    try:
        from docx import Document
    except ImportError as exc:
        raise ParseError(
            "解析 .docx 需要 python-docx，请执行：pip install python-docx"
        ) from exc
    try:
        doc = Document(str(path))
    except Exception as exc:
        raise ParseError(f".docx 文件已损坏或格式不正确：{exc}") from exc
    parts: list[str] = [p.text for p in doc.paragraphs if p.text.strip()]
    # 表格内容也一并提取，避免攻略信息写在表格里被漏掉
    for table in doc.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
            if cells:
                parts.append(" | ".join(cells))
    if not parts:
        raise ParseError(".docx 文档中没有可提取的文字")
    return "\n".join(parts)


def parse_pdf(path: Path) -> str:
    """解析 .pdf 文本层；扫描件无文本层时给出明确提示。"""
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise ParseError(
            "解析 .pdf 需要 pypdf，请执行：pip install pypdf"
        ) from exc
    try:
        reader = PdfReader(str(path))
        pages = [(page.extract_text() or "") for page in reader.pages]
    except Exception as exc:
        raise ParseError(f".pdf 文件已损坏或加密：{exc}") from exc
    text = "\n".join(pages)
    if not text.strip():
        raise ParseError(
            ".pdf 没有可提取的文字（可能是扫描件/图片），请先 OCR 或改用 txt/docx"
        )
    return text


def parse_doc(path: Path) -> str:
    """解析旧版二进制 .doc：优先 Windows Word COM，其次 antiword 命令行。"""
    import shutil
    import subprocess
    import sys

    # 方案一：Windows 装了 Word 时，用 COM 另存为 docx 后解析
    if sys.platform == "win32":
        try:
            import win32com.client  # type: ignore

            word = win32com.client.Dispatch("Word.Application")
            word.Visible = False
            try:
                doc = word.Documents.Open(str(path.resolve()), ReadOnly=True)
                tmp = path.with_suffix(".doc.converted.docx")
                doc.SaveAs(str(tmp), FileFormat=16)  # wdFormatXMLDocument
                doc.Close(False)
                try:
                    return parse_docx(tmp)
                finally:
                    tmp.unlink(missing_ok=True)
            finally:
                word.Quit()
        except ImportError:
            pass
        except Exception:
            pass  # COM 不可用（未装 Word / 权限问题）时走下一方案

    # 方案二：antiword（Linux/macOS/部分 Windows 环境）
    antiword = shutil.which("antiword")
    if antiword:
        try:
            out = subprocess.run(
                [antiword, "-m", "UTF-8.txt", str(path)],
                capture_output=True,
                timeout=60,
                check=True,
            )
            text = out.stdout.decode("utf-8", errors="replace")
            if text.strip():
                return text
        except (subprocess.SubprocessError, UnicodeDecodeError):
            pass

    raise ParseError(
        "旧版 .doc 解析需要本机安装 Microsoft Word 或 antiword；"
        "建议用 Word 打开后「另存为 .docx」再导入（推荐），或转成 .txt/.pdf"
    )


_PARSERS = {
    ".txt": parse_txt,
    ".md": parse_txt,
    ".docx": parse_docx,
    ".pdf": parse_pdf,
    ".doc": parse_doc,
}


def parse_file(path: Path) -> str:
    """按扩展名分派解析，返回归一化后的文本。"""
    ext = path.suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise ParseError(
            f"不支持的文件格式 {ext or '(无扩展名)'}，"
            f"支持：{', '.join(sorted(SUPPORTED_EXTENSIONS))}"
        )
    if path.stat().st_size > MAX_FILE_BYTES:
        raise ParseError("文件超过 10MB 上限，请拆分后再导入")
    text = _PARSERS[ext](path)
    if not text or not text.strip():
        raise ParseError("文档中没有可提取的文字")
    return _normalize(text)
