#!/usr/bin/env python3
"""Send private Telegram notifications about lab service transitions."""

import argparse
from datetime import datetime
import fcntl
from getpass import getpass
from http.client import HTTPSConnection, HTTPException
import json
import os
from pathlib import Path
import re
import secrets
import sys
from tempfile import NamedTemporaryFile
import time


PRIVATE = Path.home() / ".config/ai-lab-alerts"
CONFIG = PRIVATE / "telegram.json"
STATE = PRIVATE / "states.json"
STARTUP_GRACE_SECONDS = 5 * 60
MAX_CHECK_GAP_SECONDS = 15 * 60


def store(path, data):
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=PRIVATE, delete=False) as staged:
        temporary = Path(staged.name)
        json.dump(data, staged)
    temporary.replace(path)


def api(token, method, data=None, timeout=9):
    client = HTTPSConnection("api.telegram.org", timeout=timeout)
    try:
        client.request("POST", f"/bot{token}/{method}", json.dumps(data or {}),
                       {"Content-Type": "application/json"})
        response = client.getresponse()
        if response.status != 200:
            raise RuntimeError(f"Telegram {method} returned HTTP {response.status}.")
        result = json.load(response)
        if not result.get("ok"):
            raise RuntimeError(f"Telegram did not accept {method}.")
        return result["result"]
    except (OSError, HTTPException, ValueError, KeyError):
        raise RuntimeError(f"Telegram {method} did not complete.") from None
    finally:
        client.close()


def pair(bot_name):
    if CONFIG.exists():
        raise RuntimeError("The bot is already paired. Existing settings were kept.")
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise RuntimeError("Run pairing from an interactive Ubuntu SSH session or terminal.")
    token = getpass("Paste the BotFather token (input hidden): ").strip()
    if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]{20,}", token):
        raise RuntimeError("The value does not look like a BotFather token.")
    if api(token, "getMe").get("username", "").casefold() != bot_name.casefold():
        raise RuntimeError(f"This token does not belong to @{bot_name}.")
    if api(token, "getWebhookInfo").get("url"):
        raise RuntimeError("The bot already has a webhook configured. Its settings were kept.")

    nonce = "pair-" + secrets.token_urlsafe(8)
    print(f"Send this one-time code to @{bot_name} in its private chat: {nonce}", flush=True)
    deadline = time.monotonic() + 180
    offset = 0
    while time.monotonic() < deadline:
        updates = api(token, "getUpdates", {"timeout": 8, "offset": offset}, timeout=15)
        for update in updates:
            offset = max(offset, update["update_id"] + 1)
            message = update.get("message", {})
            chat = message.get("chat", {})
            if chat.get("type") == "private" and message.get("text") == nonce:
                api(token, "getUpdates", {"timeout": 0, "offset": offset})
                store(CONFIG, {"token": token, "chat_id": chat["id"]})
                print("Paired. The token is stored locally with owner-only permissions.")
                return
    raise RuntimeError("Pairing timed out. Run the command again for a new code.")


def transition(previous, status, now):
    pending = int(previous.get("failures", 0))
    notified = bool(previous.get("notified", False))
    since = previous.get("since")
    if status == "unknown":
        return previous if notified else {}, None
    if status == "up":
        return {}, "recovery" if notified else None
    current = {"failures": min(pending + 1, 2), "notified": notified, "since": since or now}
    return current, "outage" if current["failures"] == 2 and not notified else None


def prepare_states(states, boot_id, checked_at):
    last_check = states.get("last_check")
    same_run = (states.get("boot_id") == boot_id
                and type(last_check) in (int, float)
                and 0 <= checked_at - last_check <= MAX_CHECK_GAP_SECONDS)
    if not same_run:
        for key in ("workbench", "model"):
            if not states.get(key, {}).get("notified"):
                states.pop(key, None)
    states.update(boot_id=boot_id, last_check=checked_at)


