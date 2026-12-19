"""Configuration loader for the spec-vs-RTL bug-finding agent (Python 3.6, stdlib only).

All input/output paths are resolved relative to the directory this project
actually lives in (``ROOT``), so the same config works unchanged on CentOS 8.5
and Windows no matter where the project is copied. No cwd assumption and no
tool installation required.
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DEFAULT_CONFIG = os.path.join(ROOT, "config", "agent_config.json")


def load_config(path=None):
    path = path or DEFAULT_CONFIG
    with open(path, encoding="utf-8") as fh:
        cfg = json.load(fh)
    cfg["_path"] = path
    return cfg


def _norm(path):
    return (path or "").replace("\\", "/")


def _is_abs(path):
    return os.path.isabs(path) or os.path.isabs(_norm(path))


def resolve_project_path(path):
    """把一个路径解析为真实绝对路径：绝对路径原样规范化，相对路径按工程根目录解析。

    这是"项目运行路径不固定、运行时自动适配项目所在路径"的核心：配置里只写相对
    spec 文档（与 spec_rtl_diff.md 同级）的路径，运行时无论被拷贝到哪里都自动解析。
    """
    if not path:
        return path
    if _is_abs(path):
        return os.path.normpath(path)
    return os.path.normpath(os.path.join(ROOT, _norm(path)))


def server_project_root(cfg, override=None):
    """CentOS 项目根路径：命令行 > 环境变量 > 配置文件 > 工程实际所在目录。"""
    paths = cfg.get("paths", {})
    env_name = paths.get("server_project_root_env") or "AGENT_PROJECT_ROOT"
    env_value = os.environ.get(env_name, "").strip()
    configured = (paths.get("server_project_root") or "").strip()
    value = override or env_value or configured or ROOT
    value = _norm(value).rstrip("/")
    return value + "/"


def default_spec(cfg, local=False):
    inputs = cfg.get("inputs", {})
    path = inputs.get("spec") or inputs.get("default_spec") or ""
    return resolve_project_path(path)


def default_rtl(cfg, local=False):
    inputs = cfg.get("inputs", {})
    path = inputs.get("rtl") or inputs.get("default_rtl") or ""
    return resolve_project_path(path)


def default_companion_dir(cfg, local=False):
    inputs = cfg.get("inputs", {})
    path = inputs.get("companion_dir") or inputs.get("default_companion_dir") or ""
    return resolve_project_path(path)


def rtl_extensions(cfg):
    return tuple(e.lower() for e in (cfg.get("inputs", {}).get("rtl_extensions") or
                                     [".sv", ".svh", ".v", ".vh"]))


def companion_patterns(cfg):
    return list(cfg.get("inputs", {}).get("companion_patterns") or [])


def default_out(cfg):
    name = cfg.get("paths", {}).get("output_dir_name") or "output"
    if _is_abs(name):
        return name
    return os.path.join(ROOT, name)


def open_output_settings(cfg):
    """运行结束后自动打开的结果文件清单（spec 与 RTL 差异报告，html/md）。"""
    rt = cfg.get("runtime", {})
    defaults = ["SPEC_RTL_DIFF_REPORT.html", "SPEC_RTL_DIFF_REPORT.md"]
    return {
        "enabled": bool(rt.get("open_outputs", True)),
        "names": list(rt.get("open_output_files") or defaults),
    }


def _config_file(cfg, key, fallback):
    name = cfg.get("paths", {}).get(key) or fallback
    if os.path.isabs(name) or os.path.isabs(_norm(name)):
        return name
    return os.path.join(ROOT, "config", name)


def concepts_path(cfg, override=None):
    return override or _config_file(cfg, "concepts_config", "concepts.json")


def checks_path(cfg, override=None):
    return override or _config_file(cfg, "checks_config", "checks.json")


def logic_rules_path(cfg, override=None):
    return override or _config_file(cfg, "logic_rules_config", "logic_rules.json")


def load_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def llm_settings(cfg, model=None, base_url=None, key_env=None):
    lcfg = cfg.get("llm", {})
    env_name = key_env or lcfg.get("api_key_env", "DASHSCOPE_API_KEY")
    return {
        "api_key": os.environ.get(env_name, "").strip(),
        "api_key_env": env_name,
        "provider": lcfg.get("provider", "qwen"),
        "api_protocol": lcfg.get("api_protocol", "openai-chat-completions"),
        "model": model or os.environ.get(lcfg.get("model_env", "QWEN_MODEL"),
                                         lcfg.get("model", "qwen3.8-max")),
        "base_url": (base_url or os.environ.get(
            lcfg.get("base_url_env", "LLM_BASE_URL"),
            lcfg.get("base_url", "https://dashscope.aliyuncs.com/compatible-mode/v1"))).rstrip("/"),
        "max_rounds": int(lcfg.get("max_rounds", 14)),
        "timeout": float(lcfg.get("timeout_seconds", 120)),
        "temperature": float(lcfg.get("temperature", 0.6)),
        "thinking": bool(lcfg.get("thinking", True)),
        "thinking_param": str(lcfg.get("thinking_param", "thinking") or ""),
        "thinking_enabled_value": lcfg.get("thinking_enabled_value", {"type": "enabled"}),
        "thinking_disabled_value": lcfg.get("thinking_disabled_value", {"type": "disabled"}),
        "log_full_interaction": bool(lcfg.get("log_full_interaction", True)),
    }


def model_settings(cfg):
    m = cfg.get("model", {})
    return {"schema_id": m.get("schema_id", "spec_rtl_diff_v1"),
            "source_label": m.get("source_label", "")}


def generator_settings(cfg):
    g = cfg.get("generators", {})
    return {
        "formats": list(g.get("formats") or ["json", "schema", "results",
                                             "diff", "md", "html"]),
        "outputs": dict(g.get("outputs", {})),
        "deterministic": bool(g.get("deterministic", True)),
        "single_source": g.get("single_source", "spec_rtl_diff_model.json"),
    }


def classification_labels(cfg):
    c = cfg.get("classification", {})
    return {
        "spec_requirement": c.get("spec_requirement", "规格要求"),
        "implementation_choice": c.get("implementation_choice", "实现选择"),
        "unconfirmed_inference": c.get("unconfirmed_inference", "尚未确认的推断"),
    }


def rule_settings(cfg):
    r = cfg.get("rules", {})
    return {
        "min_evidence_chars": int(r.get("min_evidence_chars", 2)),
        "require_spec_ref": bool(r.get("require_spec_ref", True)),
        "require_rtl_ref": bool(r.get("require_rtl_ref", True)),
        "flag_value_diff": bool(r.get("flag_value_diff", True)),
        "flag_missing_in_rtl": bool(r.get("flag_missing_in_rtl", True)),
        "flag_extra_in_rtl": bool(r.get("flag_extra_in_rtl", True)),
        "treat_assumption_covered_as_warning":
            bool(r.get("treat_assumption_covered_as_warning", True)),
        "numeric_tolerance": int(r.get("numeric_tolerance", 0)),
    }


