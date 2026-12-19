"""Deterministic spec-vs-RTL text diff engine.

For each concept in the model, compare the spec fact (authoritative) against the
RTL fact and emit one of: MATCH / VALUE_DIFF / MISSING_IN_RTL / EXTRA_IN_RTL.

Value differences whose assumption_key is declared in companion docs are
classified as implementation_choice and downgraded to warning (the spec leaves
the choice open); RTL-only concepts are unconfirmed_inference; everything else
is a spec_requirement. The checker only flags differences; it never modifies the
spec or RTL, never invents spec content, and never auto-fixes the implementation.

RTL potential bugs (requirement: "find RTL potential bugs from the text diff"):
derived deterministically from the existing differences. Only spec_requirement
differences -- where the authoritative spec clearly requires a value/presence
that RTL violates or lacks -- count as RTL potential bugs. Declared
implementation choices and unconfirmed inferences are NOT bugs. No new
classification vocabulary is introduced; a boolean flag and a projection list
are added on top of the existing three-way result.
"""
from .common import ToolResult


def derive_potential_bugs(model):
    """Project spec_requirement differences into an RTL potential-bug list.

    Pure function over ``model["differences"]``; called both by the live checker
    and by deterministic regeneration, so the two cannot drift. Marks every
    difference with ``potential_bug`` and returns only the bug entries.
    """
    bugs = []
    for d in model.get("differences", []) or []:
        is_bug = (d.get("classification") == "spec_requirement" and
                  d.get("status") in ("VALUE_DIFF", "MISSING_IN_RTL"))
        d["potential_bug"] = bool(is_bug)
        if is_bug:
            bugs.append({
                "id": d.get("id", ""),
                "label": d.get("label", ""),
                "status": d.get("status", ""),
                "severity": d.get("severity", ""),
                "detail": d.get("detail", ""),
                "classification_label": d.get("classification_label", ""),
                "spec_ref": d.get("spec_ref", ""),
                "rtl_ref": d.get("rtl_ref", ""),
                "spec": d.get("spec"),
                "rtl": d.get("rtl"),
            })
    return bugs


def _values_equal(a, b, normalize, tolerance):
    if normalize in ("hex", "int"):
        def to_int(v):
            try:
                text = str(v).strip()
                return int(text, 16) if text.lower().startswith("0x") else int(text)
            except (ValueError, TypeError):
                return None
        ia, ib = to_int(a), to_int(b)
        if ia is not None and ib is not None:
            return abs(ia - ib) <= tolerance
    return str(a).strip().lower() == str(b).strip().lower()


