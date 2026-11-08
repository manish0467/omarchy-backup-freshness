"""Systemd user/system service and timer adapter."""

from __future__ import annotations

import re
import subprocess
from datetime import datetime
from typing import Any, Dict

from .base import BaseAdapter, SourceStatus, parse_duration


class SystemdTimerAdapter(BaseAdapter):
    adapter_name = "systemd"

    def check(self, config: Dict[str, Any], global_defaults: Dict[str, Any]) -> SourceStatus:
        name = config.get("name", "systemd-backup")
        warning_after = parse_duration(
            config.get("warning_after", global_defaults.get("warning_after", "24h"))
        )
        stale_after = parse_duration(
            config.get("stale_after", global_defaults.get("stale_after", "48h"))
        )
        timeout = float(config.get("timeout", global_defaults.get("timeout", 10)))

        unit = config.get("unit", config.get("service", ""))
        scope = config.get("scope", "user")  # "user" or "system"
        backup_command = config.get("backup_command")
        if not backup_command and unit:
            user_flag = "--user" if scope == "user" else ""
            backup_command = f"systemctl {user_flag} start {unit}".strip()

        status = SourceStatus(
            name=name,
            adapter=self.adapter_name,
            warning_after=warning_after,
            stale_after=stale_after,
            backup_command=backup_command,
        )

        if not unit:
            status.error = "No systemd unit specified"
            status.evaluate_state()
            return status

        # If user passed timer name e.g. foo.timer, derive service name foo.service if needed
        service_unit = unit
        if unit.endswith(".timer"):
            service_unit = unit[:-6] + ".service"

        cmd = ["systemctl"]
        if scope == "user":
            cmd.append("--user")
        cmd.extend(
            [
                "show",
                service_unit,
                "--property=ActiveState,SubState,Result,ExecMainExitTimestamp,ExecMainStatus",
            ]
        )

        try:
            res = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout,
                stdin=subprocess.DEVNULL,
            )
            if res.returncode != 0:
                err = res.stderr.strip() or res.stdout.strip()
                status.error = f"systemctl show failed: {err[:80]}"
                status.evaluate_state()
                return status

            props = {}
            for line in res.stdout.splitlines():
                if "=" in line:
                    k, v = line.split("=", 1)
                    props[k.strip()] = v.strip()

            result = props.get("Result", "")
            exit_ts_str = props.get("ExecMainExitTimestamp", "")
            exit_status = props.get("ExecMainStatus", "0")

            if result and result != "success":
                status.error = f"Unit failed with Result={result} (code {exit_status})"

            if exit_ts_str and exit_ts_str not in ("0", "n/a"):
                # Format: "Sun 2026-11-08 14:30:00 IST" or similar
                # Regex match for YYYY-MM-DD HH:MM:SS
                m = re.search(r"\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}", exit_ts_str)
                if m:
                    try:
                        dt = datetime.fromisoformat(m.group(0).replace(" ", "T"))
                        status.last_success = dt.timestamp()
                    except Exception:
                        pass

            status.detail = f"unit: {service_unit} (exit: {exit_status})"
            status.evaluate_state()
            return status

        except subprocess.TimeoutExpired:
            status.error = f"systemctl timed out after {timeout}s"
            status.evaluate_state()
            return status
        except Exception as ex:
            status.error = f"systemctl error: {ex}"
            status.evaluate_state()
            return status
