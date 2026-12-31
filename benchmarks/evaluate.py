"""Run untrusted Python function answers inside a Bubblewrap sandbox.

The candidate must define the requested function. It is not executed on the host.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path


# Arguments are supplied as a JSON document in a separate read-only file.
_RUNNER = r'''import json, sys
name = sys.argv[1]
src = sys.stdin.read()
ns = {"__builtins__": __builtins__}
exec(compile(src, "<candidate>", "exec"), ns, ns)
fn = ns.get(name)
if not callable(fn): raise ValueError("required function missing")
with open("/input.json", encoding="utf-8") as f: cases = json.load(f)
out = []
for args in cases:
    out.append(fn(*args))
print(json.dumps(out, ensure_ascii=True, separators=(",", ":")))
'''


def matches(actual, expected):
    if isinstance(expected, bool):
        return type(actual) is bool and actual == expected
    if isinstance(expected, list):
        return isinstance(actual, list) and len(actual) == len(expected) and all(
            matches(value, reference) for value, reference in zip(actual, expected))
    if isinstance(expected, dict):
        return isinstance(actual, dict) and actual.keys() == expected.keys() and all(
            matches(actual[key], value) for key, value in expected.items())
    return type(actual) is not bool and actual == expected


def evaluate(task: dict, answer: str, *, timeout: float = 2.0) -> dict:
    """Return bounded pass/fail counts; never run code without bwrap available."""
    if not isinstance(answer, str) or len(answer) > 40_000:
        return {"status": "rejected", "passed": 0, "total": len(task.get("cases", [])), "reason": "answer size/type limit"}
    # Accept a plain implementation, or one Markdown Python fence.
    match = re.fullmatch(r"\s*```(?:python|py)?\s*\n(.*?)\n```\s*", answer, re.S | re.I)
    source = match.group(1) if match else answer
    cases = task.get("cases", [])
    if not isinstance(cases, list) or len(cases) > 12:
        return {"status": "rejected", "passed": 0, "total": 0, "reason": "invalid task cases"}
    try:
        bwrap = shutil.which("bwrap")
        if not bwrap:
            return {"status": "unavailable", "passed": 0, "total": len(cases), "reason": "bubblewrap unavailable; candidate was not run"}
        with tempfile.TemporaryDirectory(prefix="ai-lab-bench-") as temp:
            root = Path(temp)
            payload = root / "input.json"
            payload.write_text(json.dumps([args for args, _ in cases]), encoding="utf-8")
            cmd = [bwrap, "--unshare-all", "--die-with-parent", "--new-session",
                   "--ro-bind", "/usr", "/usr", "--ro-bind-try", "/lib", "/lib",
                   "--ro-bind-try", "/lib64", "/lib64", "--ro-bind", str(payload), "/input.json",
                   "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp", "--chdir", "/tmp",
                   "--", "/usr/bin/prlimit", "--as=134217728", "--cpu=2", "--fsize=32768", "--nproc=32",
                   "--", "/usr/bin/python3", "-I", "-S", "-c", _RUNNER, task["function"]]
            with tempfile.TemporaryFile() as output:
                proc = subprocess.run(cmd, input=source, text=True, stdout=output, stderr=subprocess.DEVNULL,
                                      timeout=timeout, check=False, env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"})
                output.seek(0)
                response = output.read(32768)
        if proc.returncode != 0:
            return {"status": "error", "passed": 0, "total": len(cases), "reason": "candidate failed or sandbox denied access"}
        actual = json.loads(response)
        if not isinstance(actual, list) or len(actual) != len(cases):
            raise ValueError("invalid candidate result")
        passed = sum(matches(got, expected) for got, (_, expected) in zip(actual, cases))
        return {"status": "passed" if passed == len(cases) else "failed", "passed": passed, "total": len(cases)}
    except subprocess.TimeoutExpired:
        return {"status": "timeout", "passed": 0, "total": len(cases), "reason": "time limit exceeded"}
    except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError):
        return {"status": "error", "passed": 0, "total": len(cases), "reason": "sandbox or output error"}