def check_model(state, out_dir):
    model = state.get("model")
    if not model:
        return ToolResult("ERROR 硬性门禁：必须先 build_model", {}, False)
    checks_cfg = state.get("checks_cfg", {}) or {}
    check_defs = checks_cfg.get("checks", []) or []
    rules = state.get("rule_cfg", {}) or {}
    labels = state.get("labels", {}) or {}

    severity_of = {}
    for c in check_defs:
        severity_of[c.get("id")] = c.get("severity", "error")
    tolerance = int(rules.get("numeric_tolerance", 0) or 0)

    differences = []
    check_results = []

    def add_diff(comp, status, detail, severity, classification):
        assumption_key = comp.get("assumption_key", "")
        covered = bool(assumption_key and comp.get("assumption_value"))
        if covered and rules.get("treat_assumption_covered_as_warning", True):
            severity = "warning"
            classification = "implementation_choice"
        label_key = {
            "spec_requirement": "spec_requirement",
            "implementation_choice": "implementation_choice",
            "unconfirmed_inference": "unconfirmed_inference",
        }.get(classification, "spec_requirement")
        differences.append({
            "id": comp.get("id", "CONCEPT"),
            "label": comp.get("label", ""),
            "status": status,
            "severity": severity,
            "detail": detail,
            "classification": classification,
            "classification_label": labels.get(label_key, classification),
            "assumption_key": assumption_key,
            "assumption_value": comp.get("assumption_value", ""),
            "assumption_covered": covered,
            "spec": comp.get("spec"),
            "rtl": comp.get("rtl"),
            "spec_section": comp.get("spec_section", ""),
            "spec_ref": (comp.get("spec") or {}).get("ref", ""),
            "rtl_ref": (comp.get("rtl") or {}).get("ref", ""),
        })

    for comp in model.get("comparisons", []):
        spec = comp.get("spec")
        rtl = comp.get("rtl")
        normalize = comp.get("normalize", "none")
        kind = comp.get("kind", "presence")
        if spec and rtl:
            # Presence checks only assert that the concept exists on both sides;
            # the verbatim spellings (e.g. "setipnum le" vs "setipnum_le") may
            # differ by formatting and must not be treated as a numeric diff.
            if kind == "presence":
                equal = True
            else:
                equal = _values_equal(spec.get("value"), rtl.get("value"),
                                      normalize, tolerance)
            if equal:
                status = "MATCH"
            else:
                status = "VALUE_DIFF"
                detail = "%s：spec=%s（%s），RTL=%s（%s）" % (
                    comp.get("label", comp.get("id")),
                    spec.get("value"), spec.get("ref"),
                    rtl.get("value"), rtl.get("ref"))
                if rules.get("flag_value_diff", True):
                    add_diff(comp, status, detail,
                             severity_of.get(status, comp.get("severity", "error")),
                             "spec_requirement")
        elif spec and not rtl:
            status = "MISSING_IN_RTL"
            detail = "%s：spec 在 %s 声明 %s，但 RTL 文本中未找到" % (
                comp.get("label", comp.get("id")),
                spec.get("ref"), spec.get("value"))
            if rules.get("flag_missing_in_rtl", True):
                add_diff(comp, status, detail,
                         severity_of.get(status, comp.get("severity", "error")),
                         "spec_requirement")
        elif rtl and not spec:
            status = "EXTRA_IN_RTL"
            detail = "%s：RTL 在 %s 存在 %s，但 spec 文本中未找到" % (
                comp.get("label", comp.get("id")),
                rtl.get("ref"), rtl.get("value"))
            if rules.get("flag_extra_in_rtl", True):
                add_diff(comp, status, detail,
                         severity_of.get(status, "warning"),
                         "unconfirmed_inference")
        else:
            status = "NOT_FOUND"
            detail = "%s：spec 与 RTL 均未抽取到该概念事实" % comp.get("label", comp.get("id"))
        comp["status"] = status

        check_results.append({
            "id": comp.get("id", "CONCEPT"),
            "label": comp.get("label", ""),
            "status": status,
            "severity": severity_of.get(status, comp.get("severity", "error")),
        })

    # RTL 代码逻辑 ↔ spec 描述逐项判定（与偏移/存在性互补）。
    # 每条规则的双出处已由 modeler 逐字抽取；violates 表示 RTL 实现与 spec
    # 明确要求冲突，按规格要求计为差异；conforms 记为一致；证据不齐记 NOT_FOUND。
    logic_items = model.get("logic_correspondence", []) or []
    logic_verdicts = []
    for it in logic_items:
        s, rt = it.get("spec"), it.get("rtl")
        expect = it.get("expect", "conforms")
        if not s or not rt:
            it["status"] = "NOT_FOUND"
            verdict = "NOT_FOUND"
            # A rule marked on_missing_rtl=difference asserts that the spec
            # requires an implementation to exist. A commented-out or deleted
            # implementation is therefore a spec_requirement violation, not a
            # silent "not found".
            policy = it.get("on_missing_rtl")
            if s and not rt and policy in ("difference", "linked"):
                comp = {
                    "id": it.get("id"),
                    "label": it.get("logic", it.get("id")),
                    "kind": "logic",
                    "spec": s, "rtl": None,
                    "severity": it.get("severity", "error"),
                    "spec_section": it.get("spec_section", ""),
                    "assumption_key": it.get("assumption_key", ""),
                    "assumption_value": it.get("assumption_value", ""),
                }
                detail = "%s：spec(%s) 要求「%s」，但 RTL 中未找到有效实现（注释掉的语句不算实现）" % (
                    it.get("logic", it.get("id")),
                    s.get("ref", ""), s.get("value", ""))
                if policy == "difference":
                    add_diff(comp, "MISSING_IN_RTL", detail,
                             severity_of.get("MISSING_IN_RTL", it.get("severity", "error")),
                             "spec_requirement")
                # policy=linked means another concept already reports this same
                # missing implementation; only the verdict is projected here.
                it["status"] = "MISSING_IN_RTL"
                verdict = "MISSING_IN_RTL"
        elif expect == "violates":
            it["status"] = "VALUE_DIFF"
            verdict = "VALUE_DIFF"
            detail = "%s：spec(%s) 要求「%s」；RTL(%s) 实现「%s」；%s" % (
                it.get("logic", it.get("id")),
                s.get("ref", ""), s.get("value", ""),
                rt.get("ref", ""), rt.get("value", ""),
                it.get("detail", ""))
            # 转成 add_diff 所需的 comp 结构，复用三分法与 assumption 降级。
            comp = {
                "id": it.get("id"), "label": it.get("logic", it.get("id")),
                "kind": "logic", "spec": s, "rtl": rt,
                "severity": it.get("severity", "error"),
                "spec_section": it.get("spec_section", ""),
                "assumption_key": it.get("assumption_key", ""),
                "assumption_value": it.get("assumption_value", ""),
            }
            add_diff(comp, "VALUE_DIFF", detail,
                     severity_of.get("VALUE_DIFF", it.get("severity", "error")),
                     "spec_requirement")
        else:
            it["status"] = "MATCH"
            verdict = "MATCH"
        logic_verdicts.append({
            "id": it.get("id"), "file": it.get("file"),
            "module": it.get("module"), "logic": it.get("logic"),
            "spec_section": it.get("spec_section"), "expect": expect,
            "status": verdict,
            "spec_ref": (s or {}).get("ref", ""),
            "rtl_ref": (rt or {}).get("ref", ""),
        })

    # RTL 潜在 bug：从 spec_requirement 类差异确定性派生（spec 明确要求却不一致/缺失）。
    potential_bugs = derive_potential_bugs({"differences": differences})

    errors = sum(1 for d in differences if d.get("severity") == "error")
    warns = sum(1 for d in differences if d.get("severity") != "error")
    status = "PASS" if errors == 0 else "FAIL"
    counts = {}
    for c in check_defs:
        cid = c.get("id")
        hits = [x for x in differences if x.get("status") == cid]
        counts[cid] = {"differences": len(hits), "severity": c.get("severity", "error")}
    logic_files = sorted(set(v["file"] for v in logic_verdicts if v.get("file")))
    result = {
        "status": status,
        "profile": "spec_rtl_diff_v1",
        "differences": differences,
        "checks": check_results,
        "potential_bugs": potential_bugs,
        "logic_correspondence": logic_verdicts,
        "counts": {
            "total_concepts": len(model.get("comparisons", [])),
            "matched": sum(1 for c in model.get("comparisons", [])
                           if c.get("status") == "MATCH"),
            "errors": errors, "warnings": warns,
            "differences": len(differences),
            "potential_bugs": len(potential_bugs),
            "logic_points": len(logic_verdicts),
            "logic_files": len(logic_files),
            "logic_violations": sum(1 for v in logic_verdicts
                                    if v.get("status") == "VALUE_DIFF"),
            "by_category": counts,
        },
    }
    model["checks"] = check_results
    model["differences"] = differences
    model["potential_bugs"] = potential_bugs
    model["logic_correspondence"] = logic_items
    model["three_way"] = {
        "spec_requirement": [d for d in differences
                             if d.get("classification") == "spec_requirement"],
        "implementation_choice": [d for d in differences
                                  if d.get("classification") == "implementation_choice"],
        "unconfirmed_inference": [d for d in differences
                                  if d.get("classification") == "unconfirmed_inference"],
    }

    state["constraint_result"] = result
    # A difference is a valid check result, not a tool failure. ok=True means the
    # check itself executed, so the flow continues to emit the diff report.
    return ToolResult(
        "差异检查：%s；偏移/存在性概念 %s（匹配 %s）；RTL 代码逻辑↔spec 对应 %s 条（覆盖 %s 份文件，"
        "检出不一致 %s 处）；差异 %s（错误 %s / 警告 %s）；RTL 潜在 bug %s 处（spec 明确要求却不一致/缺失）" %
        (status, len(model.get("comparisons", [])), result["counts"]["matched"],
         result["counts"]["logic_points"], result["counts"]["logic_files"],
         result["counts"]["logic_violations"],
         len(differences), errors, warns, len(potential_bugs)),
        {"constraint_result": result}, ok=True)
