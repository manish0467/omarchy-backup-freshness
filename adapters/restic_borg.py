"""Restic and Borg backup tool adapters."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict

from .base import BaseAdapter, SourceStatus, parse_duration


def parse_iso_timestamp(ts_str: str) -> float | None:
    """Parse ISO8601 strings commonly returned by restic/borg JSON output."""
    try:
        # Normalize timezone offsets like +00:00 or trailing Z
        s = ts_str.strip()
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s)
        return dt.timestamp()
    except Exception:
        return None


class ResticAdapter(BaseAdapter):
    adapter_name = "restic"

    def check(self, config: Dict[str, Any], global_defaults: Dict[str, Any]) -> SourceStatus:
        name = config.get("name", "restic")
        warning_after = parse_duration(
            config.get("warning_after", global_defaults.get("warning_after", "24h"))
        )
        stale_after = parse_duration(
            config.get("stale_after", global_defaults.get("stale_after", "48h"))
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

        restic_bin = shutil.which("restic")
        if not restic_bin:
            status.error = "restic binary not found in PATH"
            status.evaluate_state()
            return status

        repo = config.get("repo", os.environ.get("RESTIC_REPOSITORY"))
        if not repo:
            status.error = "No restic repository configured (repo or RESTIC_REPOSITORY)"
            status.evaluate_state()
            return status

        cmd = [restic_bin, "snapshots", "--json", "--latest", "1"]
        if config.get("repo"):
            cmd.extend(["--repo", str(config["repo"])])

        password_file = config.get("password_file")
        if password_file:
            pf = Path(os.path.expanduser(os.path.expandvars(password_file)))
            if pf.is_file():
                cmd.extend(["--password-file", str(pf)])
            else:
                status.error = f"Password file not found: {pf}"
                status.evaluate_state()
                return status

        password_command = config.get("password_command")
        if password_command:
            cmd.extend(["--password-command", str(password_command)])

        env = os.environ.copy()

        try:
            res = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout,
                stdin=subprocess.DEVNULL,
                env=env,
            )
            if res.returncode != 0:
                err = res.stderr.strip() or res.stdout.strip()
                status.error = f"restic failed (exit {res.returncode}): {err[:120]}"
                status.evaluate_state()
                return status

            data = json.loads(res.stdout)
            if not isinstance(data, list) or len(data) == 0:
                status.last_success = None
                status.detail = "No snapshots found in repo"
                status.evaluate_state()
                return status

            latest = data[0]
            time_str = latest.get("time", "")
            ts = parse_iso_timestamp(time_str)
            status.last_success = ts
            snap_short = latest.get("short_id", latest.get("id", "")[:8])
            tags = ", ".join(latest.get("tags", []))
            paths = ", ".join(latest.get("paths", []))
            detail_parts = [f"snap: {snap_short}"]
            if tags:
                detail_parts.append(f"tags: [{tags}]")
            elif paths:
                detail_parts.append(f"paths: {paths}")
            status.detail = ", ".join(detail_parts)
            status.evaluate_state()
            return status

        except subprocess.TimeoutExpired:
            status.error = f"restic timed out after {timeout}s"
            status.evaluate_state()
            return status
        except json.JSONDecodeError:
            status.error = "Failed to parse restic JSON output"
            status.evaluate_state()
            return status
        except Exception as ex:
            status.error = f"restic check error: {ex}"
            status.evaluate_state()
            return status


class BorgAdapter(BaseAdapter):
    adapter_name = "borg"

    def check(self, config: Dict[str, Any], global_defaults: Dict[str, Any]) -> SourceStatus:
        name = config.get("name", "borg")
        warning_after = parse_duration(
            config.get("warning_after", global_defaults.get("warning_after", "24h"))
        )
        stale_after = parse_duration(
            config.get("stale_after", global_defaults.get("stale_after", "48h"))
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

        borg_bin = shutil.which("borg")
        if not borg_bin:
            status.error = "borg binary not found in PATH"
            status.evaluate_state()
            return status

        repo = config.get("repo", os.environ.get("BORG_REPO"))
        if not repo:
            status.error = "No borg repo configured (repo or BORG_REPO)"
            status.evaluate_state()
            return status

        cmd = [borg_bin, "list", "--json", "--last", "1", repo]
        env = os.environ.copy()
        if "passphrase" in config:
            env["BORG_PASSPHRASE"] = config["passphrase"]

        try:
            res = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout,
                stdin=subprocess.DEVNULL,
                env=env,
            )
            if res.returncode != 0:
                err = res.stderr.strip() or res.stdout.strip()
                status.error = f"borg failed (exit {res.returncode}): {err[:120]}"
                status.evaluate_state()
                return status

            data = json.loads(res.stdout)
            archives = data.get("archives", [])
            if not archives:
                status.last_success = None
                status.detail = "No archives found in repository"
                status.evaluate_state()
                return status

            latest = archives[-1]
            time_str = latest.get("time", latest.get("start", ""))
            status.last_success = parse_iso_timestamp(time_str)
            archive_name = latest.get("name", latest.get("archive", ""))
            status.detail = f"archive: {archive_name}"
            status.evaluate_state()
            return status

        except subprocess.TimeoutExpired:
            status.error = f"borg timed out after {timeout}s"
            status.evaluate_state()
            return status
        except json.JSONDecodeError:
            status.error = "Failed to parse borg JSON output"
            status.evaluate_state()
            return status
        except Exception as ex:
            status.error = f"borg check error: {ex}"
            status.evaluate_state()
            return status
