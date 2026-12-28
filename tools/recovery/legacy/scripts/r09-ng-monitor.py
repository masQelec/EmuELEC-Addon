#!/usr/bin/env python3
"""Read-only external NG monitor. Return 2 on changed boot, 3 on missing samples."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import subprocess
import time

REMOTE = r"""
printf 'BOOT_ID='; cat /proc/sys/kernel/random/boot_id
printf 'UPTIME='; cat /proc/uptime
for service in kodi.service service.tvheadend43.service; do
    printf 'UNIT=%s\n' "$service"
    systemctl show -p ActiveState -p MainPID "$service"
done
for path in /sys/class/thermal/thermal_zone*/temp; do
    [ ! -r "$path" ] || { printf '%s=' "$path"; cat "$path"; }
done
awk '$2 ~ /^\/storage\/\.mnt\/cloud\// {print $2,$3}' /proc/mounts
journalctl -k -b --no-pager -n 150 |
    grep -Ei 'watchdog|ramoops|pstore|reboot|overheat|thermal|oom|panic|hung task' |
    tail -n 12
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log", type=Path, required=True)
    parser.add_argument("--expected-boot")
    parser.add_argument("--host", default="192.168.1.102")
    parser.add_argument("--host-key-alias")
    parser.add_argument("--interval", type=float, default=3)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    command = ["ssh", "-i", "/home/ubuntu/.ssh/id_rsa", "-o", "BatchMode=yes",
               "-o", "IdentitiesOnly=yes", "-o", "StrictHostKeyChecking=yes", "-o",
               "ConnectTimeout=5"]
    if args.host_key_alias:
        command.extend(["-o", "HostKeyAlias=" + args.host_key_alias, "-o", "UpdateHostKeys=no"])
    command.extend(["-T", "root@" + args.host, "sh -s"])
    baseline = args.expected_boot
    with args.log.open("x", encoding="utf-8") as log:
        while True:
            sample = {"utc": datetime.now(timezone.utc).isoformat()}
            try:
                reply = subprocess.run(command, input=REMOTE, capture_output=True, text=True, timeout=9)
                sample.update(exit=reply.returncode, ssh=reply.returncode == 0,
                              output=reply.stdout, stderr=reply.stderr)
            except subprocess.TimeoutExpired:
                sample.update(ssh=False, error="timeout")
            match = re.search(r"^BOOT_ID=([0-9a-f-]{36})$", sample.get("output", ""), re.M)
            observed = match[1] if match else None
            if not sample["ssh"] or not observed:
                code = 3
            elif baseline and baseline != observed:
                code = 2
            else:
                code = 0
            baseline = baseline or observed
            sample.update(boot=observed, expected_boot=baseline, gate_exit=code)
            print(json.dumps(sample, ensure_ascii=False), file=log, flush=True)
            print(sample["utc"], observed, f"gate_exit={code}", flush=True)
            if code or args.once:
                return code
            time.sleep(args.interval)


if __name__ == "__main__":
    raise SystemExit(main())
