# AI Lab Monitor

A small Python monitor for an Ubuntu WSL lab. It records WSL memory and load, free space on the Windows C drive, and Tailscale service and IPv4 status. It also checks for WSL thermal zones when available.

## Run once

Requires Python 3 and an Ubuntu WSL instance. The monitor expects Windows C to be mounted at `/mnt/c` and Tailscale to be installed in Ubuntu.

```bash
python3 monitor_lab.py
cat ~/lab/logs/monitoring/latest.json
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

## Verify

```bash
python3 -m unittest -v
```

The test uses a temporary home directory and does not change your real logs.
