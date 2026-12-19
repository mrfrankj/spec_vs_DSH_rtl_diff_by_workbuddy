"""Report renderer for the spec-vs-RTL diff agent (deterministic).

Single rendering path: the human-facing SPEC_RTL_DIFF_REPORT.md / .html are
produced by generator._render_md / _render_html from the one model, so they
cannot drift from DIFF_RESULTS / DIFFERENCES and always carry the full
per-file code-logic ↔ spec correspondence. The generator's other formats
(json/schema/results/diff) are written by generate itself.
"""
import os

from .common import ToolResult, write_text
from . import generator


def render_markdown(state, out_dir):
    if state.get("validation", {}).get("status") != "PASS":
        return ToolResult("ERROR 硬性门禁：validate 未 PASS，禁止渲染", {}, False)
    model = state.get("model") or {}
    constraint = state.get("constraint_result") or {}
    # 唯一渲染函数：与 DIFF_RESULTS / DIFFERENCES 同源于同一模型，
    # 逐文件代码逻辑对应、差异清单、bug 清单与逐字证据一次成型。
    md_text = generator._render_md(model, constraint)
    html_text = generator._render_html(model, constraint)
    write_text(os.path.join(out_dir, "SPEC_RTL_DIFF_REPORT.md"), md_text)
    write_text(os.path.join(out_dir, "SPEC_RTL_DIFF_REPORT.html"), html_text)
    state["_rendered"] = True
    return ToolResult(
        "Spec 与 RTL 差异报告已渲染（md/html 同一渲染函数，含 %s 条代码逻辑对应、覆盖 %s 份 RTL）" %
        (len(model.get("logic_correspondence", []) or []),
         len(set((i.get("file") or "") for i in
                 (model.get("logic_correspondence", []) or [])))))
