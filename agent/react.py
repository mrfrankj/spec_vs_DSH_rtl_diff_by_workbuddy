"""LLM-driven ReAct loop with hard gates the model cannot bypass (Python 3.6)."""
import json
import os
import time

from . import llm_client
from . import tools

SYSTEM_PROMPT = """你是 IC 验证专家，具备自主 ReAct 思考、推理与工具调用能力。输入是使用者指定的 IC 设计 spec 文档（PDF/DOCX/Markdown/txt，由 stdlib 只读抽取文本）、工程师根据该 spec 开发的 RTL 代码，以及可选的配套文档（assumptions.txt 等，声明实现选择）。
你的任务：深入理解 spec 与 RTL 代码逻辑，以 spec(PDF) 为权威基准，对 RTL 代码进行全面、深入、细致的检查，找出 RTL 代码中所有与 spec 描述不符的地方（即 RTL 的全部 bug）：取值不一致（偏移/数量/位宽等）、spec 明确要求却在 RTL 缺失、RTL 有而 spec 未声明，都不能遗漏。输出 spec(PDF) 与 RTL 的全部差异报告（html/md）与 RTL 潜在 bug 清单，替代工程师的重复性人工核对。
检查方法（两条互补，缺一不可）：
- 偏移/存在性：按 concepts.json 逐项抽取带逐字出处的事实（spec 侧标 PAGE，RTL 侧标 FILE:行号）比对取值与存在性。
- 代码逻辑：按 logic_rules.json 逐文件深入 RTL 代码逻辑（状态机、中断 pending/enable 语义、优先级、MSI 地址生成、字段位宽、复位值、地址译码等），把每段 RTL 代码逻辑锚定到 spec 的权威描述句，同样带双出处逐项核对；spec 明确要求却与 RTL 实现冲突的（expect=violates）按规格要求计为 RTL 潜在 bug。
必须“详细列出输入的每一份 RTL 代码逻辑与 spec 描述的对应”，不能只比对偏移就草率得出“无差异”。
必须遵守：
1. 先生成统一差异模型，再由确定性生成器输出 JSON / JSON Schema / Markdown / HTML / 差异清单；各格式同源于唯一模型，禁止分别编写、禁止你直接写文件内容。
2. spec 是权威基准，RTL 是比对对象；配套文档只用于标注“实现选择”，不能覆盖或改写 spec 要求。
3. 每条差异必须带逐字原文出处：spec 侧标 PAGE，RTL 侧标 FILE:行号；不得臆造规格内容、不得编造出处。
4. 差异按三分法归类：规格要求（spec 明确要求却不一致/缺失）、实现选择（spec 留待实现，配套文档已声明）、尚未确认的推断（RTL 有但 spec 未声明）；RTL 潜在 bug 仅从"规格要求"类差异确定性派生（spec 明确要求却不一致/缺失），已声明的实现选择与尚未确认的推断不计入；LLM 只做语义解释，不替规格做选择、不自动修正 RTL。
5. 取值比对由确定性检查器逐项完成（数值按 normalize 归一，含容差），禁止仅凭人工声明判定一致。
6. 不重新开发 RTL、不修改任何输入文件或配置；只读输入。
7. 只能通过 tool call 行动，每次只调用一个工具，不能伪造工具结果或声称 PASS。
8. 顺序：load_inputs → build_model → check_constraints → validate → generate → render_report → write_reports。
9. validate 未 PASS 禁止 generate；未 generate 禁止 render_report；未渲染禁止 write_reports。门禁由程序强制，你无法绕过。
10. 任一工具 FAIL 立即停止。所有回复使用中文，工具参数必须是 {}。
"""


def _tool(name, description):
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "properties": {}, "required": []}}}


TOOL_DEFS = [
    _tool("load_inputs", "只读加载使用者指定的 spec 文档（stdlib 抽取文本）、RTL 代码与配套文档；缺项或抽取失败则失败"),
    _tool("build_model", "逐项从 spec 与 RTL 抽取带逐字出处的事实（含按 logic_rules.json 逐文件的代码逻辑↔spec 描述对应），派生统一差异模型；不改写任何输入"),
    _tool("check_constraints", "确定性逐项比对：偏移/存在性查 MATCH/VALUE_DIFF/MISSING_IN_RTL/EXTRA_IN_RTL；代码逻辑查 conforms/violates（违反 spec 明确要求者按规格要求计 bug）；做三分法归类并从规格要求类差异派生 RTL 潜在 bug 清单"),
    _tool("validate", "硬性校验差异模型完整性、差异状态合法、出处齐全、三分法合法；结构失败即退出"),
    _tool("generate", "从唯一模型确定性生成 JSON/JSON Schema/MD/HTML/差异清单与 RTL 潜在 bug 清单，字节级幂等"),
    _tool("render_report", "渲染 spec(PDF) 与 RTL 的全部差异报告（html/md，含潜在 bug 清单与逐字出处）；仅 generate 后可用"),
    _tool("write_reports", "写出 manifest.json 产物清单；仅报告渲染后可用"),
]


