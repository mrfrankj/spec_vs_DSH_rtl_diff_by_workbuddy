"""Deterministic diff-report generator: one model -> many formats.

All formats are pure projections of spec_rtl_diff_model.json, produced by this
deterministic generator (never written separately by the AI), so results,
difference list, Markdown and HTML cannot drift apart. Same model -> byte-identical.
"""
import json
import os

from .common import ToolResult, dump_json, write_text, md, sha256_text


def _json_schema(model):
    return {
        "$schema": "http://json-schema.org/draft-07/schema#",
        "title": "Spec vs RTL Difference Result",
        "type": "object",
        "required": ["schema_id", "source", "spec_facts", "rtl_facts",
                     "comparisons", "checks", "differences"],
        "properties": {
            "schema_id": {"type": "string", "const": "spec_rtl_diff_v1"},
            "source": {"type": "object"},
            "assumptions": {"type": "object"},
            "spec_facts": {"type": "array"},
            "rtl_facts": {"type": "array"},
            "comparisons": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["id", "status", "kind"],
                    "properties": {
                        "id": {"type": "string"},
                        "label": {"type": "string"},
                        "kind": {"type": "string"},
                        "status": {"type": "string",
                                   "enum": ["MATCH", "VALUE_DIFF",
                                            "MISSING_IN_RTL", "EXTRA_IN_RTL",
                                            "NOT_FOUND"]},
                    },
                },
            },
            "checks": {"type": "array"},
            "differences": {"type": "array"},
            "potential_bugs": {"type": "array"},
            "three_way": {"type": "object"},
        },
    }


def _head_lines(model, constraint):
    src = model.get("source") or {}
    counts = constraint.get("counts") or {}
    return [
        "# Spec 与 RTL 差异报告", "",
        "> 所有结论来自唯一 `spec_rtl_diff_model.json`，由确定性生成器投影到各格式。",
        "> 权威基准：spec 文档（PDF/DOCX/MD/txt）；比对对象：RTL 代码；配套文档仅作实现选择佐证。", "",
        "## 摘要", "",
        "- 差异结论：**%s**" % constraint.get("status", "unknown"),
        "- spec：`%s`（%s，%s 页）" % (src.get("spec", ""),
                                     src.get("spec_backend", "?"),
                                     src.get("spec_pages", 0)),
        "- RTL 代码文件：**%s** 份；配套文档：**%s** 份；实现选择假设：**%s** 项" %
        (src.get("rtl_file_count", 0), len(src.get("companion_files", [])),
         len(src.get("assumption_keys", []))),
        "- 比对概念：**%s** 项；匹配：**%s**；差异：**%s**（错误 %s / 警告 %s）" %
        (counts.get("total_concepts", 0), counts.get("matched", 0),
         counts.get("differences", 0), counts.get("errors", 0),
         counts.get("warnings", 0)),
        "- **RTL 潜在 bug：%s 处**（spec 明确要求却与 RTL 不一致/缺失；实现选择与尚未确认的推断不计入）" %
        len(model.get("potential_bugs", []) or []), "",
    ]


def _concept_lines(model):
    lines = ["## 概念逐项对照", "",
             "| 概念 | 类别 | 结论 | spec 值 | RTL 值 | spec 出处 | RTL 出处 |",
             "|---|---|---|---|---|---|---|"]
    for c in model.get("comparisons", []):
        s = c.get("spec") or {}
        r = c.get("rtl") or {}
        lines.append("| %s | %s | %s | %s | %s | %s | %s |" % (
            md(c.get("label")), md(c.get("kind")), md(c.get("status")),
            md(str(s.get("value", "")) or "-"), md(str(r.get("value", "")) or "-"),
            md(s.get("ref", "") or "-"), md(r.get("ref", "") or "-")))
    lines.append("")
    return lines


