"""Btrfs snapshots adapter (Snapper, Btrbk, and subvolume discovery)."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any, Dict

from .base import BaseAdapter, SourceStatus, parse_duration


class BtrfsSnapshotAdapter(BaseAdapter):
    adapter_name = "btrfs"

    def check(self, config: Dict[str, Any], global_defaults: Dict[str, Any]) -> SourceStatus:
        name = config.get("name", "btrfs-snapshots")
        warning_after = parse_duration(
            config.get("warning_after", global_defaults.get("warning_after", "12h"))
        )
        stale_after = parse_duration(
            config.get("stale_after", global_defaults.get("stale_after", "24h"))
        )
        timeout = float(config.get("timeout", global_defaults.get("timeout", 10)))
        backup_command = config.get("backup_command")

        status = SourceStatus(
            name=name,
            adapter=self.adapter_name,
            warning_after=warning_after,
            stale_after=stale_after,
            backup_command=backup_command,
        )

        method = config.get("method", "snapper").lower()

        # ---------------- Method 1: Snapper ----------------
        if method == "snapper":
            snapper_bin = shutil.which("snapper")
            if not snapper_bin:
                status.error = "snapper binary not found in PATH"
                status.evaluate_state()
                return status

            snapper_config = config.get("snapper_config", config.get("config", "root"))
            cmd = [snapper_bin, "-c", snapper_config, "list"]
            # Check if snapper supports json
            try:
                res = subprocess.run(
                    cmd + ["--json"],
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                    stdin=subprocess.DEVNULL,
                )
                if res.returncode == 0:
                    data = json.loads(res.stdout)
                    # Structure: {"snapper": {"configs": {"root": {"snapshots": [...]}}}}
                    snapshots = []
                    configs = data.get("snapper", {}).get("configs", {})
                    if snapper_config in configs:
                        snapshots = configs[snapper_config].get("snapshots", [])
                    elif "root" in configs:
                        snapshots = configs["root"].get("snapshots", [])

                    # Exclude snapshot 0 (current)
                    valid_snaps = [s for s in snapshots if str(s.get("number", "0")) != "0"]
                    if not valid_snaps:
                        status.last_success = None
                        status.detail = "No snapshots found"
                        status.evaluate_state()
                        return status

                    latest = valid_snaps[-1]
                    # date format in snapper JSON: "2026-11-07 18:00:01"
                    date_str = latest.get("date", "")
                    try:
                        dt = datetime.fromisoformat(date_str.replace(" ", "T"))
                        status.last_success = dt.timestamp()
                    except Exception:
                        pass

                    snap_num = latest.get("number", "?")
                    desc = latest.get("description", "") or latest.get("type", "")
                    status.detail = f"snap #{snap_num} ({desc})"
                    status.evaluate_state()
                    return status

                # Fallback to text parsing if --json failed
                res = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                    stdin=subprocess.DEVNULL,
                )
                if res.returncode != 0:
                    err = res.stderr.strip() or res.stdout.strip()
                    status.error = f"snapper failed: {err[:100]}"
                    status.evaluate_state()
                    return status

                # Parse tabular output: columns typically # | Type | Pre # | Date | User | Cleanup | Description
                lines = res.stdout.splitlines()
                latest_ts = None
                latest_info = ""
                for line in lines:
                    parts = [p.strip() for p in line.split("|")]
                    if len(parts) >= 4 and parts[0].isdigit() and parts[0] != "0":
                        date_cand = parts[3]
                        # Match YYYY-MM-DD HH:MM:SS or similar
                        m = re.search(r"\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}", date_cand)
                        if m:
                            try:
                                dt = datetime.fromisoformat(m.group(0).replace(" ", "T"))
                                latest_ts = dt.timestamp()
                                latest_info = f"snap #{parts[0]}"
                            except Exception:
                                pass

                status.last_success = latest_ts
                status.detail = latest_info or "Snapper snapshots found"
                status.evaluate_state()
                return status

            except subprocess.TimeoutExpired:
                status.error = f"snapper timed out after {timeout}s"
                status.evaluate_state()
                return status
            except Exception as ex:
                status.error = f"snapper check error: {ex}"
                status.evaluate_state()
                return status

        # ---------------- Method 2: Directory / btrbk ----------------
        snapshot_dir = config.get("snapshot_dir", config.get("path"))
        if not snapshot_dir:
            # Common defaults
            candidates = ["/.snapshots", "/home/.snapshots", os.path.expanduser("~/.snapshots")]
            for c in candidates:
                if os.path.isdir(c):
                    snapshot_dir = c
                    break

        if snapshot_dir:
            sd = Path(os.path.expanduser(snapshot_dir))
            if sd.is_dir():
                try:
                    entries = list(sd.iterdir())
                    if not entries:
                        status.last_success = None
                        status.detail = f"Empty snapshot dir: {sd}"
                        status.evaluate_state()
                        return status

                    # Find newest directory entry by mtime
                    newest = max(entries, key=lambda p: p.stat().st_mtime)
                    status.last_success = newest.stat().st_mtime
                    status.detail = f"newest: {newest.name}"
                    status.evaluate_state()
                    return status
                except PermissionError:
                    status.error = f"Permission denied reading snapshot dir: {sd}"
                    status.evaluate_state()
                    return status
                except Exception as ex:
                    status.error = f"Error scanning snapshot dir: {ex}"
                    status.evaluate_state()
                    return status

        status.error = f"Btrfs check method '{method}' could not find snapshot directory or tool"
        status.evaluate_state()
        return status
