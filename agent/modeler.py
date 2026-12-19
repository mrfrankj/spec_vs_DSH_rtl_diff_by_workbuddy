"""Derive the single diff model from spec text and RTL text.

For each configured concept, a regex extracts a fact from the spec text (with a
page reference) and from the RTL text (with a file reference). Facts carry the
verbatim evidence so every difference can be traced to original text. Nothing
is rewritten: no spec change, no RTL change, no invented spec content.
"""
import re

from .common import ToolResult, sha256_text

_PAGE_RE = re.compile(r"^===\s*PAGE\s+(\d+)\s*===", re.M)
_FILE_RE = re.compile(r"^===\s*FILE\s+(.+?)\s*===\s*$", re.M)


def _line_and_ref(text, pos, is_rtl):
    """Return (line_no, ref) for a match position in spec/RTL concatenated text."""
    line_no = text.count("\n", 0, pos) + 1
    if is_rtl:
        marker = ""
        last = -1
        for m in _FILE_RE.finditer(text):
            if m.start() <= pos:
                last = m.start()
                marker = m.group(1)
            else:
                break
        return line_no, "FILE %s:%s" % (marker, line_no) if marker else "line %s" % line_no
    page = ""
    for m in _PAGE_RE.finditer(text):
        if m.start() <= pos:
            page = m.group(1)
        else:
            break
    return line_no, ("PAGE %s (line %s)" % (page, line_no)) if page else "line %s" % line_no


def _verbatim(text, match):
    """One-line verbatim evidence around a regex match."""
    start = match.start()
    ls = text.rfind("\n", 0, start) + 1
    le = text.find("\n", match.end())
    if le < 0:
        le = len(text)
    raw = text[ls:le]
    return raw.strip()[:300]


def _verilog_int(text):
    """Parse 0x123 / 12'h123 / 8'd63 / 4'b1010 / 123 into an int (or None).

    The spec tables write CSR numbers as 0x350 while SystemVerilog source uses
    sized literals (12'h350). Normalizing both to one integer makes the
    deterministic checker compare them as equal.
    """
    text = (text or "").strip()
    m = re.match(r"0[xX]([0-9A-Fa-f]+)", text)
    if m:
        return int(m.group(1), 16)
    m = re.match(r"\d+'[hH]([0-9A-Fa-f_]+)", text)
    if m:
        return int(m.group(1).replace("_", ""), 16)
    m = re.match(r"\d+'[dD]([0-9_]+)", text)
    if m:
        return int(m.group(1).replace("_", ""), 10)
    m = re.match(r"\d+'[bB]([01_]+)", text)
    if m:
        return int(m.group(1).replace("_", ""), 2)
    m = re.match(r"(\d+)", text)
    if m:
        return int(m.group(1), 10)
    return None


def _normalize(raw, normalize):
    text = (raw or "").strip()
    value = _verilog_int(text)
    if normalize == "hex":
        return ("0x%X" % value) if value is not None else text.upper()
    if normalize == "int":
        return str(value) if value is not None else text
    return text


def _extract_side(text, pattern, normalize, multi, is_rtl, evidence_text=None):
    """Extract one fact from a side, computing the correct page/file ref.

    ``text`` is the comment-blanked copy used for matching; ``evidence_text``
    is the original source used for verbatim quoting. Offsets are identical.
    """
    if not pattern or not text:
        return None
    try:
        matches = list(re.finditer(pattern, text, re.I))
    except re.error:
        return None
    if not matches:
        return None
    chosen = matches
    if multi == "max" and normalize == "int":
        def as_int(m):
            try:
                return int(m.group(1))
            except (ValueError, IndexError, TypeError):
                return -1
        chosen = [max(matches, key=as_int)]
    m = chosen[0]
    raw = m.group(1) if m.groups() else m.group(0)
    source = evidence_text if evidence_text is not None else text
    line_no, ref = _line_and_ref(source, m.start(), is_rtl)
    return {
        "value": _normalize(raw, normalize),
        "verbatim": _verbatim(source, m),
        "ref": ref,
        "line": line_no,
    }


def _extract_logic_side(text, pattern, is_rtl, evidence_text=None):
    """抽取一条代码逻辑规则的逐字证据（spec 权威句 / RTL 实现行）。

    逻辑规则的 spec_pattern 常匹配跨行句子（PDF 抽取会断行），因此 value 取
    匹配文本本身，verbatim 取包含匹配的上下文行段；出处仍按 PAGE / FILE:行号。
    """
    if not pattern or not text:
        return None
    try:
        m = re.search(pattern, text, re.I)
    except re.error:
        return None
    if not m:
        return None
    source = evidence_text if evidence_text is not None else text
    line_no, ref = _line_and_ref(source, m.start(), is_rtl)
    if is_rtl:
        # 逻辑证据给出文件内行号，便于直接对照源码（拼接文本用全局行号不便定位）。
        marker = ""
        last = -1
        for fm in _FILE_RE.finditer(source):
            if fm.start() <= m.start():
                last = fm.end()
                marker = fm.group(1)
            else:
                break
        if marker:
            local_line = source.count("\n", last, m.start()) + 1
            ref = "FILE %s:%s" % (marker, local_line)
    s = max(0, m.start() - 60)
    e = min(len(source), m.end() + 60)
    ls = source.rfind("\n", 0, s) + 1
    le = source.find("\n", e)
    if le < 0:
        le = len(source)
    raw = re.sub(r"\s+", " ", source[ls:le]).strip()[:400]
    return {
        "value": re.sub(r"\s+", " ", m.group(0)).strip()[:300],
        "verbatim": raw,
        "ref": ref,
        "line": line_no,
    }


