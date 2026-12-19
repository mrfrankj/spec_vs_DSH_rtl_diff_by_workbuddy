"""CLI entry point for the spec-vs-RTL text-diff agent (Python 3.6, stdlib only)."""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from agent import config          # noqa: E402
from agent import llm_client      # noqa: E402
from agent import react           # noqa: E402
from agent import opener          # noqa: E402

EXIT_OK = 0
EXIT_FAIL = 1
EXIT_INPUT = 2
EXIT_NO_KEY = 3
EXIT_LLM = 4
REQUIRED_STEPS = 7


def build_parser():
    p = argparse.ArgumentParser(
        description="Spec 与 RTL 差异检查（spec 文档 + RTL 代码 + 配套文档，LLM 驱动，需 API-KEY）")
    p.add_argument("--spec", help="spec 文档（PDF/DOCX/MD/txt）；覆盖配置")
    p.add_argument("--rtl", help="RTL 代码文件或目录；覆盖配置")
    p.add_argument("--companion-dir", help="配套文档目录（assumptions.txt 等）；覆盖配置")
    p.add_argument("--local", action="store_true", help="兼容旧脚本：输入路径本就随工程位置自动解析，此开关无副作用")
    p.add_argument("--project-root", help="CentOS 工程根路径（仅写入 manifest），缺省为本工程实际所在目录")
    p.add_argument("--out", help="输出目录；缺省本工作区 output/")
    p.add_argument("--config", help="运行配置 JSON")
    p.add_argument("--concepts", help="spec↔RTL 概念规则 JSON")
    p.add_argument("--checks", help="差异类别词表 JSON")
    p.add_argument("--logic-rules", help="RTL 代码逻辑↔spec 描述逐项对应规则 JSON")
    p.add_argument("--model", help="临时指定 LLM 模型")
    p.add_argument("--base-url", help="临时指定 LLM base URL")
    p.add_argument("--api-key-env", help="临时指定 API-KEY 环境变量名")
    p.add_argument("--no-open", action="store_true",
                   help="运行结束后不自动打开结果文件（自动化/CI 用）；默认打开 spec 与 RTL 差异报告 html/md")
    p.add_argument("--verbose", action="store_true")
    return p


def _open_results(cfg, out, no_open=False):
    """脚本末尾自动打开结果文件；--no-open 或 runtime.open_outputs=false 抑制。"""
    setting = config.open_output_settings(cfg)
    return opener.open_result_files(out, names=setting["names"],
                                    enabled=setting["enabled"] and not no_open)


def main(argv=None):
    args = build_parser().parse_args(argv)
    cfg = config.load_config(args.config)
    settings = config.llm_settings(cfg, args.model, args.base_url, args.api_key_env)

    project_root = config.server_project_root(cfg, args.project_root)
    spec = args.spec or config.default_spec(cfg, local=args.local)
    rtl = args.rtl or config.default_rtl(cfg, local=args.local)
    companion = args.companion_dir or config.default_companion_dir(cfg, local=args.local)
    if not spec or not os.path.isfile(spec):
        print("ERROR spec 文档不存在：%s" % spec, file=sys.stderr)
        return EXIT_INPUT
    if not rtl or not (os.path.isfile(rtl) or os.path.isdir(rtl)):
        print("ERROR RTL 代码路径不存在：%s" % rtl, file=sys.stderr)
        return EXIT_INPUT

    out = args.out or config.default_out(cfg)

    if not settings["api_key"]:
        print("ERROR 缺少 LLM API-KEY：请先导出环境变量 %s" %
              settings["api_key_env"], file=sys.stderr)
        return EXIT_NO_KEY

    state_options = {
        "server_project_root": project_root,
        "model_cfg": config.model_settings(cfg),
        "generator_cfg": config.generator_settings(cfg),
        "labels": config.classification_labels(cfg),
        "rule_cfg": config.rule_settings(cfg),
        "rtl_extensions": config.rtl_extensions(cfg),
        "companion_patterns": config.companion_patterns(cfg),
        "concepts_cfg": config.load_json(config.concepts_path(cfg, args.concepts)),
        "checks_cfg": config.load_json(config.checks_path(cfg, args.checks)),
        "logic_cfg": config.load_json(config.logic_rules_path(cfg, args.logic_rules)),
    }

    try:
        agent = react.LLMReActAgent(settings, verbose=args.verbose)
        state = agent.run([spec, rtl, companion], out, **state_options)
    except llm_client.LLMError as exc:
        print("ERROR %s" % exc, file=sys.stderr)
        return EXIT_LLM

    steps = state.get("trace", [])
    usage = state.get("llm", {}).get("usage", {})
    print("Agent finished: steps=%s out=%s model=%s" %
          (len(steps), out, settings["model"]))
    print("Token usage: calls=%s prompt=%s completion=%s total=%s" %
          (usage.get("calls", 0), usage.get("prompt_tokens", 0),
           usage.get("completion_tokens", 0), usage.get("total_tokens", 0)))
    print("LLM interaction log: %s" %
          os.path.join(out, "LLM_INTERACTION_LOG.md"))
    if state.get("llm_error"):
        print("ERROR %s" % state["llm_error"], file=sys.stderr)
        return EXIT_LLM
    validation = state.get("validation", {})
    status = validation.get("status", "FAIL")
    diff_status = validation.get("diff_status", "unknown")
    print("Validation: %s profile=%s errors=%s warnings=%s" %
          (status, validation.get("profile", "?"), len(validation.get("errors", [])),
           len(validation.get("warnings", []))))
    if status != "PASS":
        for err in validation.get("errors", [])[:5]:
            print("  ERROR %s" % err, file=sys.stderr)
        return EXIT_FAIL
    if len(steps) != REQUIRED_STEPS:
        print("ERROR 流程未完成：需要 %s 步，实际 %s 步" %
              (REQUIRED_STEPS, len(steps)), file=sys.stderr)
        return EXIT_FAIL
    # A difference is a valid check result, not a tool failure. Report it
    # but still exit 0 so downstream can read the diff report.
    counts = (state.get("constraint_result") or {}).get("counts") or {}
    print("Diff: %s matched=%s differences=%s (errors=%s warnings=%s)" %
          (diff_status, counts.get("matched", 0), counts.get("differences", 0),
           counts.get("errors", 0), counts.get("warnings", 0)))
    print("RTL potential bugs: %s (spec-required violations)" %
          counts.get("potential_bugs", 0))
    model = state.get("model", {})
    print("Model: checks=%s spec_facts=%s rtl_facts=%s" %
          (len(model.get("comparisons", [])),
           len(model.get("spec_facts", [])),
           len(model.get("rtl_facts", []))))
    print("Generated: %s formats; out=%s" %
          (len(state.get("generation", {}).get("formats", [])), out))
    # 需求：main.py 末尾打开运行结束后 output 目录下的结果文件
    # （spec 与 RTL 差异报告 html/md），打开前修复编码确保可读、无乱码。
    opened = _open_results(cfg, out, no_open=args.no_open)
    if opened:
        print("Opened results: %s" % ", ".join(
            os.path.basename(p) for p in opened))
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
