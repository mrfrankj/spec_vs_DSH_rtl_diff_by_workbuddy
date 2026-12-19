"""Read-only loader: spec document (PDF/DOCX/HTML/MD/txt) + RTL code + companion docs.

Everything is read-only; no source file is ever modified. Spec text is extracted
with stdlib readers only (no pdftotext/pypdf). RTL files are collected from a
user-specified directory in deterministic (sorted) order.
"""
import fnmatch
import os

from .common import ToolResult, sha256_file
from . import readers


def _collect_rtl(rtl_path, extensions):
    """Return sorted list of RTL files (file paths). Accept a file or a dir."""
    if os.path.isfile(rtl_path):
        if os.path.splitext(rtl_path)[1].lower() in extensions:
            return [rtl_path]
        return []
    found = []
    if os.path.isdir(rtl_path):
        for root, dirs, files in os.walk(rtl_path):
            dirs[:] = sorted(d for d in dirs if d != "__pycache__")
            for name in sorted(files):
                if os.path.splitext(name)[1].lower() in extensions:
                    found.append(os.path.join(root, name))
    return sorted(found)


def _collect_companion(companion_dir, patterns, spec_path, rtl_path):
    """Return sorted companion files (excluding spec and RTL code files)."""
    out = []
    if not companion_dir or not os.path.isdir(companion_dir):
        return out
    spec_abs = os.path.abspath(spec_path) if spec_path else ""
    rtl_abs = os.path.abspath(rtl_path) if rtl_path else ""
    for root, dirs, files in os.walk(companion_dir):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for name in sorted(files):
            if not any(fnmatch.fnmatch(name, pat) for pat in patterns):
                continue
            full = os.path.join(root, name)
            abs_full = os.path.abspath(full)
            if abs_full == spec_abs or abs_full == rtl_abs:
                continue
            # skip RTL sources even if a pattern accidentally matches
            if os.path.splitext(name)[1].lower() in (".sv", ".svh", ".v", ".vh"):
                continue
            out.append(full)
    return sorted(out)


