"""Format-specific readers using ONLY the Python 3.6 standard library.

No pdftotext / pypdf / python-docx, no pip install, no external tools.
PDF: agent.pdfminilite (object streams + FlateDecode + text operators).
DOCX: zipfile + xml.etree. HTML: html.parser. MD/txt: plain text.
"""
import hashlib
import os
import re
import zipfile
from xml.etree import ElementTree as ET

from .. import pdfminilite

PAGE_MARK = "=== PAGE {n} ==="
SECTION_MARK = "=== SECTION {n}: {title} ==="
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_pdf(path, cfg=None, **_ignored):
    text, pages = pdfminilite.extract(path)
    return text, {"kind": "pdf", "backend": "stdlib.pdfminilite",
                  "pages": pages, "sha256": _sha256(path),
                  "normalization_fixes": list(pdfminilite.LAST_FIXES),
                  "dependencies": "python3-stdlib-only"}


def _node_text(node):
    return " ".join("".join(t.text or "" for t in node.iter(W + "t")).split())


def read_docx(path, cfg=None, **_ignored):
    if not zipfile.is_zipfile(path):
        raise RuntimeError("旧版二进制 .doc 不受支持；请另存为 .docx（标准库可解析）")
    with zipfile.ZipFile(path) as zf:
        if "word/document.xml" not in zf.namelist():
            raise RuntimeError("DOCX 缺少 word/document.xml")
        root = ET.fromstring(zf.read("word/document.xml"))
    body = root.find(W + "body")
    if body is None:
        raise RuntimeError("DOCX 缺少 w:body")
    lines, n = [], 0
    for child in body:
        if child.tag == W + "p":
            text = _node_text(child)
            if not text:
                continue
            style = child.find(W + "pPr/" + W + "pStyle")
            style_id = (style.get(W + "val", "") if style is not None else "").lower()
            if "heading" in style_id or "title" in style_id:
                n += 1
                lines.append(SECTION_MARK.format(n=n, title=text))
            else:
                lines.append(text)
        elif child.tag == W + "tbl":
            for tr in child.findall(W + "tr"):
                cells = [_node_text(tc) for tc in tr.findall(W + "tc")]
                if any(cells):
                    lines.append("\t".join(cells))
    return "\n".join(lines), {"kind": "docx", "backend": "stdlib.zipfile+ElementTree",
                              "pages": 0, "sections": n, "sha256": _sha256(path),
                              "dependencies": "python3-stdlib-only"}


class _HtmlText(object):
    def __init__(self):
        self.lines = []
        self.skip = 0
        self.row = None
        self.cell = None
        self.heading = None
        self.n = 0

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in ("script", "style"):
            self.skip += 1
        elif re.fullmatch(r"h[1-6]", tag):
            self.heading = []
        elif tag == "tr":
            self.row = []
        elif tag in ("td", "th"):
            self.cell = []

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in ("script", "style"):
            self.skip = max(0, self.skip - 1)
        elif re.fullmatch(r"h[1-6]", tag) and self.heading is not None:
            self.n += 1
            self.lines.append(SECTION_MARK.format(
                n=self.n, title=" ".join("".join(self.heading).split())))
            self.heading = None
        elif tag in ("td", "th") and self.cell is not None and self.row is not None:
            self.row.append(" ".join("".join(self.cell).split()))
            self.cell = None
        elif tag == "tr" and self.row is not None:
            if any(self.row):
                self.lines.append("\t".join(self.row))
            self.row = None

    def handle_data(self, data):
        if self.skip:
            return
        if self.heading is not None:
            self.heading.append(data)
        elif self.cell is not None:
            self.cell.append(data)
        elif self.row is None:
            line = " ".join(data.split())
            if line:
                self.lines.append(line)


def read_html(path, cfg=None, **_ignored):
    from html.parser import HTMLParser
    with open(path, encoding="utf-8", errors="replace") as fh:
        raw = fh.read()
    p = _HtmlText()
    parser = HTMLParser(convert_charrefs=True)
    parser.handle_starttag = p.handle_starttag
    parser.handle_endtag = p.handle_endtag
    parser.handle_data = p.handle_data
    parser.feed(raw)
    return "\n".join(p.lines), {"kind": "html", "backend": "stdlib.HTMLParser",
                                "pages": 0, "sections": p.n, "sha256": _sha256(path),
                                "dependencies": "python3-stdlib-only"}


def read_text(path, cfg=None, **_ignored):
    with open(path, encoding="utf-8", errors="replace") as fh:
        raw = fh.read()
    lines, n = [], 0
    for line in raw.splitlines():
        m = re.match(r"^\s{0,3}#{1,6}\s+(.*\S)\s*$", line)
        if m:
            n += 1
            lines.append(SECTION_MARK.format(n=n, title=m.group(1).strip()))
        else:
            lines.append(line)
    return "\n".join(lines), {"kind": "text", "backend": "plain",
                              "pages": 0, "sections": n, "sha256": _sha256(path),
                              "dependencies": "python3-stdlib-only"}


READERS = {
    ".pdf": read_pdf,
    ".docx": read_docx,
    ".doc": read_docx,
    ".html": read_html,
    ".htm": read_html,
    ".md": read_text,
    ".markdown": read_text,
    ".txt": read_text,
}


def read_spec(path, cfg=None, **options):
    ext = os.path.splitext(path)[1].lower()
    fn = READERS.get(ext)
    if not fn:
        raise RuntimeError("不支持的输入格式：%s" % ext)
    return fn(path, cfg=cfg, **options)
