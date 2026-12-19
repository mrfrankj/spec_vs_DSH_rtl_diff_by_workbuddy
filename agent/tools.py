"""Seven ReAct tools with hard gates enforced by the program, not the model."""
import os

from .common import ToolResult, dump_json
from . import loader, modeler, checker, validator, generator, renderers


def load_inputs(state, out_dir):
    return loader.load_inputs(state, out_dir)


def build_model(state, out_dir):
    if "upstream_data" not in state and "spec_text" not in state:
        return ToolResult("ERROR 硬性门禁：必须先 load_inputs", {}, False)
    return modeler.build_model(state, out_dir)


def check_constraints(state, out_dir):
    if "model" not in state:
        return ToolResult("ERROR 硬性门禁：必须先 build_model", {}, False)
    return checker.check_model(state, out_dir)


def validate(state, out_dir):
    if "constraint_result" not in state:
        return ToolResult("ERROR 硬性门禁：必须先 check_constraints", {}, False)
    return validator.validate(state, out_dir)


def generate(state, out_dir):
    if state.get("validation", {}).get("status") != "PASS":
        return ToolResult("ERROR 硬性门禁：validate 未 PASS，禁止生成", {}, False)
    return generator.generate(state, out_dir)


def render_report(state, out_dir):
    if not state.get("generation"):
        return ToolResult("ERROR 硬性门禁：必须先 generate", {}, False)
    return renderers.render_markdown(state, out_dir)


def write_reports(state, out_dir):
    if not state.get("_rendered"):
        return ToolResult("ERROR 硬性门禁：必须先 render_report", {}, False)
    if not state.get("generation"):
        return ToolResult("ERROR 硬性门禁：必须先 generate", {}, False)
    llm = state.get("llm", {})
    llm["reasoning_captured"] = any(
        bool(i.get("reasoning")) for i in state.get("_interactions", []))
    llm["usage"] = state.get("llm", {}).get("usage", {})
    model = state.get("model", {})
    constraint = state.get("constraint_result", {})
    manifest = {
        "inputs": state.get("source_meta", {}),
        "model": {
            "schema_id": model.get("schema_id"),
            "spec_facts": len(model.get("spec_facts", [])),
            "rtl_facts": len(model.get("rtl_facts", [])),
            "concepts": len(model.get("comparisons", [])),
            "differences": len(model.get("differences", [])),
        },
        "potential_bugs": {
            "count": len(model.get("potential_bugs", []) or []),
            "items": model.get("potential_bugs", []) or [],
            "note": "spec 明确要求却与 RTL 不一致/缺失才计为 RTL bug；已声明的实现选择与尚未确认的推断不计入。",
        },
        "logic_correspondence": {
            "note": "逐 RTL 文件列出代码逻辑与 spec 描述对应（带双出处），取自唯一模型 logic_correspondence。",
            "items": model.get("logic_correspondence", []) or [],
            "points": (constraint.get("counts") or {}).get("logic_points", 0),
            "files": (constraint.get("counts") or {}).get("logic_files", 0),
            "violations": (constraint.get("counts") or {}).get("logic_violations", 0),
        },
        "checks": (constraint.get("counts") or {}),
        "diff_status": constraint.get("status"),
        "validation": state.get("validation", {}),
        "generation": state.get("generation", {}),
        "llm": llm,
        "server_project_root": state.get("server_project_root", ""),
        "classification_labels": state.get("labels", {}),
        "outputs": [
            "spec_rtl_diff_model.json", "spec_rtl_diff_schema.json",
            "DIFF_RESULTS.md", "DIFFERENCES.md",
            "SPEC_RTL_DIFF_REPORT.md", "SPEC_RTL_DIFF_REPORT.html",
            "validation.json", "VALIDATION_REPORT.md",
            "AGENT_TRACE.md", "LLM_INTERACTION_LOG.md", "manifest.json",
        ],
    }
    dump_json(os.path.join(out_dir, "manifest.json"), manifest)
    state["_reported"] = True
    return ToolResult("清单已写入：manifest.json（%s 个产物）" %
                      len(manifest["outputs"]))
