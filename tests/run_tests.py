"""Self-tests for the spec-vs-RTL bug-finding agent (Python 3.6, stdlib only)."""
import codecs
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

import mock_llm  # noqa: E402

SAMPLE = os.path.join(ROOT, "samples", "mini")
CONFIG = os.path.join(ROOT, "config", "agent_config.json")
MOCK_KEY = "sk-mock-selftest"
KEY_ENV = "DASHSCOPE_API_KEY"
MODEL_ENV = "QWEN_MODEL"
CUSTOM_ENV = "CUSTOM_LLM_KEY"
BEGIN_MARK = "===== LLM_INTERACTION_LOG BEGIN (identical to output/LLM_INTERACTION_LOG.md) ====="
END_MARK = "===== LLM_INTERACTION_LOG END ====="
REQUIRED_STEPS = 7
OUT_FILES = ("spec_rtl_diff_model.json", "spec_rtl_diff_schema.json",
             "DIFF_RESULTS.md", "DIFFERENCES.md",
             "SPEC_RTL_DIFF_REPORT.md", "SPEC_RTL_DIFF_REPORT.html",
             "validation.json", "VALIDATION_REPORT.md",
             "AGENT_TRACE.md", "LLM_INTERACTION_LOG.md", "manifest.json")


def _load(p):
    with io.open(p, encoding="utf-8") as fh:
        return json.load(fh)


def _dump(p, obj):
    with io.open(p, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2)


def _inputs(td, mutate=None):
    base = os.path.join(td, "sample")
    if os.path.isdir(base):
        shutil.rmtree(base)
    shutil.copytree(SAMPLE, base)
    spec = os.path.join(base, "spec.md")
    rtl = os.path.join(base, "rtl")
    companion = base
    if mutate:
        mutate(spec, rtl, companion)
    return spec, rtl, companion


class _Mock(object):
    def __enter__(self):
        mock_llm.reset()
        self.server, self.thread, self.port = mock_llm.start("normal")
        return self.port

    def __exit__(self, *a):
        mock_llm.stop(self.server, self.thread)


def _run(inp, out, port, mode=None, extra=None, key_env=KEY_ENV,
         config=None, env_extra=None):
    env = os.environ.copy()
    for name in (KEY_ENV, CUSTOM_ENV, MODEL_ENV, "LLM_BASE_URL"):
        env.pop(name, None)
    env[key_env] = MOCK_KEY
    env["LLM_BASE_URL"] = "http://127.0.0.1:%s" % port
    env["NO_PROXY"] = "127.0.0.1,localhost"
    env["no_proxy"] = "127.0.0.1,localhost"
    env["MOCK_LLM_MODE"] = mode or os.environ.get("MOCK_LLM_MODE", "normal")
    env.update(env_extra or {})
    cmd = [sys.executable, os.path.join(ROOT, "agent", "main.py"),
           "--spec", inp[0], "--rtl", inp[1], "--companion-dir", inp[2],
           "--out", out, "--no-open"]
    if config:
        cmd += ["--config", config]
    if key_env != KEY_ENV:
        cmd += ["--api-key-env", key_env]
    if extra:
        cmd += extra
    proc = subprocess.run(cmd, env=env, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, universal_newlines=True)
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def _replace_in_rtl(rtl, old, new):
    for root, dirs, files in os.walk(rtl):
        for name in files:
            if name.endswith((".sv", ".v", ".vh", ".svh")):
                p = os.path.join(root, name)
                text = io.open(p, encoding="utf-8").read()
                if old in text:
                    io.open(p, "w", encoding="utf-8").write(text.replace(old, new))
                    return True
    return False


class Collector(unittest.TestResult):
    def __init__(self):
        unittest.TestResult.__init__(self)
        self.cases = []

    def addSuccess(self, test):
        unittest.TestResult.addSuccess(self, test)
        self.cases.append({"test": str(test), "status": "PASS", "detail": ""})

    def addFailure(self, test, err):
        unittest.TestResult.addFailure(self, test, err)
        self.cases.append({"test": str(test), "status": "FAIL", "detail": str(err[1])})

    def addError(self, test, err):
        unittest.TestResult.addError(self, test, err)
        self.cases.append({"test": str(test), "status": "ERROR", "detail": str(err[1])})