class Step(object):
    def __init__(self, index, thought, action, observation, ok, elapsed,
                 usage=None, call_index=0, reasoning=""):
        self.index = index
        self.thought = thought
        self.action = action
        self.observation = observation
        self.ok = bool(ok)
        self.elapsed = elapsed
        self.usage = usage or {}
        self.call_index = call_index
        self.reasoning = reasoning or ""

    def as_dict(self):
        return {"index": self.index, "thought": self.thought, "action": self.action,
                "observation": self.observation, "ok": self.ok,
                "elapsed": round(self.elapsed, 3), "decided_by": "llm",
                "usage": dict(self.usage), "call": self.call_index,
                "reasoning": self.reasoning}


class LLMReActAgent(object):
    def __init__(self, settings, verbose=False):
        self.settings = settings
        self.verbose = bool(verbose)
        self.tool_map = {
            "load_inputs": tools.load_inputs,
            "build_model": tools.build_model,
            "check_constraints": tools.check_constraints,
            "validate": tools.validate,
            "generate": tools.generate,
            "render_report": tools.render_report,
            "write_reports": tools.write_reports,
        }
        self._log_buffer = []

    def run(self, inputs, out_dir, **options):
        if not os.path.isdir(out_dir):
            os.makedirs(out_dir)
        for name in ("SPEC_RTL_DIFF_REPORT.md", "SPEC_RTL_DIFF_REPORT.html",
                     "DIFF_RESULTS.md", "DIFFERENCES.md",
                     "spec_rtl_diff_model.json", "spec_rtl_diff_schema.json",
                     "validation.json", "VALIDATION_REPORT.md", "manifest.json",
                     "LLM_INTERACTION_LOG.md"):
            path = os.path.join(out_dir, name)
            if os.path.isfile(path):
                os.remove(path)

        state = {"inputs": list(inputs), "out_dir": out_dir, "paths": {}}
        state.update(options)
        # Loader reads these explicit keys; keep them in sync with inputs.
        state["spec_path"] = inputs[0] if inputs else ""
        state["rtl_path"] = inputs[1] if len(inputs) > 1 else ""
        state["companion_dir"] = inputs[2] if len(inputs) > 2 else ""
        state["llm"] = {
            "provider": self.settings.get("provider"),
            "model": self.settings.get("model"),
            "base_url": self.settings.get("base_url"),
            "api_protocol": self.settings.get("api_protocol"),
            "api_key_env": self.settings.get("api_key_env"),
            "rounds": 0,
            "thinking": bool(self.settings.get("thinking", True)),
            "temperature": self.settings.get("temperature", 0.6),
            "thinking_param": self.settings.get("thinking_param", "thinking"),
            "log_full_interaction": bool(self.settings.get("log_full_interaction", True)),
        }
        usage = {"prompt_tokens": 0, "completion_tokens": 0,
                 "total_tokens": 0, "calls": 0, "per_call": []}
        state["llm"]["usage"] = usage
        trace = []
        interactions = []
        state["_interactions"] = interactions
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content":
             "请检查 spec 与 RTL 的文本差异：\n"
             "spec 文档 = %s\nRTL 代码 = %s\n配套文档目录 = %s\n输出目录 = %s\n"
             "起始动作为 load_inputs，随后由你自主决定工具调用直到写出产物清单。"
             % (inputs[0] if inputs else "",
                inputs[1] if len(inputs) > 1 else "",
                inputs[2] if len(inputs) > 2 else "",
                out_dir)},
        ]
        nudge = False
        log_full = bool(state["llm"]["log_full_interaction"])
        # Single source of truth for the interaction diary: every canonical
        # line is printed to stdout AND appended to this buffer. The file is
        # written from the buffer, so stdout and the .md are byte-identical.
        self._log_buffer = []
        print("===== LLM_INTERACTION_LOG BEGIN (identical to output/LLM_INTERACTION_LOG.md) =====")
        self._emit_log(self._log_header(state, out_dir))
        for round_no in range(1, self.settings.get("max_rounds", 14) + 1):
            request_snapshot = self._snapshot(messages)
            try:
                message = llm_client.chat(messages, TOOL_DEFS, self.settings,
                                          usage_acc=usage)
            except llm_client.LLMError as exc:
                state["llm_error"] = str(exc)
                interactions.append({
                    "round": round_no, "thought": "", "reasoning": "",
                    "action": "LLM_ERROR", "observation": str(exc), "ok": False,
                    "usage": dict(usage["per_call"][-1]) if usage["per_call"] else {},
                    "request_messages": request_snapshot if log_full else [],
                    "assistant_raw": {}, "followup_messages": [],
                })
                self._emit_log(self._log_round_lines(interactions[-1]))
                break
            thought = (message.get("content") or "").strip()
            reasoning = llm_client.reasoning_of(message)
            calls = llm_client.tool_calls(message)
            round_usage = dict(usage["per_call"][-1]) if usage["per_call"] else {}
            interactions.append({
                "round": round_no, "thought": thought, "reasoning": reasoning,
                "action": ", ".join(c["name"] for c in calls) or "finish",
                "observation": "", "ok": True, "usage": round_usage,
                "request_messages": request_snapshot if log_full else [],
                "assistant_raw": self._snapshot(message) if log_full else {},
                "followup_messages": [],
            })
            if not calls:
                if self._complete(state):
                    self._emit_log(self._log_round_lines(interactions[-1]))
                    break
                observation = "模型未调用工具且流程未完成（第 %s 轮）" % round_no
                trace.append(Step(len(trace) + 1, thought, "finish", observation,
                                  False, 0.0, reasoning=reasoning))
                nudge_msg = {"role": "user", "content":
                             "流程尚未完成，请继续用 tool call 调用下一个必需工具。"}
                messages.append(nudge_msg)
                if log_full and interactions and interactions[-1]["round"] == round_no:
                    interactions[-1]["followup_messages"].append(
                        self._snapshot(nudge_msg))
                interactions[-1]["observation"] = observation
                interactions[-1]["ok"] = False
                self._emit_log(self._log_round_lines(interactions[-1]))
                nudge = True
                continue
            assistant_msg = {"role": "assistant", "content": thought,
                             "tool_calls": message.get("tool_calls", [])}
            if reasoning:
                # Thinking-mode models (e.g. Qwen3.8-Max) expect prior
                # reasoning_content back on assistant messages during multi-turn
                # tool-call conversations.
                assistant_msg["reasoning_content"] = reasoning
            messages.append(assistant_msg)
            aborted = False
            for call in calls:
                t0 = time.time()
                name = call["name"]
                state["llm"]["rounds"] = len(trace) + 1
                try:
                    args = json.loads(call["arguments"] or "{}")
                    if not isinstance(args, dict):
                        raise ValueError("arguments 必须是 JSON object")
                except (ValueError, TypeError) as exc:
                    observation, ok = "ERROR 工具参数非法：%s" % exc, False
                else:
                    ok, observation = self._execute(name, args, state, out_dir)
                if not ok:
                    state["tool_error"] = observation
                step = Step(len(trace) + 1, thought, name, observation, ok,
                            time.time() - t0, usage=round_usage,
                            call_index=usage["calls"], reasoning=reasoning)
                trace.append(step)
                state["llm"]["rounds"] = len(trace)
                if interactions and interactions[-1]["round"] == round_no:
                    interactions[-1]["observation"] = (
                        (interactions[-1]["observation"] + " | " if
                         interactions[-1]["observation"] else "") +
                        "%s: %s" % (name, observation))
                    interactions[-1]["ok"] = interactions[-1]["ok"] and ok
                tool_msg = {"role": "tool", "tool_call_id": call["id"],
                            "content": "%s\nstatus=%s" %
                            (observation, "OK" if ok else "FAIL")}
                messages.append(tool_msg)
                if log_full and interactions and interactions[-1]["round"] == round_no:
                    interactions[-1]["followup_messages"].append(
                        self._snapshot(tool_msg))
                if not ok:
                    aborted = True
                    break
            # Emit the round once, now that observation + followups are complete.
            self._emit_log(self._log_round_lines(interactions[-1]))
            if aborted or self._complete(state):
                break
        state["llm"]["rounds"] = len(trace)
        state["llm"]["nudged"] = nudge
        state["llm"]["reasoning_captured"] = any(
            bool(i.get("reasoning")) for i in interactions)
        self._emit_log(self._log_summary(state))
        print("===== LLM_INTERACTION_LOG END =====")
        generated = (state.get("validation") or {}).get("profile") == "spec_rtl_diff_v1"
        if not self._complete(state) and not generated:
            state["validation"] = {
                "status": "FAIL", "profile": "spec_rtl_diff_v1",
                "errors": [state.get("llm_error") or state.get("tool_error") or
                           "LLM 未在 %s 轮内完成必需工具调用" %
                           self.settings.get("max_rounds", 14)],
                "warnings": [], "counts": {},
                "classification_labels": state.get("labels", {}),
            }
        state["trace"] = [s.as_dict() for s in trace]
        self._write_trace(out_dir, trace, state)
        # The .md is the exact same canonical text already printed to stdout.
        self._write_interaction_log(out_dir, self._log_buffer)
        return state

    @staticmethod
    def _complete(state):
        return (state.get("validation", {}).get("status") == "PASS"
                and state.get("_rendered") and state.get("_reported"))

    def _execute(self, name, args, state, out_dir):
        if name not in self.tool_map:
            return False, "ERROR 未知工具：%s" % name
        if name == "build_model" and "spec_text" not in state:
            return False, "ERROR 硬性门禁：必须先 load_inputs"
        if name == "check_constraints" and "model" not in state:
            return False, "ERROR 硬性门禁：必须先 build_model"
        if name == "validate" and "constraint_result" not in state:
            return False, "ERROR 硬性门禁：必须先 check_constraints"
        if name == "generate" and state.get("validation", {}).get("status") != "PASS":
            return False, "ERROR 硬性门禁：validate 未 PASS，禁止生成"
        if name == "render_report" and not state.get("generation"):
            return False, "ERROR 硬性门禁：必须先 generate"
        if name == "write_reports" and not state.get("_rendered"):
            return False, "ERROR 硬性门禁：必须先 render_report"
        try:
            result = self.tool_map[name](state, out_dir)
        except Exception as exc:
            import traceback
            return False, "ERROR %s: %s\n%s" % (
                type(exc).__name__, exc, traceback.format_exc()[-1200:])
        if not result.ok:
            state["tool_error"] = result.summary
        return result.ok, result.summary

    @staticmethod
    def _snapshot(messages):
        """Deep-copy the message list for an exact request log (stdlib only)."""
        return json.loads(json.dumps(messages, ensure_ascii=False))

    def _emit_log(self, lines):
        """Print canonical log lines and append them to the file buffer.
        This is the single path for the interaction diary: stdout and the
        generated .md file are therefore byte-for-byte identical.
        """
        for line in lines:
            print(line)
        self._log_buffer.extend(lines)

    @staticmethod
    def _log_header(state, out_dir):
        llm = state.get("llm", {})
        inputs = state.get("inputs", ["", "", ""])
        return [
            "# LLM 交互日志", "",
            "> 本文件与 stdout 中的交互日志逐字一致；完整记录本次任务与 LLM 的原生思考、逐轮交互与 token 消耗。", "",
            "- 模型：`%s`（%s，%s）" % (llm.get("model", ""),
                                     llm.get("provider", ""),
                                     llm.get("api_protocol", "")),
            "- 原生思考（thinking）：**%s**；temperature=%s；thinking 字段=%s" %
            ("enabled" if llm.get("thinking") else "disabled",
             llm.get("temperature", 0.6),
             llm.get("thinking_param") or "(omitted)"),
            "- spec 文档：`%s`" % (inputs[0] if inputs else ""),
            "- RTL 代码：`%s`" % (inputs[1] if len(inputs) > 1 else ""),
            "- 配套文档目录：`%s`" % (inputs[2] if len(inputs) > 2 else ""),
            "- 输出：`%s`" % out_dir, "",
            "## 逐轮交互", "",
        ]

    @staticmethod
    def _log_summary(state):
        llm = state.get("llm", {})
        usage = llm.get("usage", {})
        return [
            "## Token 汇总", "",
            "- 调用次数：**%s**" % usage.get("calls", 0),
            "- prompt_tokens：**%s**" % usage.get("prompt_tokens", 0),
            "- completion_tokens：**%s**" % usage.get("completion_tokens", 0),
            "- total_tokens：**%s**" % usage.get("total_tokens", 0),
            "- 捕获原生思考：**%s**" %
            ("是" if llm.get("reasoning_captured") else "否"), "",
        ]

    @staticmethod
    def _write_trace(out_dir, trace, state):
        llm = state.get("llm", {})
        inputs = state.get("inputs", ["", "", ""])
        lines = ["# LLM ReAct 轨迹", "",
                 "- spec 文档：%s" % (inputs[0] if inputs else ""),
                 "- RTL 代码：%s" % (inputs[1] if len(inputs) > 1 else ""),
                 "- 配套文档目录：%s" % (inputs[2] if len(inputs) > 2 else ""),
                 "- 输出：`%s`" % out_dir,
                 "- 模型：`%s`（%s，%s）" %
                 (llm.get("model", ""), llm.get("provider", ""),
                  llm.get("api_protocol", "")),
                 "- 原生思考：`%s`；temperature=%s" %
                 ("enabled" if llm.get("thinking") else "disabled",
                  llm.get("temperature", 0.6)),
                 "- 决策者：LLM tool calls；硬性门禁：程序强制", ""]
        for s in trace:
            lines += ["## Step %s" % s.index, "",
                      "- **Reasoning (LLM 原生思考)**: %s" %
                      (s.reasoning or "(none)"),
                      "- **Thought (LLM)**: %s" % (s.thought or "(empty)"),
                      "- **Action (LLM)**: `%s`" % s.action,
                      "- **Observation**: %s" % s.observation,
                      "- **Status**: %s (%.3fs)" %
                      ("OK" if s.ok else "FAIL", s.elapsed), ""]
        with open(os.path.join(out_dir, "AGENT_TRACE.md"), "w",
                  encoding="utf-8") as fh:
            fh.write("\n".join(lines))

    @staticmethod
    def _format_message(message):
        lines = ["- **role=%s**：%s" % (message.get("role", ""),
                                        message.get("content", ""))]
        if message.get("reasoning_content"):
            lines.append("  - reasoning_content: %s" %
                         message["reasoning_content"])
        for call in message.get("tool_calls") or []:
            fn = call.get("function") or {}
            lines.append("  - tool_call[%s]: %s(%s)" %
                         (call.get("id", ""), fn.get("name", ""),
                          fn.get("arguments", "")))
        if message.get("tool_call_id"):
            lines.append("  - tool_call_id: %s" % message["tool_call_id"])
        return lines

    @staticmethod
    def _log_round_lines(item):
        usage = item.get("usage", {}) or {}
        round_no = item.get("round", 0)
        thought = item.get("thought") or ""
        reasoning = item.get("reasoning") or ""
        action = item.get("action", "")
        observation = item.get("observation") or ""
        lines = [
            "### Round %s — %s" % (round_no, action), "",
            "[LLM round %s] Reasoning: %s" % (round_no, reasoning or "(none)"),
            "[LLM round %s] Thought: %s" % (round_no, thought or "(empty)"),
            "[LLM round %s] Action: %s" % (round_no, action),
            "[LLM round %s] Observation: %s" % (round_no, observation or "(empty)"),
            "[LLM round %s] Tokens: prompt=%s completion=%s total=%s" %
            (round_no, usage.get("prompt_tokens", 0),
             usage.get("completion_tokens", 0),
             usage.get("total_tokens", 0)), "",
            "- **Reasoning（LLM 原生思考）**：%s" % (reasoning or "(none)"),
            "- **Thought**：%s" % (thought or "(empty)"),
            "- **Action**：%s" % action,
            "- **Observation**：%s" % (observation or "(empty)"),
            "- **Status**：%s" % ("OK" if item.get("ok") else "FAIL"), "",
        ]
        request = item.get("request_messages") or []
        if request:
            lines += ["#### 发给 LLM 的请求消息", ""]
            for msg in request:
                lines += LLMReActAgent._format_message(msg)
            lines += [""]
        raw = item.get("assistant_raw") or {}
        if raw:
            lines += ["#### LLM 原始响应", ""]
            lines += LLMReActAgent._format_message(raw)
            lines += [""]
        followups = item.get("followup_messages") or []
        if followups:
            lines += ["#### 回传 / 追问消息", ""]
            for msg in followups:
                lines += LLMReActAgent._format_message(msg)
            lines += [""]
        return lines

    @staticmethod
    def _write_interaction_log(out_dir, lines):
        with open(os.path.join(out_dir, "LLM_INTERACTION_LOG.md"), "w",
                  encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
