"""Local mock OpenAI-compatible Chat Completions server (Python 3.6, no deps)."""
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

# Captured request payloads (in the test process) for asserting what the agent
# actually sent to the LLM: thinking flag, temperature, full message history.
REQUESTS = []


def reset():
    del REQUESTS[:]


SEQUENCE = ["load_inputs", "build_model", "check_constraints",
            "validate", "generate", "render_report", "write_reports"]
SKIP_SEQUENCES = {
    "skip_model": ["load_inputs", "check_constraints", "validate",
                   "generate", "render_report", "write_reports"],
    "skip_constraint": ["load_inputs", "build_model", "validate",
                        "generate", "render_report", "write_reports"],
    "skip_validate": ["load_inputs", "build_model", "check_constraints",
                      "generate", "render_report", "write_reports"],
    "skip_generate": ["load_inputs", "build_model", "check_constraints",
                      "validate", "render_report", "write_reports"],
    "skip_render": ["load_inputs", "build_model", "check_constraints",
                    "validate", "generate", "write_reports"],
}


def _message(name, done, note=""):
    return {
        "role": "assistant",
        "content": note or ("思考：按流程调用 %s 工具。" % name),
        # Thinking-mode models return native reasoning separately from content.
        "reasoning_content": "（mock 原生思考）整理配置键出处与条件访问，确认下一步应调用 %s。" % name,
        "tool_calls": [{"id": "call_%s" % (done + 1), "type": "function",
                        "function": {"name": name, "arguments": "{}"}}],
    }


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        mode = os.environ.get("MOCK_LLM_MODE", "normal")
        if mode == "http401":
            self._send(401, {"error": {"message": "Invalid API key (mock)"}})
            return
        if mode == "bad_json":
            self._send(200, None, raw="not-json{")
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            REQUESTS.append(payload)
            done = sum(1 for m in payload.get("messages", [])
                       if m.get("role") == "tool")
            seq = SKIP_SEQUENCES.get(mode, SEQUENCE)
            if mode == "early_stop" or done >= len(seq):
                msg = {"role": "assistant", "content": "所有必需步骤已完成。",
                       "reasoning_content": "（mock 原生思考）所有必需步骤已完成，无需再调用工具。",
                       "tool_calls": []}
            else:
                note = "思考：跳过门禁步骤（用于测试硬性门禁）。" \
                    if mode in SKIP_SEQUENCES else ""
                msg = _message(seq[done], done, note)
            # Deterministic mock usage so token accounting is testable.
            usage = {"prompt_tokens": 120, "completion_tokens": 24,
                     "total_tokens": 144}
            self._send(200, {"choices": [{"message": msg, "finish_reason":
                                          "stop" if not msg.get("tool_calls")
                                          else "tool_calls"}],
                             "usage": usage})
        except Exception as exc:
            self._send(500, {"error": {"message": "mock error: %s" % exc}})

    def _send(self, status, obj, raw=None):
        body = raw if raw is not None else json.dumps(obj, ensure_ascii=False)
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt, *args):
        pass


def start(mode="normal"):
    os.environ["MOCK_LLM_MODE"] = mode
    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever)
    thread.daemon = True
    thread.start()
    return server, thread, server.server_address[1]


def stop(server, thread):
    server.shutdown()
    server.server_close()
    thread.join(timeout=3)