def text_for(service, event, now, since):
    time_format = "%Y-%m-%d %H:%M %Z"
    first_failed = datetime.fromisoformat(since).astimezone(now.tzinfo) if since else now
    result = service["detail"]
    if service.get("id") == "model" and event == "recovery":
        result += " (HTTP 401 as expected)"
    details = (
        f"Service: {service['name']}\n"
        f"Check result: {result}\n"
        f"First failed check: {first_failed.strftime(time_format)}\n"
    )
    if event == "outage":
        return (f"🔴 LAB SENTRY • OUTAGE\n\n{details}"
                f"Alert triggered: {now.strftime(time_format)}\n"
                "Trigger: 2 consecutive failed checks · 10-minute schedule")
    minutes = max(0, int((now.timestamp() - first_failed.timestamp()) // 60))
    return (f"🟢 LAB SENTRY • RECOVERED\n\n{details}"
            f"First passing check: {now.strftime(time_format)}\n"
            f"Observed incident window: {minutes} min")


def check(config):
    uptime = float(Path("/proc/uptime").read_text().split()[0])
    if uptime < STARTUP_GRACE_SECONDS:
        print("Waiting for the five-minute startup grace period.")
        return
    boot_id = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    sys.path.insert(0, str(Path.home() / "lab/projects/ai-lab-monitor"))
    from dashboard import WINDOWS_POWERSHELL, WINDOWS_STATUS, command, json_object, service_statuses

    states = json.loads(STATE.read_text()) if STATE.exists() else {}
    windows = json_object(command(WINDOWS_POWERSHELL, "-NoProfile", "-NonInteractive",
                                  "-WindowStyle", "Hidden", "-Command", WINDOWS_STATUS))
    now = datetime.now().astimezone()
    prepare_states(states, boot_id, now.timestamp())
    failed = False
    for service in service_statuses(windows):
        key = service["id"]
        if key not in ("workbench", "model"):
            continue
        previous = states.get(key, {})
        current, event = transition(previous, service["state"], now.isoformat())
        if event:
            message = text_for(service, event, now, current.get("since") or previous.get("since"))
            try:
                api(config["token"], "sendMessage", {"chat_id": config["chat_id"], "text": message})
            except RuntimeError as error:
                print(f"{service['name']}: {error}", file=sys.stderr)
                failed = True
                if event == "recovery":
                    current = previous
            else:
                if event == "outage":
                    current["notified"] = True
        states[key] = current
        store(STATE, states)
    if failed:
        raise RuntimeError("A notification could not be confirmed and will be checked again next run.")


def main(mode, bot_name=None):
    os.umask(0o077)
    PRIVATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (PRIVATE / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if mode == "pair":
            pair(bot_name)
            return
        if not CONFIG.exists():
            raise RuntimeError("Pair the Telegram bot first.")
        config = json.loads(CONFIG.read_text())
        if mode == "check":
            check(config)
        else:
            api(config["token"], "sendMessage", {"chat_id": config["chat_id"],
                "text": "Lab Sentry: test notification from your AI lab. No services were stopped."})
            print("Telegram accepted the test message.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    pairing = commands.add_parser("pair", help="Pair with your private bot chat")
    pairing.add_argument("--bot", required=True, help="Public Telegram bot username")
    commands.add_parser("check", help="Check the services and send any transitions")
    commands.add_parser("test", help="Send one test notification to the paired chat")
    args = parser.parse_args()
    bot_name = args.bot.removeprefix("@") if args.mode == "pair" else None
    if bot_name is not None and not re.fullmatch(r"[A-Za-z0-9_]{5,32}", bot_name):
        parser.error("Enter a Telegram bot username with letters, digits or underscores.")
    try:
        main(args.mode, bot_name)
    except RuntimeError as error:
        raise SystemExit(str(error)) from None
    except (OSError, ValueError, KeyError, TypeError):
        raise SystemExit("Lab Sentry could not read or write its private state. No credential was printed.") from None