def _logic_lines(model):
    """逐 RTL 文件代码逻辑 ↔ spec 描述逐项对应（需求：详细列出对应关系）。"""
    items = model.get("logic_correspondence", []) or []
    n_files = len(set((it.get("file") or "") for it in items if it.get("file")))
    lines = ["## %s 份 RTL 代码逻辑与 Spec 描述对应明细" % n_files, "",
             "> 逐文件列出 RTL 代码逻辑、spec 权威描述与双出处（spec 标 PAGE，RTL 标 FILE:行号）；"
             "取值不一致（偏移/数量）另见上节。结论可由两份落盘文本逐字复算。", ""]
    if not items:
        lines.append("（未配置代码逻辑对应规则）")
        lines.append("")
        return lines
    by_file = {}
    order = []
    for it in items:
        f = it.get("file", "(未知文件)") or "(未知文件)"
        if f not in by_file:
            by_file[f] = []
            order.append(f)
        by_file[f].append(it)
    labels = {"MATCH": "一致", "VALUE_DIFF": "不一致（bug）", "NOT_FOUND": "证据不足"}
    for f in order:
        lines.append("### `%s`" % f)
        lines.append("")
        lines.append("| 代码逻辑 | Spec 描述（出处） | RTL 实现证据（出处） | 结论 |")
        lines.append("|---|---|---|---|")
        for it in by_file[f]:
            s = it.get("spec") or {}
            rt = it.get("rtl") or {}
            lines.append("| %s | %s（%s） | %s（%s） | %s |" % (
                md(it.get("logic", it.get("id"))),
                md(s.get("value", "") or "见 %s" % it.get("spec_section", "")),
                md(s.get("ref", "") or it.get("spec_section", "")),
                md(rt.get("value", "") or "见对应代码"),
                md(rt.get("ref", "") or it.get("module", "")),
                labels.get(it.get("status"), md(it.get("status")))))
            if it.get("status") == "VALUE_DIFF" and it.get("detail"):
                lines.append("")
                lines.append("> **为何不一致**：%s" % md(it.get("detail")))
        lines.append("")
    return lines


def _diff_lines(model):
    lines = ["## 差异清单", "",
             "| 概念 | 状态 | 级别 | 分类 | 差异说明 |",
             "|---|---|---|---|---|"]
    diffs = model.get("differences", [])
    if not diffs:
        lines.append("| （无） | - | - | - | 未发现差异 |")
    else:
        for d in diffs:
            lines.append("| %s | %s | %s | %s | %s |" % (
                md(d.get("label")), md(d.get("status")), md(d.get("severity")),
                md(d.get("classification_label")), md(d.get("detail"))))
    lines.append("")
    return lines


def _bug_lines(model):
    """RTL potential bugs, deterministically projected from the model."""
    bugs = model.get("potential_bugs", []) or []
    lines = ["## RTL 潜在 bug（spec 明确要求却不一致/缺失）", ""]
    if not bugs:
        lines.append("> 未检出 RTL 潜在 bug。已声明的实现选择、尚未确认的推断均不计入。")
        lines.append("")
        return lines
    lines += ["> 每条均为 spec 明确要求却与 RTL 不一致或缺失，spec 为权威基准；",
              "> 已由配套文档声明的实现选择、RTL 有而 spec 未声明的推断不计入。", "",
              "| 概念 | 状态 | 差异说明 | spec 出处 | RTL 出处 |",
              "|---|---|---|---|---|"]
    for b in bugs:
        lines.append("| %s（`%s`） | %s | %s | %s | %s |" % (
            md(b.get("label", "-")), b.get("id", "-"), md(b.get("status", "-")),
            md(b.get("detail", "")), md(b.get("spec_ref", "") or "-"),
            md(b.get("rtl_ref", "") or "-")))
    lines.append("")
    return lines


def _verbatim_lines(model):
    lines = ["## 原文证据（逐字）", ""]
    for d in model.get("differences", []):
        lines.append("### %s — %s" % (d.get("id"), d.get("status")))
        s = d.get("spec") or {}
        r = d.get("rtl") or {}
        lines.append("- spec[%s]：%s" % (s.get("ref", ""), md(s.get("verbatim", ""))))
        lines.append("- RTL[%s]：%s" % (r.get("ref", ""), md(r.get("verbatim", ""))))
        lines.append("")
    return lines


def _render_md(model, constraint):
    return "\n".join(_head_lines(model, constraint) +
                     _logic_lines(model) +
                     _concept_lines(model) + _diff_lines(model) +
                     _bug_lines(model) + _verbatim_lines(model)) + "\n"


