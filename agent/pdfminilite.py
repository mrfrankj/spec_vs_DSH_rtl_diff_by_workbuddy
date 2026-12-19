"""Tiny pure-stdlib PDF text extractor for IC spec documents.

Designed for CentOS 8.5 Python 3.6 with NO third-party packages and NO external
tools (no pdftotext, no pypdf). Supports classic xref tables and PDF 1.5 object
streams, FlateDecode streams, and the common text-showing operators.

Only extracts text that is actually written in the PDF content streams.
"""
import re
import zlib

_OBJ_RE = re.compile(rb"(?<![0-9])(\d+)\s+(\d+)\s+obj\b")
_NUM_RE = re.compile(rb"[-+]?(?:\d+\.\d*|\.\d+|\d+)")

_ESCAPES = {b"n": b"\n", b"r": b"\r", b"t": b"\t", b"b": b"\b",
            b"(": b"(", b")": b")", b"\\": b"\\"}

# LaTeX-generated specs often use subset fonts without ToUnicode, where
# ligature glyphs land in control-code positions. Map them back to text.
_LIGATURES = {0x0B: "ff", 0x0C: "fi", 0x0D: "fl", 0x0E: "ffi", 0x0F: "ffl"}


class PdfLiteError(RuntimeError):
    pass


def _inflate(stream, dict_bytes):
    if b"/FlateDecode" not in dict_bytes:
        return stream
    try:
        return zlib.decompress(stream)
    except zlib.error as exc:
        raise PdfLiteError("FlateDecode 解压失败：%s" % exc) from exc


def _load_objects(data):
    """Return {objnum: {'dict': bytes, 'stream': bytes or None}}."""
    objects = {}
    for match in _OBJ_RE.finditer(data):
        num = int(match.group(1))
        start = match.end()
        end = data.find(b"endobj", start)
        if end < 0:
            continue
        body = data[start:end]
        sidx = body.find(b"stream")
        if sidx < 0:
            objects[num] = {"dict": body, "stream": None}
            continue
        dict_bytes = body[:sidx]
        p = sidx + len(b"stream")
        if body[p:p + 2] == b"\r\n":
            p += 2
        elif body[p:p + 1] in (b"\n", b"\r"):
            p += 1
        eidx = body.rfind(b"endstream")
        stream = body[p:eidx] if eidx >= p else b""
        objects[num] = {"dict": dict_bytes, "stream": stream}
    # Expand PDF 1.5 object streams (compressed dictionaries).
    for obj in list(objects.values()):
        d = obj["dict"] or b""
        if b"/ObjStm" not in d or not obj["stream"]:
            continue
        raw = _inflate(obj["stream"], d)
        mfirst = re.search(rb"/First\s+(\d+)", d)
        mcount = re.search(rb"/N\s+(\d+)", d)
        if not mfirst or not mcount:
            continue
        first, count = int(mfirst.group(1)), int(mcount.group(1))
        header = raw[:first]
        pairs = [(int(a), int(b)) for a, b in
                 re.findall(rb"(\d+)\s+(\d+)", header)][:count]
        for i, (num, offset) in enumerate(pairs):
            begin = first + offset
            finish = first + pairs[i + 1][1] if i + 1 < len(pairs) else len(raw)
            if num not in objects:
                objects[num] = {"dict": raw[begin:finish], "stream": None}
    return objects


def _get_int(dict_bytes, key, default=0):
    m = re.search(rb"/%s\s+(\d+)" % key, dict_bytes)
    return int(m.group(1)) if m else default


def _content_objects(objects, page_dict):
    m = re.search(rb"/Contents\s*\[(.*?)\]", page_dict, re.S)
    if m:
        refs = re.findall(rb"(\d+)\s+\d+\s+R", m.group(1))
    else:
        m = re.search(rb"/Contents\s*(\d+)\s+\d+\s+R", page_dict)
        refs = [m.group(1)] if m else []
    out = []
    for num in refs:
        obj = objects.get(int(num))
        if obj and obj["stream"]:
            out.append(_inflate(obj["stream"], obj["dict"]))
    return out


def _tokens(content):
    """Yield (type, value): str/num/name/arr/oplist."""
    i, n = 0, len(content)
    while i < n:
        c = content[i:i + 1]
        if c.isspace():
            i += 1
            continue
        if c == b"%":
            j = content.find(b"\n", i)
            i = n if j < 0 else j + 1
            continue
        if c == b"(":
            depth, j, out = 1, i + 1, bytearray()
            while j < n and depth:
                ch = content[j:j + 1]
                if ch == b"\\":
                    j += 1
                    nxt = content[j:j + 1]
                    if nxt in _ESCAPES:
                        out += _ESCAPES[nxt]
                        j += 1
                    elif nxt.isdigit():
                        out += bytes([int(content[j:j + 3], 8) & 0xFF])
                        j += 3
                    elif nxt in (b"\n", b"\r"):
                        j += 1
                        if nxt == b"\r" and content[j:j + 1] == b"\n":
                            j += 1
                    else:
                        out += nxt
                        j += 1
                elif ch == b"(":
                    depth += 1
                    out += ch
                    j += 1
                elif ch == b")":
                    depth -= 1
                    j += 1
                    if depth:
                        out += b")"
                else:
                    out += ch
                    j += 1
            yield "str", bytes(out)
            i = j
            continue
        if c == b"<" and content[i + 1:i + 2] != b"<":
            j = content.find(b">", i + 1)
            if j < 0:
                break
            h = re.sub(rb"\s", b"", content[i + 1:j])
            if len(h) % 2:
                h += b"0"
            try:
                yield "str", bytes.fromhex(h.decode("ascii"))
            except ValueError:
                yield "str", b""
            i = j + 1
            continue
        if c == b"[":
            yield "arr_start", None
            i += 1
            continue
        if c == b"]":
            yield "arr_end", None
            i += 1
            continue
        if c == b"/":
            j = i + 1
            while j < n and not content[j:j + 1].isspace() and \
                    content[j:j + 1] not in b"/[]()<>":
                j += 1
            yield "name", content[i + 1:j]
            i = j
            continue
        m = _NUM_RE.match(content, i)
        if m:
            raw = m.group(0)
            try:
                value = float(raw)
            except ValueError:
                value = 0.0
            yield "num", value
            i = m.end()
            continue
        j = i
        while j < n and not content[j:j + 1].isspace() and \
                content[j:j + 1] not in b"[]()<>/":
            j += 1
        if j == i:
            j += 1
        yield "op", content[i:j]
        i = j


