#!/usr/bin/env python3
"""Open the generated spec-vs-RTL difference reports with the platform viewer.

Standard library only (``webbrowser`` + ``urllib``), so this works unchanged on
CentOS 8.5 and Windows 11 without installing any tool.  A missing GUI viewer
never changes the agent exit code: the path is printed so the file can still be
opened manually.

Before launching, each file is checked/repaired so it is genuinely readable:
UTF-8 with BOM (Windows editors otherwise may guess GBK and show mojibake) and
no invisible control characters.  The interaction diary is the sole exception:
it stays byte-identical to stdout, so no BOM and no escaping are applied to it.

The result-file list is configuration-driven (``runtime.open_output_files`` in
config/agent_config.json); changing it needs no code change.
"""
import codecs
import os
import urllib.request
import webbrowser

# spec 与 RTL 的全部差异报告（html / md）；可由 runtime.open_output_files 覆盖。
DEFAULT_RESULT_FILES = ("SPEC_RTL_DIFF_REPORT.html", "SPEC_RTL_DIFF_REPORT.md")
UTF8_BOM = codecs.BOM_UTF8


def file_url(path):
    """Return a file:// URL usable by webbrowser on both POSIX and Windows."""
    return "file://" + urllib.request.pathname2url(os.path.abspath(path))


def escape_controls(text, keep_whitespace=True):
    """把不可见控制字符转为可见的 \\xNN，避免查看器显示成乱码方块。"""
    out = []
    for ch in text or "":
        code = ord(ch)
        if keep_whitespace and ch in "\n\r\t":
            out.append(ch)
        elif code < 32 or code == 127:
            out.append("\\x%02x" % code)
        else:
            out.append(ch)
    return "".join(out)


def ensure_readable(path, escape=False, add_bom=True):
    """确保文件以 UTF-8(+BOM) 可读落盘；返回 False 表示编码无法识别。

    ``escape=True`` 把控制字符转成可见转义；``add_bom=False`` 用于必须与
    stdout 逐字一致而不允许额外字节的交互日记。
    """
    with open(path, "rb") as fh:
        raw = fh.read()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = raw.decode("gbk")
        except UnicodeDecodeError:
            return False
    changed = False
    if escape:
        cleaned = escape_controls(text)
        if cleaned != text:
            text, changed = cleaned, True
    if add_bom != raw.startswith(UTF8_BOM):
        changed = True
    if changed:
        with open(path, "w", encoding="utf-8-sig" if add_bom else "utf-8",
                  newline="\n") as fh:
            fh.write(text)
    return True


def open_result_files(out_dir, names=None, launcher=None, enabled=True):
    """打开前保证每个结果文件可读、无乱码，并返回实际打开的路径。

    ``launcher`` 是接收本地路径并返回成功与否的可调用对象；测试注入假启动器，
    不会真的弹出查看器。``enabled=False`` 完全关闭自动打开（自动化/CI）。
    """
    if not enabled:
        return []
    if names is None:
        names = DEFAULT_RESULT_FILES
    launch = launcher or (lambda path: webbrowser.open(file_url(path)))
    opened = []
    for name in names:
        name = name.replace("/", os.sep)
        path = os.path.join(out_dir, name)
        if not os.path.isfile(path):
            continue
        # 交互日记须与 stdout 逐字一致，不能写入 BOM、也不能转义控制字符；
        # 其余结果文件（含差异报告 html/md）带 BOM 且转义不可见控制字符，
        # 确保 Windows 编辑器下中文可读、无乱码方块。
        add_bom = name != "LLM_INTERACTION_LOG.md"
        if not ensure_readable(path, escape=add_bom, add_bom=add_bom):
            print("提示：结果文件 %s 编码无法识别，已跳过打开" % path)
            continue
        try:
            done = bool(launch(path))
        except Exception:
            done = False
        if done:
            opened.append(path)
        else:
            print("提示：无法自动打开结果文件 %s，请手动查看" % path)
    return opened