def build_logic_correspondence(state, out_dir):
    """逐 RTL 文件抽取“代码逻辑 ↔ spec 描述”对应事实。

    与偏移/存在性 concepts 互补：这里每条规则把一段 RTL 代码逻辑锚定到 spec
    的权威描述句，双出处逐字可复算。expect=violates 的规则由 checker 进一步
    派生为规格要求类差异（RTL 潜在 bug）。
    """
    spec_text = state.get("spec_text", "")
    rtl_source = state.get("rtl_source", "")
    rtl_code = state.get("rtl_code") or rtl_source
    logic_cfg = state.get("logic_cfg", {}) or {}
    rules = logic_cfg.get("rules", []) or []
    assumptions = state.get("assumptions", {}) or {}
    items = []
    for r in rules:
        s = _extract_logic_side(spec_text, r.get("spec_pattern"), False)
        rt = _extract_logic_side(rtl_code, r.get("rtl_pattern"), True,
                                 evidence_text=rtl_source)
        key = r.get("assumption_key", "")
        items.append({
            "id": r.get("id", "LOGIC"),
            "file": r.get("file", ""),
            "module": r.get("module", ""),
            "logic": r.get("logic", ""),
            "spec_section": r.get("spec_section", ""),
            "spec": s,
            "rtl": rt,
            "expect": r.get("expect", "conforms"),
            "on_missing_rtl": r.get("on_missing_rtl", "not_found"),
            "detail": r.get("detail", ""),
            "severity": r.get("severity", "error"),
            "assumption_key": key,
            "assumption_value": assumptions.get(key, ""),
            "status": "NOT_FOUND",
        })
    return items


def build_model(state, out_dir):
    spec_text = state.get("spec_text", "")
    rtl_source = state.get("rtl_source", "")
    rtl_code = state.get("rtl_code") or rtl_source
    concepts_cfg = state.get("concepts_cfg", {}) or {}
    concepts = concepts_cfg.get("concepts", []) or []
    mcfg = state.get("model_cfg", {}) or {}
    labels = state.get("labels", {}) or {}
    assumptions = state.get("assumptions", {}) or {}

    comparisons = []
    spec_facts = []
    rtl_facts = []
    for c in concepts:
        cid = c.get("id", "CONCEPT%d" % (len(comparisons) + 1))
        normalize = c.get("normalize", "none")
        multi = c.get("multi")
        s = _extract_side(spec_text, c.get("spec_pattern"), normalize, multi, False)
        r = _extract_side(rtl_code, c.get("rtl_pattern"), normalize, multi, True,
                          evidence_text=rtl_source)
        assumption_key = c.get("assumption_key", "")
        comparison = {
            "id": cid,
            "label": c.get("label", cid),
            "kind": c.get("kind", "presence"),
            "spec": s, "rtl": r,
            "spec_section": c.get("spec_section", ""),
            "rtl_hint": c.get("rtl_hint", ""),
            "description": c.get("description", ""),
            "assumption_key": assumption_key,
            "assumption_value": assumptions.get(assumption_key, ""),
            "severity": c.get("severity", "error"),
        }
        comparisons.append(comparison)
        if s:
            spec_facts.append({"id": cid, "value": s["value"],
                               "verbatim": s["verbatim"], "ref": s["ref"]})
        if r:
            rtl_facts.append({"id": cid, "value": r["value"],
                              "verbatim": r["verbatim"], "ref": r["ref"]})

    logic_items = build_logic_correspondence(state, out_dir)
    state["logic_facts"] = logic_items

    model = {
        "schema_id": mcfg.get("schema_id", "spec_rtl_diff_v1"),
        "source": state.get("source_meta", {}),
        "logic_correspondence": logic_items,
        "source_label": mcfg.get("source_label", ""),
        "assumptions": assumptions,
        "spec_facts": spec_facts,
        "rtl_facts": rtl_facts,
        "comparisons": comparisons,
        "checks": [],
        "differences": [],
        "three_way": {
            "spec_requirement": [],
            "implementation_choice": [],
            "unconfirmed_inference": [],
        },
        "classification_labels": labels,
        "generated_by": "deterministic_modeler",
        "model_sha256": sha256_text(repr(sorted(
            [(c["id"], (c.get("spec") or {}).get("value"),
              (c.get("rtl") or {}).get("value")) for c in comparisons]))),
    }
    state["model"] = model
    logic_files = sorted(set(i["file"] for i in logic_items if i.get("file")))
    return ToolResult(
        "差异模型已生成：偏移/存在性检查 %s 项；RTL 代码逻辑↔spec 对应 %s 条（覆盖 %s 份 RTL 文件）；"
        "spec 事实 %s 条（带页码）；RTL 事实 %s 条（带文件/行号）；配套假设 %s 项" %
        (len(comparisons), len(logic_items), len(logic_files),
         len(spec_facts), len(rtl_facts), len(assumptions)),
        {"model": model})
