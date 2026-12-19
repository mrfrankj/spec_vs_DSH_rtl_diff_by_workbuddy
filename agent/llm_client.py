"""OpenAI-compatible Chat Completions client (Python 3.6 stdlib only).

Qwen3.8-Max (DashScope OpenAI-compatible mode) is the default; any service
implementing the same endpoint and tool_calls format works by changing
model/base_url/key env in config.
"""
import json
import urllib.error
import urllib.request


class LLMError(RuntimeError):
    pass


def endpoint(base_url):
    base = (base_url or "").rstrip("/")
    if base.endswith("/chat/completions"):
        return base
    return base + "/chat/completions"


def usage_of(payload):
    """Extract token usage from an OpenAI-compatible response (0 when absent)."""
    raw = (payload or {}).get("usage") or {}

    def as_int(value):
        try:
            return int(value)
        except (ValueError, TypeError):
            return 0

    return {
        "prompt_tokens": as_int(raw.get("prompt_tokens")),
        "completion_tokens": as_int(raw.get("completion_tokens")),
        "total_tokens": as_int(raw.get("total_tokens")),
    }


def reasoning_of(message):
    """Return the model's native thinking content when the provider sends it.

    Thinking-mode models (e.g. Qwen3.8-Max) return reasoning_content
    alongside content. Other OpenAI-compatible providers may omit it; callers
    treat that as empty. Some gateways use reasoning_content in streaming
    deltas; non-streaming responses use the message field captured here.
    """
    value = (message or {}).get("reasoning_content") or ""
    return value if isinstance(value, str) else str(value)


def accumulate(acc, usage):
    """Add one call's usage into the cumulative accumulator, with per-call log."""
    for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
        acc[key] = acc.get(key, 0) + usage.get(key, 0)
    acc["calls"] = acc.get("calls", 0) + 1
    acc.setdefault("per_call", []).append(dict(usage))
    return acc


def chat(messages, tools, settings, usage_acc=None):
    """Return the assistant message dict from one Chat Completions call.

    When usage_acc is provided, token usage from the response is accumulated
    into it (see usage_of / accumulate), enabling task token reporting.
    """
    key = settings.get("api_key", "")
    if not key:
        raise LLMError("缺少 LLM API-KEY：请先导出环境变量 %s" %
                       settings.get("api_key_env", "DASHSCOPE_API_KEY"))
    payload = {
        "model": settings.get("model", "qwen3.8-max"),
        "messages": messages,
        "stream": False,
        "temperature": settings.get("temperature", 0.6),
        "tools": tools,
    }
    # Only send the thinking field when configured. Setting thinking_param to
    # "" lets the same client work with LLMs that reject unknown fields. The
    # field name AND its on/off values are config-driven so switching to a
    # gateway that expects e.g. "enable_thinking": true needs no code change.
    think_param = settings.get("thinking_param", "thinking")
    if think_param:
        enabled = settings.get("thinking_enabled_value", {"type": "enabled"})
        disabled = settings.get("thinking_disabled_value", {"type": "disabled"})
        payload[think_param] = enabled if settings.get("thinking") else disabled
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        endpoint(settings.get("base_url",
                              "https://dashscope.aliyuncs.com/compatible-mode/v1")),
        data=data,
        headers={"Content-Type": "application/json",
                 "Authorization": "Bearer " + key},
        method="POST")
    try:
        with urllib.request.urlopen(req, timeout=settings.get("timeout", 120)) as resp:
            body = resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:800]
        raise LLMError("LLM HTTP %s：%s" % (exc.code, detail)) from exc
    except (urllib.error.URLError, OSError) as exc:
        raise LLMError("LLM 网络错误：%s" % exc) from exc
    try:
        parsed = json.loads(body)
        if usage_acc is not None:
            accumulate(usage_acc, usage_of(parsed))
        return parsed["choices"][0]["message"]
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise LLMError("LLM 响应格式无法解析：%s；前 400 字符=%s" %
                       (exc, body[:400])) from exc


def tool_calls(message):
    """Normalize tool_calls to [{id, name, arguments}]."""
    out = []
    for item in (message or {}).get("tool_calls") or []:
        fn = item.get("function") or {}
        out.append({"id": item.get("id") or "call_%s" % len(out),
                    "name": fn.get("name", ""),
                    "arguments": fn.get("arguments", "{}")})
    return out
