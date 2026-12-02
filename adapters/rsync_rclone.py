"""Rsync and Rclone job adapters (marker files and log analysis)."""

from __future__ import annotations

import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict

from .base import BaseAdapter, SourceStatus, parse_duration


MAX_LOG_TAIL_BYTES = 64 * 1024
MAX_LOG_TAIL_LINES = 50


def _read_tail_lines(
    path: Path,
    max_lines: int = MAX_LOG_TAIL_LINES,
    max_bytes: int = MAX_LOG_TAIL_BYTES,
) -> list[str]:
    """Read at most `max_lines` from the last `max_bytes` of `path`."""
    with path.open("rb") as fh:
        fh.seek(0, os.SEEK_END)
        file_size = fh.tell()
        if file_size == 0:
            return []
        start_pos = max(0, file_size - max_bytes)
        fh.seek(start_pos, os.SEEK_SET)
        raw = fh.read(max_bytes)

    if start_pos > 0 and b"\n" in raw:
        # Drop the partial line at the seek boundary so we don't split a line or UTF-8 char.
        raw = raw.split(b"\n", 1)[1]

    return raw.decode("utf-8", errors="replace").splitlines()[-max_lines:]


class RsyncRcloneAdapter(BaseAdapter):
    adapter_name = "rsync_rclone"

    def check(self, config: Dict[str, Any], global_defaults: Dict[str, Any]) -> SourceStatus:
        name = config.get("name", "sync-job")
        warning_after = parse_duration(
            config.get("warning_after", global_defaults.get("warning_after", "24h"))
        )
        stale_after = parse_duration(
            config.get("stale_after", global_defaults.get("stale_after", "48h"))
        )
        backup_command = config.get("backup_command")

        status = SourceStatus(
            name=name,
            adapter=config.get("adapter", self.adapter_name),
            warning_after=warning_after,
            stale_after=stale_after,
            backup_command=backup_command,
        )

        marker_file = config.get("marker_file")
        log_file = config.get("log_file")

        if not marker_file and not log_file:
            status.error = "Either 'marker_file' or 'log_file' must be specified"
            status.evaluate_state()
            return status

        # 1. Check marker file if specified
        if marker_file:
            mf = Path(os.path.expanduser(os.path.expandvars(marker_file)))
            if not mf.exists():
                status.last_success = None
                status.detail = f"Marker missing: {mf.name}"
                status.evaluate_state()
                return status

            try:
                mtime = mf.stat().st_mtime
                status.last_success = mtime
                # If marker has content, read first line as detail
                content = mf.read_text().strip()
                if content:
                    status.detail = content.splitlines()[0][:80]
                else:
                    status.detail = f"Marker updated {mf.name}"
                status.evaluate_state()
                return status
            except Exception as ex:
                status.error = f"Cannot read marker file {mf}: {ex}"
                status.evaluate_state()
                return status

        # 2. Check log file if specified
        if log_file:
            lf = Path(os.path.expanduser(os.path.expandvars(log_file)))
            if not lf.exists():
                status.last_success = None
                status.detail = f"Log file missing: {lf.name}"
                status.evaluate_state()
                return status

            try:
                # Read bounded tail to find success markers or completion timestamps
                lines = _read_tail_lines(lf)
                full_tail = "\n".join(lines)

                # Look for rclone success pattern:
                # e.g. "Transferred: ... Elapsed time: ..."
                # or rsync: "total size is ... speedup is ..."
                # or timestamps like 2026/11/07 14:02:10
                ts: float | None = None
                for line in reversed(lines):
                    # ISO or rclone style timestamp: YYYY/MM/DD HH:MM:SS
                    m = re.search(r"(\d{4}[/-]\d{2}[/-]\d{2}[\sT]\d{2}:\d{2}:\d{2})", line)
                    if m:
                        raw_date = m.group(1).replace("/", "-").replace(" ", "T")
                        try:
                            dt = datetime.fromisoformat(raw_date)
                            ts = dt.timestamp()
                            break
                        except Exception:
                            pass

                # Fallback to log file modification time
                if ts is None:
                    ts = lf.stat().st_mtime

                status.last_success = ts
                if "error" in full_tail.lower() and not ("0 errors" in full_tail.lower()):
                    status.detail = "Log has warnings or errors"
                else:
                    status.detail = f"Log updated {lf.name}"

                status.evaluate_state()
                return status

            except Exception as ex:
                status.error = f"Failed to parse log {lf}: {ex}"
                status.evaluate_state()
                return status

        return status
