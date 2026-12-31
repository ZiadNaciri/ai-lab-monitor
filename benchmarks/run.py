#!/usr/bin/env python3
"""Compare two local LM Studio models using fixed Python tasks."""

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
from http.client import HTTPConnection
import json
from pathlib import Path
from statistics import median
import subprocess
from threading import Event, Thread
from time import perf_counter

from evaluate import evaluate
from tasks import TASKS


MODELS = (("qwen2.5-coder-3b-instruct", "Qwen2.5-Coder 3B Instruct"),
          ("qwen2.5-coder-7b-instruct", "Qwen2.5-Coder 7B Instruct"))
SYSTEM = "Return only valid Python source for the requested function. No examples or prose."
POWERSHELL = "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe"
MEMORY_PROBE = r"""
Add-Type -AssemblyName Microsoft.VisualBasic
$machine = New-Object Microsoft.VisualBasic.Devices.ComputerInfo
$capacity = $machine.TotalPhysicalMemory
while ($true) {
    [Console]::WriteLine([long]($capacity - $machine.AvailablePhysicalMemory))
    Start-Sleep -Seconds 1
}
"""


@contextmanager
def memory_samples():
    process = subprocess.Popen([POWERSHELL, "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden",
                                "-Command", MEMORY_PROBE], stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, text=True)
    ready = Event()
    samples = []

    def collect():
        for line in process.stdout:
            if line.strip().isdigit():
                samples.append(int(line))
                ready.set()

    worker = Thread(target=collect, daemon=True)
    worker.start()
    try:
        if not ready.wait(8):
            raise RuntimeError("The Windows physical memory probe did not return samples.")
        yield samples
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        worker.join(timeout=2)


def generation(port, token, model, prompt, max_tokens=192):
    payload = json.dumps({"model": model, "messages": [{"role": "system", "content": SYSTEM},
                                                       {"role": "user", "content": prompt}],
                          "stream": True, "stream_options": {"include_usage": True},
                          "temperature": 0, "max_tokens": max_tokens})
    connection = HTTPConnection("127.0.0.1", port, timeout=120)
    start = perf_counter()
    first = tokens = None
    truncated = False
    answer = []
    try:
        connection.request("POST", "/v1/chat/completions", payload,
                           {"Content-Type": "application/json", "Authorization": "Bearer " + token})
        response = connection.getresponse()
        if response.status != 200:
            raise RuntimeError(f"LM Studio returned HTTP {response.status}.")
        for line in response:
            if not line.startswith(b"data: "):
                continue
            data = line[6:].strip()
            if data == b"[DONE]":
                break
            chunk = json.loads(data)
            if chunk.get("usage"):
                tokens = chunk["usage"].get("completion_tokens")
            for choice in chunk.get("choices", []):
                output = choice.get("delta", {}).get("content")
                if output:
                    if first is None:
                        first = perf_counter() - start
                    answer.append(output)
                if choice.get("finish_reason") == "length":
                    truncated = True
        elapsed = perf_counter() - start
    finally:
        connection.close()
    if first is None or not isinstance(tokens, int):
        raise RuntimeError("LM Studio did not return both streamed content and token usage.")
    return "".join(answer), {"tokens": tokens, "seconds": elapsed, "ttft_seconds": first, "truncated": truncated}


def run_lms(lms, *args):
    return subprocess.check_output([lms, *args], stderr=subprocess.DEVNULL, timeout=150, text=True)


def benchmark(args, token, key, name):
    identifier = "lab-benchmark-" + key.rsplit("-", 2)[1]
    cases = []
    with memory_samples() as samples:
        baseline = samples[-1]
        try:
            run_lms(args.lms, "load", key, "--gpu", "off", "--context-length", "4096", "--parallel", "1",
                    "--identifier", identifier, "--yes")
            generation(args.port, token, identifier, "Write a function def identity(x) that returns x.", max_tokens=40)
            for task in TASKS:
                prompt = task["prompt"].partition(" Cases:")[0]
                answer, performance = generation(args.port, token, identifier, prompt)
                result = evaluate(task, answer)
                cases.append({"task": task["id"], **result, **performance})
                print(f"{name} / {task['id']}: {result.get('status', result.get('passed'))}, "
                      f"{performance['seconds']:.1f} s", flush=True)
        finally:
            try:
                run_lms(args.lms, "unload", identifier)
            except subprocess.SubprocessError:
                print(f"Could not confirm unload of {identifier}.", flush=True)
    return {"name": name, "tokens": sum(case["tokens"] for case in cases),
            "seconds": round(sum(case["seconds"] for case in cases), 2),
            "passed": sum(case["status"] == "passed" for case in cases), "total": len(cases),
            "cases_passed": sum(case["passed"] for case in cases), "cases_total": sum(case["total"] for case in cases),
            "ttft_seconds": round(median(case["ttft_seconds"] for case in cases), 2),
            "median_response_seconds": round(median(case["seconds"] for case in cases), 2),
            "peak_ram_gib": round(max(samples) / 2**30, 2), "baseline_ram_gib": round(baseline / 2**30, 2),
            "tasks": cases}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lms", required=True, help="WSL path to the Windows LM Studio CLI")
    parser.add_argument("--token-file", type=Path, required=True, help="Private .env file for the localhost API")
    parser.add_argument("--port", type=int, default=1235, help="Port of the localhost WSL bridge")
    parser.add_argument("--output", type=Path, required=True, help="Path for the measured results JSON")
    args = parser.parse_args()
    prefix = "AI_LAB_LM_STUDIO_TOKEN="
    token = next((line[len(prefix):].strip() for line in args.token_file.read_text().splitlines() if line.startswith(prefix)), "")
    if not token:
        raise SystemExit("The private token file has no LM Studio token entry.")
    if json.loads(run_lms(args.lms, "ps", "--json")):
        raise SystemExit("A model is already loaded. Wait until LM Studio is idle before benchmarking.")
    results = {"measured_at": datetime.now(timezone.utc).date().isoformat(),
               "setup": "Intel Core i7-8665U · LM Studio on Windows · CPU only · Q4_K_M · 4,096-token context",
               "note": "Five fixed Python tasks, one attempt each at temperature 0 after a warm-up. "
                       "Tokens/sec includes request overhead. First-token latency is the median. "
                       "Peak RAM is whole Windows host physical memory in use, sampled once per second.",
               "models": []}
    for key, name in MODELS:
        results["models"].append(benchmark(args, token, key, name))
        args.output.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
