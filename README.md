# AI Lab Monitor

A lightweight health dashboard for an Ubuntu WSL lab on Windows. See available memory and disk space, check the services you use remotely, and see when the lab recovered after a reboot.

[Open the interactive demo](https://ziadnaciri.github.io/ai-lab-monitor/). Select **Simulate a service failure** to see how the dashboard shows a local model API outage. The demo uses sample health and backup status alongside the lab’s recorded CPU benchmarks.

## Run the live dashboard

The live dashboard requires Python 3.11 or newer. Start the monitor first to write the initial snapshot, then start the dashboard from the checkout.

```bash
python3 monitor_lab.py
python3 dashboard.py
```

Open `http://127.0.0.1:8081/`. The private view reads the existing monitor logs, checks Tailscale and the two local services, and reads Windows boot time and the recovery task’s latest result. Opportunity Hunter is checked on WSL port `8080`, and LM Studio is checked on Windows port `1234`. HTTP 401 from LM Studio is healthy because the probe sends no token. The live view marks a monitor snapshot stale after 25 minutes.

To open the dashboard from another device, use your existing authorized SSH access. Replace `user@lab-host` with your own Tailscale SSH destination and open the same URL on that device.

```bash
ssh -N -L 127.0.0.1:8081:127.0.0.1:8081 user@lab-host
```

For startup under WSL systemd, install the included user unit. Its working directory assumes the checkout is at `~/lab/projects/ai-lab-monitor`.

```bash
install -D -m 644 ai-lab-monitor-dashboard.service ~/.config/systemd/user/ai-lab-monitor-dashboard.service
systemctl --user daemon-reload
systemctl --user enable --now ai-lab-monitor-dashboard.service
```

The public site serves only `docs/`, including the fictional snapshot in `demo.json`. The live endpoint reads the host’s files at request time and keeps addresses and raw logs out of its response.

The live view also shows the last verified local backup if a restore-check job writes `verified_at` and `scope` set to `local` to `~/lab/backups/verified/status.json`. The status file and backup archives stay outside the repository.

## Same-session Qwen2.5-Coder 7B repeat

On 2027-01-01, we ran [stock Qwen2.5-Coder 7B Instruct](https://huggingface.co/lmstudio-community/Qwen2.5-Coder-7B-Instruct-GGUF) followed by its [abliterated variant](https://huggingface.co/bartowski/Qwen2.5-Coder-7B-Instruct-abliterated-GGUF) on the same Intel Core i7-8665U laptop. Both used LM Studio CPU inference, Q4_K_M weights, a 4,096-token context, temperature 0, and a 192-token output cap. Each model ran one warm-up and one attempt per task over the streamed chat API.

| Model | Initial tasks | Initial checks | Initial time | Repeat tasks | Repeat checks | Repeat time | Repeat tokens/s | Repeat median first token | Repeat peak host RAM |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Stock 7B | 3/5 | 23/30 | 125.41 s | 3/5 | 23/30 | 98.87 s | 3.23 | 3.20 s | 17.69 GiB |
| Abliterated 7B | 4/5 | 24/30 | 104.89 s | 4/5 | 24/30 | 100.98 s | 3.27 | 3.21 s | 17.70 GiB |

In the initial runs, the abliterated model was 20.52 seconds faster over the five tasks. In the repeat, the abliterated model was 2.11 seconds slower over the five tasks. The repeat generated 319 output tokens for stock and 330 for the abliterated model. Total response time includes the time to generate different-length answers.

These timings describe one same-session repeat with a fixed run order. Host load, output length, and run order can affect the measurements. Peak RAM includes other Windows processes.

## Reproduce the local coding benchmark

The dashboard includes two Apache-2.0 community variants, tested with the same five Python tasks as their stock counterparts.

- [Huihui Qwen3.5 4B Abliterated Q4_K_M](https://huggingface.co/mradermacher/Huihui-Qwen3.5-4B-abliterated-GGUF) uses Qwen's base release with Huihui's fine-tune and mradermacher's GGUF quantization.
- [Qwen2.5-Coder 7B Instruct Abliterated Q4_K_M](https://huggingface.co/bartowski/Qwen2.5-Coder-7B-Instruct-abliterated-GGUF) uses Qwen's Coder release with Huihui's variant and bartowski's GGUF quantization.

The suite uses five original Python function tasks and 30 checks. Models receive the function specification and the evaluator holds the test cases separately. A task passes only when every case passes. The method draws on [HumanEval](https://arxiv.org/abs/2107.03374) for functional correctness and [EvalPlus](https://arxiv.org/abs/2305.01210) for broader edge-case coverage. [SWE-bench](https://arxiv.org/abs/2310.06770) evaluates repository-level fixes.

Both models run one prediction at a time with the same CPU-only settings, a 4,096-token context and temperature zero. The first call is a warm-up. The dashboard shows tasks passed, total output tokens divided by total request time, median first-token and full-response latencies, and sampled peak Windows physical memory in use. The memory reading includes background processes, and the latency includes loopback proxy overhead. These are one-run results for this hardware and task set.

Run the reference checks on Ubuntu WSL with Bubblewrap available. Candidate code executes in an isolated Linux process with resource limits and a read-only test input.

```bash
python3 -m unittest -v test_benchmarks
```

For generation, start Windows LM Studio with its localhost API and authentication enabled. Start a [WSL loopback bridge](https://github.com/ZiadNaciri/ai-lab-task-tracker/blob/main/scripts/lm-studio-wsl-bridge.py) and leave LM Studio idle. Pass the WSL path to `lms.exe` and to a private file containing an `AI_LAB_LM_STUDIO_TOKEN` entry. Choose an output path outside the repository for the per-task results. The runner unloads the benchmark model instances when finished.

```bash
python3 benchmarks/run.py --lms "$LMS_WINDOWS_PATH" \
  --token-file "$LAB_TOKEN_FILE" --output "$HOME/lab/experiments/local-model-comparison.json"
```

## Optional Telegram alerts

The alert job checks Opportunity Hunter and LM Studio every ten minutes. It sends an outage alert after two consecutive failed checks and a recovery alert when the service responds again. The messages include the check result, detection time, and the estimated incident window. The job reports status and leaves service recovery to the lab’s startup tasks.

Checks wait until WSL has been running for five minutes. A WSL reboot or a gap longer than 15 minutes clears unconfirmed failures. Outages that already triggered an alert still get a recovery message when the service responds again.

The setup uses the same Ubuntu WSL and Python 3.11+ environment as the live dashboard. Keep the checkout at `~/lab/projects/ai-lab-monitor` so the checker can reuse the existing probes, including Windows PowerShell interop for LM Studio.

From the repository root, install the job and create your own bot with [BotFather](https://core.telegram.org/bots/tutorial#obtain-your-bot-token). Replace `ExampleLabBot` below with its username.

```bash
install -D -m 700 alerts/lab-alerts.py ~/lab/scripts/lab-alerts.py
install -D -m 644 alerts/ai-lab-alerts.service ~/.config/systemd/user/ai-lab-alerts.service
install -D -m 644 alerts/ai-lab-alerts.timer ~/.config/systemd/user/ai-lab-alerts.timer
systemctl --user daemon-reload
python3 ~/lab/scripts/lab-alerts.py pair --bot ExampleLabBot
```

Paste the token at the hidden prompt. Send the one-time pairing code to your bot in a private Telegram chat. The token, chat ID, and notification state are stored in owner-only files in `~/.config/ai-lab-alerts/`. Keep that directory out of version control.

Send a test notification before enabling the timer.

```bash
python3 ~/lab/scripts/lab-alerts.py test
systemctl --user enable --now ai-lab-alerts.timer
systemctl --user list-timers ai-lab-alerts.timer
```

To inspect runs, use `journalctl --user -u ai-lab-alerts.service`. To pause automatic delivery, run `systemctl --user disable --now ai-lab-alerts.timer`. The laptop must be running to send alerts. A retry can repeat a message if Telegram accepted the first send and the connection dropped before it returned confirmation.

## Run once

Requires Python 3 and an Ubuntu WSL instance. The monitor expects Windows C to be mounted at `/mnt/c` and Tailscale to be installed in Ubuntu.

```bash
python3 monitor_lab.py
cat ~/lab/logs/monitoring/latest.json
```

### Example snapshot

This example uses fictional measurements and masks the Tailscale address. Run the command above to see a snapshot from your own machine.

```json
{
  "time": "2026-01-15T10:00:00+00:00",
  "warnings": [],
  "errors": [],
  "wsl_memory_total_gib": 16.0,
  "wsl_memory_available_gib": 12.5,
  "windows_c_free_gib": 240.0,
  "windows_c_free_percent": 48.0,
  "wsl_load_average_1m": 0.25,
  "tailscale_service": "active",
  "tailscale_ip": "<redacted>",
  "wsl_thermal_zone_c": null,
  "note": "Memory and load are WSL values. Temperature is a generic ACPI zone if present, not necessarily CPU temperature. Battery and AC status are not available in this monitor."
}
```

Run the test from the repository root. It uses a temporary home directory and leaves your real logs untouched.

```bash
python3 -m unittest -v
```

Logs stay under `~/lab/logs/monitoring`, outside this repository. `status.jsonl` is trimmed to the most recent 500 records when it exceeds 1 MiB. The `latest.json` file holds the latest snapshot. Warnings are written to the files. There are no notifications.

The memory and load values refer to WSL, not the entire Windows host. Thermal zones may be unavailable and do not necessarily represent CPU temperature. Battery and AC status are not monitored. The monitor checks whether Tailscale is active and has an IPv4 address, but does not test remote SSH connectivity.

Warnings are recorded when available WSL memory falls below 2 GiB, C drive free space falls below 20 GiB or 10 percent, or Tailscale is inactive or lacks an IPv4 address. These are starting thresholds and can be changed in the script.

## Periodic checks on Windows

For this laptop, Windows Task Scheduler launches a hidden WSL command every 10 minutes while the Windows user is signed in. It calls `python3 ~/lab/scripts/monitor_lab.py` inside Ubuntu. The scheduler launcher is stored on the Windows filesystem, so it remains accessible before WSL starts. The task is named `AI Lab Monitoring`.

To update the installed copy from this repository, run:

```bash
mkdir -p ~/lab/scripts
cp monitor_lab.py ~/lab/scripts/monitor_lab.py
python3 ~/lab/scripts/monitor_lab.py
```

On another computer, create a scheduled task for its Windows user that runs a hidden launcher on that computer every 10 minutes. Have the launcher call its WSL distribution and installed script. Windows paths, the distribution name, and scheduling details depend on that machine. Do not copy private logs or local addresses into the repository.

The monitor starts only while the scheduled Windows user is signed in. Windows sleep, shutdown, sign-out, or a failed task can interrupt monitoring. It does not configure wake-up, send alerts, or guarantee 24/7 availability. Protect `~/lab/logs/monitoring` because records can include the device's private Tailscale address.
