"""Shared helpers: ToolResult and deterministic text/JSON writers (Python 3.6)."""
import hashlib
import json
import os


class ToolResult(object):
    def __init__(self, summary, data=None, ok=True):
        self.summary = summary
        self.data = data or {}
        self.ok = bool(ok)


def write_text(path, text):
    parent = os.path.dirname(path) or "."
    if not os.path.isdir(parent):
        os.makedirs(parent)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def dump_json(path, obj):
    write_text(path, json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def md(text):
    """Escape a value for use inside a Markdown table cell."""
    return (text or "").replace("|", "\\|").replace("\n", " ").replace("\r", " ")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