def _read_text(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def _strip_comments(text):
    """Blank out // and /* */ comments, keeping every offset and newline.

    A commented-out definition is not an implementation. Blanking (instead of
    deleting) keeps character offsets identical to the original text so page /
    FILE:line refs and verbatim evidence remain exact. String literals are kept
    intact so that "//" inside a string is not mistaken for a comment.
    """
    out = []
    i = 0
    n = len(text)
    in_line = False
    in_block = False
    in_string = False
    while i < n:
        c = text[i]
        if in_line:
            if c == "\n":
                out.append("\n")
                in_line = False
            else:
                out.append(" ")
            i += 1
            continue
        if in_block:
            if c == "*" and i + 1 < n and text[i + 1] == "/":
                out.append(" ")
                out.append(" ")
                i += 2
                in_block = False
                continue
            out.append("\n" if c == "\n" else " ")
            i += 1
            continue
        if in_string:
            out.append(c)
            if c == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if c == '"':
                in_string = False
            i += 1
            continue
        if c == '"':
            in_string = True
            out.append(c)
            i += 1
            continue
        if c == "/" and i + 1 < n and text[i + 1] == "/":
            out.append(" ")
            out.append(" ")
            i += 2
            in_line = True
            continue
        if c == "/" and i + 1 < n and text[i + 1] == "*":
            out.append(" ")
            out.append(" ")
            i += 2
            in_block = True
            continue
        out.append(c)
        i += 1
    return "".join(out)


def _parse_assumptions(text):
    """Parse KEY = value lines from companion *.txt files; return {key: value}."""
    out = {}
    for line in (text or "").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        value = value.split("#", 1)[0].strip()
        key = key.strip()
        if key and value:
            out[key] = value
    return out


def load_inputs(state, out_dir):
    spec_path = state.get("spec_path", "")
    rtl_path = state.get("rtl_path", "")
    companion_dir = state.get("companion_dir", "")
    if not spec_path or not os.path.isfile(spec_path):
        return ToolResult("ERROR spec 文档不存在：%s" % spec_path, {}, False)
    if not rtl_path or not (os.path.isfile(rtl_path) or os.path.isdir(rtl_path)):
        return ToolResult("ERROR RTL 代码路径不存在：%s" % rtl_path, {}, False)

    try:
        spec_text, reader_meta = readers.read_spec(spec_path)
    except Exception as exc:
        return ToolResult("ERROR spec 文本抽取失败：%s" % exc, {}, False)
    if not spec_text or not spec_text.strip():
        return ToolResult("ERROR spec 文档无可抽取文本（扫描版需 OCR，本 Agent 不支持）：%s" %
                          spec_path, {}, False)

    ext_list = state.get("rtl_extensions") or (".sv", ".svh", ".v", ".vh")
    rtl_files = _collect_rtl(rtl_path, tuple(ext_list))
    if not rtl_files:
        return ToolResult("ERROR RTL 目录无代码文件（%s）：%s" %
                          (", ".join(ext_list), rtl_path), {}, False)
    # Deterministic concatenation with file markers for accurate refs.
    rtl_parts = []
    rtl_docs = []
    for rel in rtl_files:
        text = _read_text(rel)
        marker = "=== FILE %s ===" % rel.replace("\\", "/")
        rtl_parts.append(marker + "\n" + text)
        rtl_docs.append({"path": rel.replace("\\", "/"),
                         "bytes": len(text.encode("utf-8")),
                         "sha256": sha256_file(rel)})
    rtl_source = "\n\n".join(rtl_parts)
    # Comments are not implementation. Keep the original text for verbatim
    # evidence and a length-preserving blanked copy for fact extraction.
    rtl_code = _strip_comments(rtl_source)

    companion_files = _collect_companion(
        companion_dir, state.get("companion_patterns") or [], spec_path, rtl_path)
    companion_docs = []
    assumptions = {}
    for rel in companion_files:
        text = _read_text(rel)
        companion_docs.append({"path": rel.replace("\\", "/"),
                               "bytes": len(text.encode("utf-8")),
                               "sha256": sha256_file(rel)})
        if os.path.splitext(rel)[1].lower() == ".txt":
            for key, value in _parse_assumptions(text).items():
                assumptions[key] = value

    hashes = {"spec": sha256_file(spec_path)}
    for doc in rtl_docs:
        hashes["rtl:" + doc["path"]] = doc["sha256"]
    for doc in companion_docs:
        hashes["companion:" + doc["path"]] = doc["sha256"]

    state.update({
        "spec_text": spec_text,
        "spec_path": spec_path,
        "reader_meta": reader_meta,
        "rtl_path": rtl_path,
        "rtl_files": rtl_files,
        "rtl_source": rtl_source,
        "rtl_code": rtl_code,
        "rtl_docs": rtl_docs,
        "companion_dir": companion_dir,
        "companion_docs": companion_docs,
        "assumptions": assumptions,
        "source_hashes": hashes,
        "source_meta": {
            "spec": spec_path,
            "spec_backend": reader_meta.get("backend", ""),
            "spec_pages": reader_meta.get("pages", 0),
            "spec_sections": reader_meta.get("sections", 0),
            "rtl": rtl_path,
            "rtl_files": [d["path"] for d in rtl_docs],
            "rtl_file_count": len(rtl_docs),
            "companion_dir": companion_dir,
            "companion_files": [d["path"] for d in companion_docs],
            "assumption_keys": sorted(assumptions.keys()),
            "sha256": hashes,
        },
    })
    return ToolResult(
        "输入加载完成：spec %s（%s，%s 页，%s 字符）；RTL %s 份代码文件；配套文档 %s 份；实现选择假设 %s 项" %
        (os.path.basename(spec_path), reader_meta.get("backend", "?"),
         reader_meta.get("pages", 0), len(spec_text), len(rtl_docs),
         len(companion_docs), len(assumptions)),
        {"source_meta": state["source_meta"]})