def _esc(text):
    return (str(text).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def _render_html(model, constraint):
    parts = ["<!DOCTYPE html><html lang=\"zh-CN\"><head><meta charset=\"utf-8\">",
             "<title>Spec 与 RTL 差异报告</title></head><body>",
             "<h1>Spec 与 RTL 差异报告</h1>",
             "<p>由确定性生成器从 spec_rtl_diff_model.json 投影生成，请勿手工编辑。</p>",
             "<h2>摘要</h2>",
             "<p>差异结论：<b>%s</b>；差异 %s 条</p>" %
             (_esc(constraint.get("status")), len(model.get("differences", [])))]
    logic_items = model.get("logic_correspondence", []) or []
    n_files = len(set((it.get("file") or "") for it in logic_items if it.get("file")))
    parts += ["<h2>%s 份 RTL 代码逻辑与 Spec 描述对应明细</h2>" % n_files,
              "<p>逐文件列出 RTL 代码逻辑、spec 权威描述与双出处；结论可由落盘文本逐字复算。</p>"]
    by_file = {}
    for it in logic_items:
        by_file.setdefault(it.get("file", "(未知文件)"), []).append(it)
    for f, its in by_file.items():
        parts.append("<h3>%s</h3>" % _esc(f))
        parts.append("<table border=\"1\"><tr><th>代码逻辑</th><th>Spec 描述（出处）</th>"
                     "<th>RTL 实现证据（出处）</th><th>结论</th></tr>")
        for it in its:
            s = it.get("spec") or {}
            rt = it.get("rtl") or {}
            parts.append("<tr><td>%s</td><td>%s (%s)</td><td>%s (%s)</td><td>%s</td></tr>" % (
                _esc(it.get("logic", it.get("id"))),
                _esc(s.get("value", "") or it.get("spec_section", "")),
                _esc(s.get("ref", "")), _esc(rt.get("value", "") or it.get("module", "")),
                _esc(rt.get("ref", "")), _esc(it.get("status"))))
        parts.append("</table>")
    parts += ["<h2>概念逐项对照（偏移/存在性）</h2>",
              "<table border=\"1\"><tr><th>概念</th><th>结论</th><th>spec 值</th><th>RTL 值</th></tr>"]
    for c in model.get("comparisons", []):
        s = c.get("spec") or {}
        r = c.get("rtl") or {}
        parts.append("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
            _esc(c.get("label")), _esc(c.get("status")),
            _esc(s.get("value", "")), _esc(r.get("value", ""))))
    parts.append("</table><h2>差异清单</h2>")
    parts.append("<table border=\"1\"><tr><th>概念</th><th>状态</th><th>级别</th><th>分类</th><th>说明</th></tr>")
    for d in model.get("differences", []):
        parts.append("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
            _esc(d.get("label")), _esc(d.get("status")), _esc(d.get("severity")),
            _esc(d.get("classification_label")), _esc(d.get("detail"))))
    parts.append("</table></body></html>")
    return "\n".join(parts) + "\n"


def generate(state, out_dir):
    model = state.get("model")
    if not model:
        return ToolResult("ERROR 硬性门禁：必须先 build_model", {}, False)
    constraint = state.get("constraint_result") or {}
    gcfg = state.get("generator_cfg", {})
    formats = gcfg.get("formats") or ["json", "schema", "results", "diff", "md", "html"]
    names = dict(gcfg.get("outputs", {}))
    defaults = {
        "json": "spec_rtl_diff_model.json",
        "schema": "spec_rtl_diff_schema.json",
        "results": "DIFF_RESULTS.md",
        "diff": "DIFFERENCES.md",
        "md": "SPEC_RTL_DIFF_REPORT.md",
        "html": "SPEC_RTL_DIFF_REPORT.html",
    }
    for key, val in defaults.items():
        names.setdefault(key, val)

    results_text = "\n".join(_head_lines(model, constraint) +
                             _logic_lines(model) +
                             _concept_lines(model) + _diff_lines(model) +
                             _bug_lines(model)) + "\n"
    diff_text = "\n".join(["# 差异清单", "",
                           "- 差异结论：**%s**" % constraint.get("status", "unknown"),
                           "- 差异总数：%s" % len(model.get("differences", [])),
                           "- RTL 潜在 bug：%s 处" %
                           len(model.get("potential_bugs", []) or []), ""] +
                          _logic_lines(model) +
                          _diff_lines(model)[2:] + _bug_lines(model) +
                          _verbatim_lines(model)) + "\n"

    renderers = {
        "json": lambda m: json.dumps(m, ensure_ascii=False, indent=2) + "\n",
        "schema": lambda m: json.dumps(_json_schema(m), ensure_ascii=False, indent=2) + "\n",
        "results": lambda m: results_text,
        "diff": lambda m: diff_text,
        "md": lambda m: _render_md(m, constraint),
        "html": lambda m: _render_html(m, constraint),
    }
    written = []
    for fmt in formats:
        if fmt not in renderers or fmt not in names:
            continue
        path = os.path.join(out_dir, names[fmt])
        write_text(path, renderers[fmt](model))
        written.append(names[fmt])
    if "schema" not in formats:
        write_text(os.path.join(out_dir, names["schema"]),
                   renderers["schema"](model))
        written.append(names["schema"])

    generation = {
        "schema_id": model.get("schema_id"),
        "generated_by": "deterministic_generator",
        "single_source": "spec_rtl_diff_model.json",
        "formats": written,
        "diff_status": constraint.get("status"),
        "model_sha256": sha256_text(json.dumps(model, ensure_ascii=False, sort_keys=True)),
        "deterministic": gcfg.get("deterministic", True),
    }
    state["generation"] = generation
    return ToolResult("确定性生成器已从单一模型产出 %s 个格式：%s" %
                      (len(written), ", ".join(written)),
                      {"generation": generation})
