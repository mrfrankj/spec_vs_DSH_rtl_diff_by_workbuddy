#!/usr/bin/env python3
"""环境自检：不调用 LLM、不写任何产物，只核对配置解析结果与输入路径。

用法：
    python3 check_env.py             # 默认使用工程内 spec/ 目录（路径随工程自动解析）
    python3 check_env.py --spec ... --rtl ... --companion-dir ...   # 显式指定输入

退出码：0 = 配置与输入就绪；1 = 存在阻塞项（缺 API-KEY / 必需输入不存在）。
改配置 → 自检（本脚本）→ 运行（python3 agent/main.py）。
"""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from agent import config as cfgmod  # noqa: E402


def mask(value):
    if not value:
        return "(未设置)"
    if len(value) <= 10:
        return value[:2] + "***"
    return value[:6] + "..." + value[-4:] + "（长度 %s）" % len(value)


def main(argv=None):
    p = argparse.ArgumentParser(
        description="检查 LLM 配置与 spec/RTL/配套文档输入路径（不联网、不写产物）")
    p.add_argument("--config", help="运行配置 JSON；缺省 config/agent_config.json")
    p.add_argument("--local", action="store_true", help="使用 Windows 本地路径")
    p.add_argument("--project-root", help="CentOS 工程根路径")
    p.add_argument("--spec", help="spec 文档路径；覆盖配置")
    p.add_argument("--rtl", help="RTL 代码路径；覆盖配置")
    p.add_argument("--companion-dir", help="配套文档目录；覆盖配置")
    args = p.parse_args(argv)

    try:
        cfg = cfgmod.load_config(args.config)
    except Exception as exc:
        print("FAIL 无法读取配置：%s" % exc)
        return 1

    settings = cfgmod.llm_settings(cfg)
    lcfg = cfg.get("llm", {})
    inputs = cfg.get("inputs", {})
    fatal = []

    print("=== 配置文件 ===")
    print("  path          : %s" % cfg.get("_path", ""))
    print("=== LLM 解析结果（配置文件 + 环境变量覆盖后）===")
    print("  provider      : %s" % settings["provider"])
    print("  protocol      : %s" % settings["api_protocol"])
    print("  model         : %s" % settings["model"])
    print("  base_url      : %s" % settings["base_url"])
    print("  api_key_env   : %s" % settings["api_key_env"])
    print("  api_key       : %s" % mask(settings["api_key"]))
    print("  thinking      : %s（字段=%s，启用值=%s）" % (
        settings["thinking"],
        settings["thinking_param"] or "(省略该字段)",
        settings["thinking_enabled_value"]))
    print("  full log      : %s" % settings["log_full_interaction"])

    opens = cfgmod.open_output_settings(cfg)
    print("=== 结果文件自动打开 ===")
    print("  enabled       : %s" % opens["enabled"])
    print("  files         : %s" % ", ".join(opens["names"]))

    print("=== 环境变量（覆盖项）===")
    for label, name in (("模型覆盖", lcfg.get("model_env", "QWEN_MODEL")),
                        ("端点覆盖", lcfg.get("base_url_env", "LLM_BASE_URL")),
                        ("项目根", cfg.get("paths", {}).get(
                            "server_project_root_env", "AGENT_PROJECT_ROOT"))):
        value = os.environ.get(name, "")
        print("  %-10s %-22s %s" % (label, name, value or "(未设置)"))

    if not settings["api_key"]:
        fatal.append("缺少 API-KEY：请先 export %s='你的 key'"
                     % settings["api_key_env"])

    print("=== 输入路径 ===")
    spec = args.spec or cfgmod.default_spec(cfg, local=args.local)
    rtl = args.rtl or cfgmod.default_rtl(cfg, local=args.local)
    companion = args.companion_dir or cfgmod.default_companion_dir(cfg, local=args.local)
    concepts = cfgmod.concepts_path(cfg)
    checks = cfgmod.checks_path(cfg)
    logic_rules = cfgmod.logic_rules_path(cfg)
    checks_list = [
        ("spec 文档", spec, True, os.path.isfile(spec)),
        ("RTL 代码", rtl, True, os.path.isfile(rtl) or os.path.isdir(rtl)),
        ("配套文档目录", companion, False, os.path.isdir(companion)),
        ("偏移/存在性规则", concepts, True, os.path.isfile(concepts)),
        ("类别词表", checks, True, os.path.isfile(checks)),
        ("代码逻辑对应规则", logic_rules, True, os.path.isfile(logic_rules)),
    ]
    for label, path, required, exists in checks_list:
        mark = "OK" if exists else ("缺失" if required else "可选·未找到")
        print("  %-16s %-12s %s" % (label, mark, path))
        if required and not exists:
            fatal.append("%s 不存在：%s" % (label, path))

    # 可选：验证 spec 文本可被 stdlib 阅读器抽取（不写产物）
    if spec and os.path.isfile(spec):
        try:
            from agent import readers
            text, meta = readers.read_spec(spec)
            print("  spec 抽取      : %s（%s，%s 字符，%s 页）" %
                  ("OK" if text.strip() else "FAIL", meta.get("backend", "?"),
                   len(text), meta.get("pages", 0)))
            if not text.strip():
                fatal.append("spec 无可抽取文本（扫描版需 OCR，本 Agent 不支持）")
        except Exception as exc:
            print("  spec 抽取      : FAIL（%s）" % exc)
            fatal.append("spec 文本抽取失败：%s" % exc)

    print("=== 结论 ===")
    if fatal:
        for item in fatal:
            print("  [FAIL] %s" % item)
        print("  修复后重跑本脚本；全部 OK 再执行：python3 agent/main.py --verbose")
        return 1
    print("  [OK] 配置与输入就绪。下一步：python3 agent/main.py --verbose")
    return 0


if __name__ == "__main__":
    sys.exit(main())