def _decode_string(raw):
    if raw.startswith(b"\xfe\xff"):
        return raw[2:].decode("utf-16-be", "replace")
    if raw.startswith(b"\xff\xfe"):
        return raw[2:].decode("utf-16-le", "replace")
    text = raw.decode("latin-1")
    for code, repl in _LIGATURES.items():
        text = text.replace(chr(code), repl)
    return text


def content_text(streams):
    """Convert content streams to plain text lines (approximate layout).

    Text at the same Y position stays on one line (table cells are joined),
    while a Y change starts a new line.
    """
    lines, current = [], []
    y, leading, text_y = 0.0, 0.0, None

    def flush():
        text = "".join(current).strip()
        if text:
            lines.append(text)
        del current[:]

    def append_text(text):
        if current and not current[-1].endswith(" "):
            current.append(" ")
        current.append(text)

    for stream in streams:
        stack, arr, in_arr = [], [], False
        y, text_y = 0.0, None
        for kind, value in _tokens(stream):
            if kind == "arr_start":
                in_arr, arr = True, []
            elif kind == "arr_end":
                in_arr = False
                stack.append(("arr", arr))
            elif in_arr:
                arr.append((kind, value))
            else:
                stack.append((kind, value))
            if kind != "op":
                continue
            op = value
            nums = [v for t, v in stack if t == "num"]
            if op == b"TL":
                if nums:
                    leading = nums[-1]
            elif op in (b"Td", b"TD"):
                if op == b"TD" and len(nums) >= 2:
                    leading = -nums[1]
                if len(nums) >= 2:
                    y += nums[1]
            elif op == b"Tm":
                if len(nums) >= 6:
                    y = nums[5]
            elif op == b"T*":
                y -= leading
            elif op in (b"Tj", b"TJ", b"'", b'"'):
                if op in (b"'", b'"'):
                    y -= leading
                    flush()
                    text_y = None
                if text_y is None:
                    text_y = y
                elif abs(y - text_y) > 1.5:
                    flush()
                    text_y = y
                operand = next((v for t, v in reversed(stack)
                                if t in ("str", "arr")), None)
                if isinstance(operand, bytes):
                    append_text(_decode_string(operand))
                elif op == b"TJ" and isinstance(operand, list):
                    if current and not current[-1].endswith(" "):
                        current.append(" ")
                    for t, v in operand:
                        if t == "str":
                            # Glyphs inside one TJ array belong to the same word.
                            current.append(_decode_string(v))
                        elif t == "num" and v < -140:
                            current.append(" ")
            elif op == b"ET":
                flush()
                text_y = None
            del stack[:]
        flush()
    return "\n".join(lines)


LAST_FIXES = []


def _normalize_fragments(text):
    """Join glyph fragments caused by baseline shifts in the source PDF."""
    fixes = []
    pairs = (("bytes in\nclrip[", "bytes in clrip["),
             ("seteipnum\nle", "seteipnum le"),
             ("seteipnum\nbe", "seteipnum be"))
    for old, new in pairs:
        count = text.count(old)
        if count:
            fixes.append({"rule": old.replace("\n", "\\n"), "applied": count})
            text = text.replace(old, new)
    LAST_FIXES[:] = fixes
    return text


def extract(path):
    """Return (text, page_count). Every page gets a marker, even if empty."""
    with open(path, "rb") as fh:
        data = fh.read()
    if not data.startswith(b"%PDF"):
        raise PdfLiteError("不是 PDF 文件（缺少 %%PDF 头）")
    objects = _load_objects(data)
    pages = [obj["dict"] for obj in objects.values()
             if b"/Type" in obj["dict"] and
             re.search(rb"/Type\s*/Page(?![sA-Za-z])", obj["dict"])]
    if not pages:
        raise PdfLiteError("未找到 /Type /Page 页面对象（可能加密或不支持的对象流）")
    parts = []
    for idx, page in enumerate(pages, 1):
        text = content_text(_content_objects(objects, page))
        parts.append("=== PAGE %s ===\n%s" % (idx, text))
    return _normalize_fragments("\n\n".join(parts)), len(pages)
