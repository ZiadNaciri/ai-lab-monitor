#!/usr/bin/env python3
"""Record lightweight local lab health checks."""
import datetime
import json
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path.home() / "lab"
LOG_DIR = ROOT / "logs" / "monitoring"


def command(*args):
    try:
        result = subprocess.run(args, text=True, capture_output=True, timeout=8, check=False)
        return result.stdout.strip() if result.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def main():
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    record = {"time": datetime.datetime.now().astimezone().isoformat(), "warnings": [], "errors": []}
    try:
        memory = {}
        for line in Path('/proc/meminfo').read_text().splitlines():
            name, value = line.split(':', 1)
            if name in ('MemTotal', 'MemAvailable'):
                memory[name] = int(value.split()[0])
        record['wsl_memory_total_gib'] = round(memory['MemTotal'] / 1048576, 2)
        record['wsl_memory_available_gib'] = round(memory['MemAvailable'] / 1048576, 2)
        if memory['MemAvailable'] < 2 * 1048576:
            record['warnings'].append('WSL available memory is below 2 GiB')
    except (OSError, KeyError, ValueError):
        record['errors'].append('WSL memory information unavailable')
    try:
        total, used, free = shutil.disk_usage('/mnt/c')
        record['windows_c_free_gib'] = round(free / 2**30, 2)
        record['windows_c_free_percent'] = round(free / total * 100, 1)
        if free < 20 * 2**30 or free / total < 0.1:
            record['warnings'].append('Windows C drive free space is low')
    except OSError:
        record['errors'].append('Windows C drive information unavailable')
    try:
        record['wsl_load_average_1m'] = os.getloadavg()[0]
    except OSError:
        record['errors'].append('WSL load average unavailable')
    state = command('systemctl', 'is-active', 'tailscaled')
    record['tailscale_service'] = state or 'unavailable or inactive'
    if state != 'active':
        record['warnings'].append('Tailscale service is not active')
    record['tailscale_ip'] = command('tailscale', 'ip', '-4')
    if state == 'active' and not record['tailscale_ip']:
        record['warnings'].append('Tailscale has no IPv4 address')
    temperatures = []
    for sensor in Path('/sys/class/thermal').glob('thermal_zone*/temp'):
        try:
            value = int(sensor.read_text().strip()) / 1000
            if -20 <= value <= 150:
                temperatures.append(round(value, 1))
        except (OSError, ValueError):
            pass
    record['wsl_thermal_zone_c'] = temperatures or None
    record['note'] = 'Memory and load are WSL values. Temperature is a generic ACPI zone if present, not necessarily CPU temperature. Battery and AC status are not available in this monitor.'
    line = json.dumps(record, ensure_ascii=False)
    log = LOG_DIR / 'status.jsonl'
    with log.open('a', encoding='utf-8') as output:
        output.write(line + '\n')
    if log.stat().st_size > 1024 * 1024:
        lines = log.read_text(encoding='utf-8').splitlines()[-500:]
        log.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    (LOG_DIR / 'latest.json').write_text(json.dumps(record, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    print(json.dumps(record, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
