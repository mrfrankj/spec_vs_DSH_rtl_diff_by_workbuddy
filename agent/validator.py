"""Hard validation for the text-diff model (a detected difference is a normal result)."""
import os

from .common import ToolResult, dump_json, write_text


def validate(state, out_dir):
    model = state.get("model")
    constraint = state.get("constraint_result")
    if not model or not constraint:
        return ToolResult("ERROR 硬性门禁：必须先 build_model 与 check_constraints", {}, False)
    errors = []
    warnings = []
    rules = state.get("rule_cfg", {}) or {}
    labels = set(state.get("labels", {}).values())

    if model.get("schema_id") != "spec_rtl_diff_v1":
        errors.append("模型 schema 不符：%s" % model.get("schema_id"))
    if not model.get("comparisons"):
        errors.append("差异模型为空：无任何比对概念")
    if not isinstance(model.get("differences"), list):
        errors.append("差异清单不是合法列表")
    if not isinstance(model.get("checks"), list):
        errors.append("检查结果不是合法列表")
    if not isinstance(model.get("spec_facts"), list) or not model.get("spec_facts"):
        errors.append("spec 事实列表为空（无法建立权威基准）")
    if not isinstance(model.get("rtl_facts"), list) or not model.get("rtl_facts"):
        errors.append("RTL 事实列表为空（无法比对）")
    for d in model.get("differences", []):
        if not d.get("id"):
            errors.append("差异缺少概念 id")
        if rules.get("require_spec_ref", True) and d.get("status") == "MISSING_IN_RTL" \
                and not d.get("spec_ref"):
            warnings.append("差异 %s 缺 spec 出处" % d.get("id"))
        if rules.get("require_rtl_ref", True) and d.get("status") == "EXTRA_IN_RTL" \
                and not d.get("rtl_ref"):
            warnings.append("差异 %s 缺 RTL 出处" % d.get("id"))
        if d.get("classification_label") and d.get("classification_label") not in labels:
            warnings.append("差异 %s 三分法标签异常" % d.get("id"))
    for key in ("spec_requirement", "implementation_choice", "unconfirmed_inference"):
        if key not in (model.get("three_way") or {}):
            errors.append("三分法缺少分类：%s" % key)
    # RTL 潜在 bug 必须是从三分法的规格要求类确定性派生的合法子集。
    bugs = model.get("potential_bugs")
    if not isinstance(bugs, list):
        errors.append("RTL 潜在 bug 清单不是合法列表")
    else:
        spec_reqs = (model.get("three_way") or {}).get("spec_requirement") or []
        bug_ids = set(b.get("id") for b in bugs)
        spec_req_ids = set(d.get("id") for d in spec_reqs)
        if not bug_ids.issubset(spec_req_ids):
            errors.append("RTL 潜在 bug 含非规格要求类差异")
        for d in model.get("differences", []):
            expect = d.get("id") in bug_ids
            if "potential_bug" in d and bool(d["potential_bug"]) != expect:
                errors.append("差异 %s 的潜在 bug 标记不一致" % d.get("id"))

    result = {
        "status": "FAIL" if errors else "PASS",
        "profile": "spec_rtl_diff_v1",
        "diff_status": constraint.get("status", "unknown"),
        "errors": errors,
        "warnings": warnings,
        "counts": {
            "concepts": len(model.get("comparisons", [])),
            "spec_facts": len(model.get("spec_facts", [])),
            "rtl_facts": len(model.get("rtl_facts", [])),
            "differences": len(model.get("differences", [])),
            "errors_found": (constraint.get("counts") or {}).get("errors", 0),
            "warnings_found": (constraint.get("counts") or {}).get("warnings", 0),
        },
        "classification_labels": state.get("labels", {}),
    }
    state["validation"] = result
    dump_json(os.path.join(out_dir, "validation.json"), result)
    lines = ["# 硬性校验报告", "",
             "- 状态：**%s**" % result["status"],
             "- 文本差异结论：**%s**" % result["diff_status"],
             "- 结构错误：%s；警告：%s" % (len(errors), len(warnings)),
             "- 检出差异：%s（错误 %s / 警告 %s）" %
             (result["counts"]["differences"], result["counts"]["errors_found"],
              result["counts"]["warnings_found"]), ""]
    if errors:
        lines += ["## 结构错误", ""] + ["- %s" % e for e in errors] + [""]
    if warnings:
        lines += ["## 警告", ""] + ["- %s" % w for w in warnings] + [""]
    write_text(os.path.join(out_dir, "VALIDATION_REPORT.md"), "\n".join(lines))
    return ToolResult("校验 %s：差异=%s，结构错误 %s%s" %
                      (result["status"], result["diff_status"], len(errors),
                       ("；" + errors[0]) if errors else ""),
                      result, ok=result["status"] == "PASS")
