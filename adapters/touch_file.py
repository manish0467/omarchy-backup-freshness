"""Generic touch file adapter (mtime tracking for any backup script)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict

from .base import BaseAdapter, SourceStatus, parse_duration


class TouchFileAdapter(BaseAdapter):
    adapter_name = "touch_file"

    def check(self, config: Dict[str, Any], global_defaults: Dict[str, Any]) -> SourceStatus:
        name = config.get("name", "marker")
        raw_path = config.get("path", config.get("file", ""))
        warning_after = parse_duration(
            config.get("warning_after", global_defaults.get("warning_after", "24h"))
        )
        stale_after = parse_duration(
            config.get("stale_after", global_defaults.get("stale_after", "48h"))
        )
        backup_command = config.get("backup_command")

        status = SourceStatus(
            name=name,
            adapter=self.adapter_name,
            warning_after=warning_after,
            stale_after=stale_after,
            backup_command=backup_command,
        )

        if not raw_path:
            status.error = "No file path configured"
            status.evaluate_state()
            return status

        fp = Path(os.path.expanduser(os.path.expandvars(raw_path))).resolve()
        if not fp.exists():
            status.last_success = None
            status.detail = f"File missing: {fp.name}"
            status.evaluate_state()
            return status

        try:
            mtime = fp.stat().st_mtime
            status.last_success = mtime
            content = fp.read_text(errors="replace").strip()
            if content:
                status.detail = content.splitlines()[0][:60]
            else:
                status.detail = f"Stamp {fp.name}"
            status.evaluate_state()
            return status
        except Exception as ex:
            status.error = f"Cannot read {fp}: {ex}"
            status.evaluate_state()
            return status