class Tests(unittest.TestCase):
    def test_01_full_chain(self):
        with _Mock() as port, tempfile.TemporaryDirectory() as td:
            inp = _inputs(td)
            out = os.path.join(td, "out")
            code, log = _run(inp, out, port)
            self.assertEqual(code, 0, log)
            for rel in ("spec_rtl_diff_model.json", "spec_rtl_diff_schema.json",
                        "DIFF_RESULTS.md", "DIFFERENCES.md", "manifest.json"):
                self.assertTrue(os.path.isfile(os.path.join(out, rel)), rel)

    def test_02_seven_steps(self):
        with _Mock() as port, tempfile.TemporaryDirectory() as td:
            inp = _inputs(td)
            out = os.path.join(td, "out")
            self.assertEqual(_run(inp, out, port)[0], 0)
            m = _load(os.path.join(out, "manifest.json"))
            self.assertEqual(m["llm"]["rounds"], REQUIRED_STEPS)
            self.assertTrue(os.path.isfile(os.path.join(out, "AGENT_TRACE.md")))

    def test_03_model_fields(self):
        with _Mock() as port, tempfile.TemporaryDirectory() as td:
            inp = _inputs(td)
            out = os.path.join(td, "out")
            self.assertEqual(_run(inp, out, port)[0], 0)
            m = _load(os.path.join(out, "spec_rtl_diff_model.json"))
            self.assertEqual(m["schema_id"], "spec_rtl_diff_v1")
            self.assertTrue(m["spec_facts"])
            self.assertTrue(m["rtl_facts"])
            self.assertTrue(m["comparisons"])
            self.assertGreaterEqual(len(m["comparisons"]), 40)

    def test_04_all_csr_numbers_match_on_clean_input(self):
        with _Mock() as port, tempfile.TemporaryDirectory() as td:
            inp = _inputs(td)
            out = os.path.join(td, "out")
            self.assertEqual(_run(inp, out, port)[0], 0)
            m = _load(os.path.join(out, "spec_rtl_diff_model.json"))
            self.assertTrue(all(c["status"] == "MATCH" for c in m["comparisons"]))
            v = _load(os.path.join(out, "validation.json"))
            self.assertEqual(v["diff_status"], "PASS")

    def test_05_checks_all_categories(self):
        cj = _load(os.path.join(ROOT, "config", "checks.json"))
        ids = set(c["id"] for c in cj["checks"])
        for needed in ("MATCH", "VALUE_DIFF", "MISSING_IN_RTL", "EXTRA_IN_RTL"):
            self.assertIn(needed, ids)

    def test_06_value_diff_detected(self):
        def mutate(spec, rtl, comp):
            self.assertTrue(_replace_in_rtl(rtl, "CSR_MISELECT    = 12'h350",
                                            "CSR_MISELECT    = 12'h999"))
        with _Mock() as port, tempfile.TemporaryDirectory() as td:
            inp = _inputs(td, mutate)
            out = os.path.join(td, "out")
            code, log = _run(inp, out, port)
            self.assertEqual(code, 0, log)
            m = _load(os.path.join(out, "spec_rtl_diff_model.json"))
            self.assertIn("CSR_ADDR_M_MISELECT",
                          [d["id"] for d in m["differences"]
                           if d["status"] == "VALUE_DIFF"])

    def test_07_missing_in_rtl_detected(self):
        def mutate(spec, rtl, comp):
            p = os.path.join(rtl, "aia_csr_pkg.sv")
            text = io.open(p, encoding="utf-8").read()
            text = "\n".join(l for l in text.splitlines() if "CSR_MIREG" not in l)
            io.open(p, "w", encoding="utf-8").write(text)
        with _Mock() as port, tempfile.TemporaryDirectory() as td:
            inp = _inputs(td, mutate)
            out = os.path.join(td, "out")
            code, log = _run(inp, out, port)
            self.assertEqual(code, 0, log)
            m = _load(os.path.join(out, "spec_rtl_diff_model.json"))
            self.assertIn("CSR_ADDR_M_MIREG",
                          [d["id"] for d in m["differences"]
                           if d["status"] == "MISSING_IN_RTL"])

    def test_08_extra_in_rtl_detected(self):
        def mutate(spec, rtl, comp):
            text = io.open(spec, encoding="utf-8").read()
            text = text.replace("miselect\nMachine indirect register select",
                                "miselect_x\nMachine indirect register select")
            io.open(spec, "w", encoding="utf-8").write(text)
        with _Mock() as port, tempfile.TemporaryDirectory() as td:
            inp = _inputs(td, mutate)
            out = os.path.join(td, "out")
            code, log = _run(inp, out, port)
            self.assertEqual(code, 0, log)
            m = _load(os.path.join(out, "spec_rtl_diff_model.json"))
            self.assertIn("EXTRA_IN_RTL", [d["status"] for d in m["differences"]])

    def test_09_spec_refs_present(self):
        with _Mock() as port, tempfile.TemporaryDirectory() as td:
            inp = _inputs(td)
            out = os.path.join(td, "out")
            self.assertEqual(_run(inp, out, port)[0], 0)
            m = _load(os.path.join(out, "spec_rtl_diff_model.json"))
            for fact in m["spec_facts"]:
                self.assertTrue(fact["ref"])

    def test_10_rtl_refs_present(self):
        with _Mock() as port, tempfile.TemporaryDirectory() as td:
            inp = _inputs(td)
            out = os.path.join(td, "out")
            self.assertEqual(_run(inp, out, port)[0], 0)
            m = _load(os.path.join(out, "spec_rtl_diff_model.json"))
            for fact in m["rtl_facts"]:
                self.assertTrue(fact["ref"])

    def test_11_idempotent(self):
        with _Mock() as port, tempfile.TemporaryDirectory() as td:
            inp = _inputs(td)
            o1, o2 = os.path.join(td, "o1"), os.path.join(td, "o2")
            self.assertEqual(_run(inp, o1, port)[0], 0)
            self.assertEqual(_run(inp, o2, port)[0], 0)
            for rel in ("spec_rtl_diff_model.json", "spec_rtl_diff_schema.json",
                        "DIFF_RESULTS.md", "DIFFERENCES.md",
                        "SPEC_RTL_DIFF_REPORT.md", "SPEC_RTL_DIFF_REPORT.html"):
                a = io.open(os.path.join(o1, rel), "rb").read()
                b = io.open(os.path.join(o2, rel), "rb").read()
                self.assertEqual(a, b, rel)

    def test_12_config_driven(self):
        with _Mock() as port, tempfile.TemporaryDirectory() as td:
            inp = _inputs(td)
            out = os.path.join(td, "out")
            code, log = _run(inp, out, port, extra=["--model", "custom-model"])
            self.assertEqual(code, 0, log)
            m = _load(os.path.join(out, "manifest.json"))
            self.assertEqual(m["llm"]["model"], "custom-model")

    def test_13_inputs_readonly(self):
        with _Mock() as port, tempfile.TemporaryDirectory() as td:
            inp = _inputs(td)
            before = io.open(inp[0], "rb").read()
            before_rtl = io.open(os.path.join(inp[1], "aia_csr.sv"), "rb").read()
            out = os.path.join(td, "out")
            self.assertEqual(_run(inp, out, port)[0], 0)
            self.assertEqual(before, io.open(inp[0], "rb").read())
            self.assertEqual(before_rtl,
                             io.open(os.path.join(inp[1], "aia_csr.sv"), "rb").read())

    def test_14_missing_spec(self):
        with _Mock() as port, tempfile.TemporaryDirectory() as td:
            inp = _inputs(td)
            code, log = _run((os.path.join(td, "none"), inp[1], inp[2]),
                             os.path.join(td, "out"), port)
            self.assertEqual(code, 2, log)
            self.assertIn("spec 文档不存在", log)

    def test_15_missing_rtl(self):
        with _Mock() as port, tempfile.TemporaryDirectory() as td:
            inp = _inputs(td)
            code, log = _run((inp[0], os.path.join(td, "none"), inp[2]),
                             os.path.join(td, "out"), port)
            self.assertEqual(code, 2, log)
            self.assertIn("RTL 代码路径不存在", log)

    def test_16_empty_spec(self):
        def mutate(spec, rtl, comp):
            io.open(spec, "w", encoding="utf-8").write("   \n")
        with _Mock() as port, tempfile.TemporaryDirectory() as td:
            inp = _inputs(td, mutate)
            code, log = _run(inp, os.path.join(td, "out"), port)
            self.assertEqual(code, 1, log)
            self.assertIn("无可抽取文本", log)

    def test_17_no_rtl_files(self):
        def mutate(spec, rtl, comp):
            for name in os.listdir(rtl):
                os.remove(os.path.join(rtl, name))
        with _Mock() as port, tempfile.TemporaryDirectory() as td:
            inp = _inputs(td, mutate)
            code, log = _run(inp, os.path.join(td, "out"), port)
            self.assertEqual(code, 1, log)
            self.assertIn("RTL 目录无代码文件", log)

    def test_18_no_api_key(self):
        with _Mock() as port, tempfile.TemporaryDirectory() as td:
            inp = _inputs(td)
            env = os.environ.copy()
            env["LLM_BASE_URL"] = "http://127.0.0.1:%s" % port
            env.pop(KEY_ENV, None)
            proc = subprocess.run(
                [sys.executable, os.path.join(ROOT, "agent", "main.py"),
                 "--spec", inp[0], "--rtl", inp[1], "--companion-dir", inp[2],
                 "--out", os.path.join(td, "out")],
                env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                universal_newlines=True)
            self.assertEqual(proc.returncode, 3, proc.stdout + proc.stderr)

    def _mode_case(self, mode, expect_code):
        with tempfile.TemporaryDirectory() as td:
            server, thread, port = mock_llm.start(mode)
            try:
                inp = _inputs(td)
                code, log = _run(inp, os.path.join(td, "out"), port, mode=mode)
                self.assertEqual(code, expect_code, log)
            finally:
                mock_llm.stop(server, thread)

    def test_19_llm_http_error(self):
        self._mode_case("http401", 4)

    def test_20_llm_bad_json(self):
        self._mode_case("bad_json", 4)

    def test_21_early_stop(self):
        self._mode_case("early_stop", 1)

    def test_22_gate_skip_model(self):
        with tempfile.TemporaryDirectory() as td:
            server, thread, port = mock_llm.start("skip_model")
            try:
                inp = _inputs(td)
                code, log = _run(inp, os.path.join(td, "out"), port, mode="skip_model")
                self.assertEqual(code, 1, log)
                self.assertIn("硬性门禁", log)
            finally:
                mock_llm.stop(server, thread)

    def test_23_gate_skip_generate(self):
        self._mode_case("skip_generate", 1)

    def test_24_failure_cleans_stale(self):
        with _Mock() as port, tempfile.TemporaryDirectory() as td:
            inp = _inputs(td)
            out = os.path.join(td, "out")
            self.assertEqual(_run(inp, out, port)[0], 0)
            self.assertTrue(os.path.isfile(os.path.join(out, "manifest.json")))
            os.remove(inp[0])
            code, log = _run(inp, out, port)
            self.assertEqual(code, 2, log)

    def test_25_py36_and_stdlib(self):
        import ast
        for root, dirs, files in os.walk(os.path.join(ROOT, "agent")):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for f in files:
                if f.endswith(".py"):
                    src = io.open(os.path.join(root, f), encoding="utf-8").read()
                    if sys.version_info >= (3, 8):
                        ast.parse(src, filename=f, feature_version=(3, 6))
                    else:
                        ast.parse(src, filename=f)
        third = {"pypdf", "PyPDF2", "docx", "bs4", "lxml", "openai", "requests",
                 "numpy", "pandas", "fitz", "pdfminer"}
        for root, dirs, files in os.walk(os.path.join(ROOT, "agent")):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for f in files:
                if not f.endswith(".py"):
                    continue
                tree = ast.parse(io.open(os.path.join(root, f), encoding="utf-8").read())
                for node in ast.walk(tree):
                    mods = []
                    if isinstance(node, ast.Import):
                        mods = [a.name.split(".")[0] for a in node.names]
                    elif isinstance(node, ast.ImportFrom) and node.level == 0:
                        mods = [(node.module or "").split(".")[0]]
                    for mm in mods:
                        self.assertNotIn(mm, third, f)

    def test_26_no_unrequested_vocabulary_outputs(self):
        forbidden = ("相似度", "阈值", "维度", "策略", "raw_text", "rtl_text",
                     "TEXT_DIFF", "转换方式", "逐行比对", "similarity", "full_text")
        with _Mock() as port, tempfile.TemporaryDirectory() as td:
            inp = _inputs(td)
            out = os.path.join(td, "out")
            code, log = _run(inp, out, port)
            self.assertEqual(code, 0, log)
            inspected = 0
            for name in os.listdir(out):
                path = os.path.join(out, name)
                if not os.path.isfile(path):
                    continue
                try:
                    text = io.open(path, "rb").read().decode("utf-8-sig")
                except UnicodeDecodeError:
                    continue
                inspected += 1
                for word in forbidden:
                    self.assertNotIn(word, text, "%s 含越界表述 %s" % (name, word))
            self.assertGreater(inspected, 5)

    def test_27_no_unrequested_vocabulary_source(self):
        forbidden = ("相似度", "阈值", "维度", "策略", "raw_text", "rtl_text",
                     "TEXT_DIFF", "text_dimension", "full_text", "difflib",
                     "SequenceMatcher", "转换方式")
        code_files = []
        for root in (os.path.join(ROOT, "agent"), os.path.join(ROOT, "config")):
            for dirpath, dirs, names in os.walk(root):
                dirs[:] = [d for d in dirs if d != "__pycache__"]
                for name in names:
                    if name.endswith((".py", ".json")):
                        code_files.append(os.path.join(dirpath, name))
        code_files.append(os.path.join(ROOT, "check_env.py"))
        for path in code_files:
            text = io.open(path, encoding="utf-8").read()
            for word in forbidden:
                self.assertNotIn(word, text, "%s 含越界表述 %s" % (path, word))

    def test_28_token_usage_reported(self):
        with _Mock() as port, tempfile.TemporaryDirectory() as td:
            inp = _inputs(td)
            out = os.path.join(td, "out")
            code, log = _run(inp, out, port)
            self.assertEqual(code, 0, log)
            self.assertIn("total_tokens", log)
            usage = _load(os.path.join(out, "manifest.json"))["llm"]["usage"]
            self.assertGreater(usage["calls"], 0)
            self.assertGreater(usage["total_tokens"], 0)
            self.assertEqual(usage["total_tokens"],
                             usage["prompt_tokens"] + usage["completion_tokens"])
            self.assertEqual(len(usage["per_call"]), usage["calls"])

    def test_29_interaction_logged(self):
        with _Mock() as port, tempfile.TemporaryDirectory() as td:
            inp = _inputs(td)
            out = os.path.join(td, "out")
            code, log = _run(inp, out, port)
            self.assertEqual(code, 0, log)
            self.assertIn("[LLM round 1] Thought:", log)
            text = io.open(os.path.join(out, "LLM_INTERACTION_LOG.md"), encoding="utf-8").read()
            for section in ("LLM 交互日志", "Token 汇总", "逐轮交互"):
                self.assertIn(section, text)

    def test_30_thinking_enabled_and_request_sent(self):
        cfg = _load(CONFIG)
        self.assertIs(cfg["llm"]["thinking"], True)
        self.assertEqual(cfg["llm"]["model"], "qwen3.8-max")
        with _Mock() as port, tempfile.TemporaryDirectory() as td:
            inp = _inputs(td)
            out = os.path.join(td, "out")
            self.assertEqual(_run(inp, out, port)[0], 0)
            self.assertTrue(mock_llm.REQUESTS)
            self.assertEqual(mock_llm.REQUESTS[0].get("model"), "qwen3.8-max")
            self.assertEqual(mock_llm.REQUESTS[0].get("thinking"), {"type": "enabled"})
            self.assertEqual(mock_llm.REQUESTS[0].get("temperature"), 0.6)

    def test_31_native_reasoning_captured(self):
        with _Mock() as port, tempfile.TemporaryDirectory() as td:
            inp = _inputs(td)
            out = os.path.join(td, "out")
            code, log = _run(inp, out, port)
            self.assertEqual(code, 0, log)
            mf = _load(os.path.join(out, "manifest.json"))
            self.assertTrue(mf["llm"]["reasoning_captured"])
            trace = io.open(os.path.join(out, "AGENT_TRACE.md"), encoding="utf-8").read()
            self.assertIn("Reasoning", trace)

    def test_32_interaction_log_identical_to_stdout(self):
        with _Mock() as port, tempfile.TemporaryDirectory() as td:
            inp = _inputs(td)
            out = os.path.join(td, "out")
            code, log = _run(inp, out, port)
            self.assertEqual(code, 0, log)
            diary = log.split(BEGIN_MARK, 1)[1].split(END_MARK, 1)[0].strip("\n")
            file_text = io.open(os.path.join(out, "LLM_INTERACTION_LOG.md"),
                                encoding="utf-8").read().strip("\n")
            self.assertEqual(diary, file_text)
            self.assertFalse(io.open(os.path.join(out, "LLM_INTERACTION_LOG.md"),
                                     "rb").read().startswith(codecs.BOM_UTF8))

    def test_33_log_full_false_simplifies(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = _load(CONFIG)
            cfg["llm"]["log_full_interaction"] = False
            cc = os.path.join(td, "config.json")
            _dump(cc, cfg)
            with _Mock() as port:
                inp = _inputs(td)
                out = os.path.join(td, "out")
                code, log = _run(inp, out, port, config=cc)
                self.assertEqual(code, 0, log)
                text = io.open(os.path.join(out, "LLM_INTERACTION_LOG.md"), encoding="utf-8").read()
                for section in ("发给 LLM 的请求消息", "LLM 原始响应", "回传 / 追问消息"):
                    self.assertNotIn(section, text)

    def test_34_thinking_field_config_driven(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = _load(CONFIG)
            cfg["llm"]["thinking_param"] = "enable_thinking"
            cfg["llm"]["thinking_enabled_value"] = True
            cfg["llm"]["thinking_disabled_value"] = False
            cc = os.path.join(td, "config.json")
            _dump(cc, cfg)
            with _Mock() as port:
                inp = _inputs(td)
                out = os.path.join(td, "out")
                self.assertEqual(_run(inp, out, port, config=cc)[0], 0)
                self.assertEqual(mock_llm.REQUESTS[0]["enable_thinking"], True)
                self.assertNotIn("thinking", mock_llm.REQUESTS[0])

    def test_35_check_env_selfcheck(self):
        check_env = os.path.join(ROOT, "check_env.py")
        self.assertTrue(os.path.isfile(check_env))
        with tempfile.TemporaryDirectory() as td:
            inp = _inputs(td)
            base = os.environ.copy()
            for name in (KEY_ENV, MODEL_ENV, "LLM_BASE_URL"):
                base.pop(name, None)
            cmd = [sys.executable, check_env,
                   "--spec", inp[0], "--rtl", inp[1], "--companion-dir", inp[2]]
            proc = subprocess.run(cmd, env=base, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, universal_newlines=True)
            self.assertEqual(proc.returncode, 1, proc.stdout)
            self.assertIn("qwen3.8-max", proc.stdout)
            base[KEY_ENV] = MOCK_KEY
            proc2 = subprocess.run(cmd, env=base, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, universal_newlines=True)
            self.assertEqual(proc2.returncode, 0, proc2.stdout)
            self.assertIn("[OK]", proc2.stdout)

    def test_36_all_outputs_present(self):
        with _Mock() as port, tempfile.TemporaryDirectory() as td:
            inp = _inputs(td)
            out = os.path.join(td, "out")
            code, log = _run(inp, out, port)
            self.assertEqual(code, 0, log)
            for rel in OUT_FILES:
                self.assertTrue(os.path.isfile(os.path.join(out, rel)), rel)
            declared = _load(os.path.join(out, "manifest.json"))["outputs"]
            for rel in OUT_FILES:
                self.assertIn(rel, declared)

    def test_37_paths_auto_adapt_to_project_location(self):
        from agent import config as cfgmod
        cfg = _load(CONFIG)
        for getter in (cfgmod.default_spec, cfgmod.default_rtl, cfgmod.default_companion_dir):
            resolved = getter(cfg)
            self.assertTrue(os.path.isabs(resolved), resolved)
            self.assertTrue(resolved.startswith(ROOT), resolved)
        self.assertTrue(os.path.isfile(cfgmod.default_spec(cfg)))
        self.assertTrue(os.path.isdir(cfgmod.default_rtl(cfg)))
        rtl_files = [f for f in os.listdir(cfgmod.default_rtl(cfg)) if f.endswith(".sv")]
        self.assertEqual(len(rtl_files), 3)

    def test_38_role_reframed_to_deep_bug_finding(self):
        from agent import react
        self.assertIn("IC 验证专家", react.SYSTEM_PROMPT)
        self.assertIn("全面、深入、细致", react.SYSTEM_PROMPT)
        self.assertIn("所有与 spec 描述不符", react.SYSTEM_PROMPT)
        joined = " ".join(t["function"]["description"] for t in react.TOOL_DEFS)
        self.assertIn("差异报告", joined)

    def test_39_potential_bug_from_injected_value_diff(self):
        def mutate(spec, rtl, comp):
            self.assertTrue(_replace_in_rtl(rtl, "CSR_MISELECT    = 12'h350",
                                            "CSR_MISELECT    = 12'h999"))
        with _Mock() as port, tempfile.TemporaryDirectory() as td:
            inp = _inputs(td, mutate)
            out = os.path.join(td, "out")
            self.assertEqual(_run(inp, out, port)[0], 0)
            m = _load(os.path.join(out, "spec_rtl_diff_model.json"))
            bugs = m["potential_bugs"]
            self.assertTrue(any(b["id"] == "CSR_ADDR_M_MISELECT" for b in bugs))
            d = [x for x in m["differences"] if x["id"] == "CSR_ADDR_M_MISELECT"][0]
            self.assertTrue(d["potential_bug"])
            self.assertEqual(d["classification"], "spec_requirement")

    def test_40_potential_bug_pure_derivation(self):
        from agent.checker import derive_potential_bugs
        model = {"differences": [
            {"id": "A", "classification": "spec_requirement", "status": "VALUE_DIFF"},
            {"id": "B", "classification": "spec_requirement", "status": "MISSING_IN_RTL"},
            {"id": "C", "classification": "implementation_choice", "status": "VALUE_DIFF"},
            {"id": "D", "classification": "unconfirmed_inference", "status": "EXTRA_IN_RTL"},
        ]}
        bugs = derive_potential_bugs(model)
        self.assertEqual([b["id"] for b in bugs], ["A", "B"])
        flags = {d["id"]: d["potential_bug"] for d in model["differences"]}
        self.assertEqual(flags, {"A": True, "B": True, "C": False, "D": False})

    def test_41_opener_opens_diff_html_and_md(self):
        from agent import opener
        with tempfile.TemporaryDirectory() as td:
            for name in ("SPEC_RTL_DIFF_REPORT.html", "SPEC_RTL_DIFF_REPORT.md",
                         "DIFFERENCES.md"):
                io.open(os.path.join(td, name), "w", encoding="utf-8").write(name)
            seen = []
            launch = lambda path: seen.append(path) or True
            opened = opener.open_result_files(td, launcher=launch)
            self.assertEqual([os.path.basename(p) for p in opened],
                             ["SPEC_RTL_DIFF_REPORT.html", "SPEC_RTL_DIFF_REPORT.md"])
            with io.open(os.devnull, "w") as dn, contextlib.redirect_stdout(dn):
                self.assertEqual(opener.open_result_files(
                    td, launcher=lambda path: False), [])

    def test_42_open_files_config_driven_and_main_wires_opener(self):
        from agent import config as cfgmod
        cfg = _load(CONFIG)
        setting = cfgmod.open_output_settings(cfg)
        self.assertTrue(setting["enabled"])
        self.assertEqual(setting["names"],
                         ["SPEC_RTL_DIFF_REPORT.html", "SPEC_RTL_DIFF_REPORT.md"])
        src = io.open(os.path.join(ROOT, "agent", "main.py"), encoding="utf-8").read()
        tail = src.split('if __name__ == "__main__":', 1)[0]
        self.assertIn("_open_results(", tail)
        self.assertIn("--no-open", src)

    def test_43_opened_results_bom_utf8_control_free_log_untouched(self):
        from agent import opener
        with _Mock() as port, tempfile.TemporaryDirectory() as td:
            inp = _inputs(td)
            out = os.path.join(td, "out")
            self.assertEqual(_run(inp, out, port)[0], 0)
            opened = opener.open_result_files(out, names=opener.DEFAULT_RESULT_FILES,
                                              launcher=lambda p: True)
            self.assertEqual(len(opened), 2)
            for name in ("SPEC_RTL_DIFF_REPORT.html", "SPEC_RTL_DIFF_REPORT.md"):
                raw = io.open(os.path.join(out, name), "rb").read()
                self.assertTrue(raw.startswith(codecs.BOM_UTF8), name)
                text = raw.decode("utf-8-sig")
                for ch in text:
                    self.assertTrue(ord(ch) >= 32 or ch in "\n\r\t", name)

    def test_44_opener_repairs_legacy_encoding(self):
        from agent import opener
        with tempfile.TemporaryDirectory() as td:
            no_bom = os.path.join(td, "SPEC_RTL_DIFF_REPORT.html")
            io.open(no_bom, "wb").write("中文差异".encode("utf-8"))
            gbk = os.path.join(td, "SPEC_RTL_DIFF_REPORT.md")
            io.open(gbk, "wb").write("差异报告 中文\x01".encode("gbk"))
            seen = []
            opened = opener.open_result_files(td, launcher=lambda p: seen.append(p) or True)
            self.assertEqual(len(opened), 2)
            for path in opened:
                self.assertTrue(io.open(path, "rb").read().startswith(codecs.BOM_UTF8))
            self.assertIn("\\x01", io.open(gbk, encoding="utf-8-sig").read())

    def test_45_readme_lists_actual_inputs_outputs_and_flow(self):
        readme = io.open(os.path.join(ROOT, "README.md"), encoding="utf-8").read()
        for token in ("riscv-interrupts.pdf", "rtl/", "aia_csr.sv",
                      "aplic_regctl.sv", "SPEC_RTL_DIFF_REPORT.md",
                      "SPEC_RTL_DIFF_REPORT.html",
                      "改配置", "自检", "运行", "check_env.py", "拷贝"):
            self.assertIn(token, readme, "README 缺少 %s" % token)

    def _real_run(self, out, port):
        spec = os.path.join(ROOT, "spec", "riscv-interrupts.pdf")
        rtl = os.path.join(ROOT, "rtl")
        comp = os.path.join(ROOT, "rtl")
        return _run((spec, rtl, comp), out, port)

    def test_46_logic_correspondence_covers_all_rtl_files(self):
        with _Mock() as port, tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "out")
            self.assertEqual(self._real_run(out, port)[0], 0)
            m = _load(os.path.join(out, "spec_rtl_diff_model.json"))
            lc = m.get("logic_correspondence", [])
            self.assertTrue(lc, "逻辑对应明细为空")
            files = set(x["file"] for x in lc)
            self.assertEqual(len(files), 13, "未覆盖全部 RTL：%s" % sorted(files))
            for x in lc:
                self.assertTrue(x.get("logic"), x.get("id"))
                self.assertTrue((x.get("spec") or {}).get("value"), x.get("id"))
                if x.get("status") == "MATCH":
                    self.assertTrue((x.get("rtl") or {}).get("value"), x.get("id"))
                else:
                    self.assertIn(x.get("status"),
                                  ("MISSING_IN_RTL", "VALUE_DIFF", "NOT_FOUND"))
            cr = _load(os.path.join(out, "manifest.json"))
            self.assertEqual(cr["logic_correspondence"]["files"], 13)
            self.assertGreaterEqual(cr["logic_correspondence"]["points"], 30)

    def test_47_logic_correspondence_projected_into_reports(self):
        with _Mock() as port, tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "out")
            self.assertEqual(self._real_run(out, port)[0], 0)
            for name in ("SPEC_RTL_DIFF_REPORT.md", "SPEC_RTL_DIFF_REPORT.html",
                         "DIFF_RESULTS.md", "DIFFERENCES.md"):
                text = io.open(os.path.join(out, name), "rb").read().decode("utf-8-sig")
                self.assertIn("RTL 代码逻辑", text, name)
            md_text = io.open(os.path.join(out, "SPEC_RTL_DIFF_REPORT.md"),
                              encoding="utf-8-sig").read()
            for f in ("aia_csr_pkg.sv", "aia_csr.sv", "aia_imsic_file.sv",
                      "aplic_regctl.sv", "aplic_intp.sv", "aplic_top.sv"):
                self.assertIn(f, md_text, f)

    def test_48_logic_rules_config_only_switchable(self):
        from agent import config as cfgmod
        cfg = _load(CONFIG)
        path = cfgmod.logic_rules_path(cfg)
        self.assertTrue(os.path.isfile(path), path)
        data = cfgmod.load_json(path)
        rules = data.get("rules", [])
        self.assertGreaterEqual(len(rules), 30)
        files = set(r.get("file") for r in rules)
        self.assertEqual(len(files), 13)
        src = io.open(os.path.join(ROOT, "agent", "modeler.py"), encoding="utf-8").read()
        for f in files:
            self.assertNotIn('"%s"' % f, src, "代码写死了文件名 %s" % f)

    def test_49_inclrip_rectified_bug_detected_on_real_input(self):
        """真实 DSH 输入：in_clrip 读返回 raw 而非 rectified，被确定性检出为 spec-requirement bug。"""
        with _Mock() as port, tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "out")
            self.assertEqual(self._real_run(out, port)[0], 0)
            m = _load(os.path.join(out, "spec_rtl_diff_model.json"))
            diffs = [d["id"] for d in m["differences"]]
            bugs = [b["id"] for b in m["potential_bugs"]]
            self.assertIn("LOGIC_APLC_INCLRIP_RECTIFIED", diffs)
            self.assertIn("LOGIC_APLC_INCLRIP_RECTIFIED", bugs)
            d = [x for x in m["differences"]
                 if x["id"] == "LOGIC_APLC_INCLRIP_RECTIFIED"][0]
            self.assertEqual(d["status"], "VALUE_DIFF")
            self.assertEqual(d["classification"], "spec_requirement")
            self.assertTrue(d.get("potential_bug"))
            self.assertIn("rectified", d["detail"])
            self.assertIn("raw_input", d["detail"])
            # 双出处：spec 页码 + RTL 文件行号
            self.assertIn("PAGE", d["spec_ref"])
            self.assertIn("aplic_regctl.sv", d["rtl_ref"])
            self.assertIn(":", d["rtl_ref"].split("aplic_regctl.sv")[-1])

    def test_50_clean_csr_constants_all_match_on_real_input(self):
        """干净基线：第2章 44 项 CSR/位号概念全部匹配，无误报。"""
        with _Mock() as port, tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "out")
            self.assertEqual(self._real_run(out, port)[0], 0)
            m = _load(os.path.join(out, "spec_rtl_diff_model.json"))
            self.assertEqual(len(m["comparisons"]), 44)
            matched = [c for c in m["comparisons"] if c.get("status") == "MATCH"]
            self.assertEqual(len(matched), 44)
            value_diffs = [d["id"] for d in m["differences"]
                           if d["status"] == "VALUE_DIFF"]
            # 唯一 VALUE_DIFF 是 APLIC 的 in_clrip 逻辑 bug，不是 CSR 编号误报。
            self.assertEqual(value_diffs, ["LOGIC_APLC_INCLRIP_RECTIFIED"])

    def test_51_commented_code_not_counted_as_implementation(self):
        from agent import loader
        text = ('  localparam A = 1; // localparam B = 2;\n'
                '/* localparam C = 3; */\n'
                '  localparam D = 4;\n')
        code = loader._strip_comments(text)
        self.assertEqual(len(code), len(text))
        self.assertEqual(code.count("\n"), text.count("\n"))
        self.assertIn("localparam A", code)
        self.assertNotIn("localparam B", code)
        self.assertNotIn("localparam C", code)
        self.assertIn("localparam D", code)
        # 当前 DSH 输入为干净基线：CSR_MIDELEGH 是有效代码，不应被空白化。
        rtl = io.open(os.path.join(ROOT, "rtl", "aia_csr_pkg.sv"),
                      encoding="utf-8").read()
        self.assertIn("CSR_MIDELEGH", loader._strip_comments(rtl))


def main():
    suite = unittest.TestSuite()
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
    collector = Collector()
    suite.run(collector)
    total = collector.testsRun
    failures = len(collector.failures) + len(collector.errors)
    report = {"tests": total, "failures": failures, "errors": len(collector.errors),
              "cases": collector.cases}
    out_dir = os.path.join(ROOT, "output")
    if not os.path.isdir(out_dir):
        os.makedirs(out_dir)
    _dump(os.path.join(out_dir, "test_results.json"), report)
    lines = ["# Agent 自检报告", "", "- 用例：%s；失败：%s" % (total, failures), ""]
    for c in collector.cases:
        lines.append("- %s：%s%s" % (c["test"], c["status"],
                                    (" — " + c["detail"][:200]) if c["detail"] else ""))
    with io.open(os.path.join(out_dir, "TEST_REPORT.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    print("Self-test: %s cases, %s failed; report -> %s" %
          (total, failures, os.path.join(out_dir, "TEST_REPORT.md")))
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
