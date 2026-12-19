"""Generate the official output/ with a deterministic mock LLM (no API-KEY needed).

Uses this project's real spec PDF + RTL + companion docs as input so the
delivered artifacts reflect real data. Run: python3 tests/make_official.py
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import mock_llm  # noqa: E402

# Canonical inputs live in this project's spec/ tree (paths are relative to the
# project directory, so this works wherever the project is copied).
SPEC = os.path.join(ROOT, "spec", "riscv-interrupts.pdf")
RTL = os.path.join(ROOT, "rtl")
COMPANION = os.path.join(ROOT, "rtl")
OUT = os.path.join(ROOT, "output")


def main():
    mock_llm.reset()
    server, thread, port = mock_llm.start("normal")
    env = os.environ.copy()
    env["DASHSCOPE_API_KEY"] = "sk-mock-official"
    env["LLM_BASE_URL"] = "http://127.0.0.1:%s" % port
    env["NO_PROXY"] = "127.0.0.1,localhost"
    env["no_proxy"] = "127.0.0.1,localhost"
    cmd = [sys.executable, os.path.join(ROOT, "agent", "main.py"),
           "--spec", SPEC, "--rtl", RTL, "--companion-dir", COMPANION,
           "--out", OUT, "--verbose"]
    try:
        proc = subprocess.run(cmd, env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, universal_newlines=True)
    finally:
        mock_llm.stop(server, thread)
    print(proc.stdout or "")
    print("make_official exit: %s" % proc.returncode)
    return proc.returncode


if __name__ == "__main__":
    sys.exit(main())
