"""Adapter registry and discovery."""

from __future__ import annotations

from typing import Dict, Type

from .base import BaseAdapter, SourceStatus, format_human_age, parse_duration
from .btrfs_snapshot import BtrfsSnapshotAdapter
from .git_repo import GitRepoAdapter
from .restic_borg import BorgAdapter, ResticAdapter
from .rsync_rclone import RsyncRcloneAdapter
from .systemd_timer import SystemdTimerAdapter
from .touch_file import TouchFileAdapter

ADAPTERS: Dict[str, Type[BaseAdapter]] = {
    "git": GitRepoAdapter,
    "dotfiles": GitRepoAdapter,
    "restic": ResticAdapter,
    "borg": BorgAdapter,
    "rsync": RsyncRcloneAdapter,
    "rclone": RsyncRcloneAdapter,
    "rsync_rclone": RsyncRcloneAdapter,
    "btrfs": BtrfsSnapshotAdapter,
    "snapper": BtrfsSnapshotAdapter,
    "btrbk": BtrfsSnapshotAdapter,
    "systemd": SystemdTimerAdapter,
    "systemd-timer": SystemdTimerAdapter,
    "systemd_timer": SystemdTimerAdapter,
    "touch": TouchFileAdapter,
    "touch-file": TouchFileAdapter,
    "touch_file": TouchFileAdapter,
    "file": TouchFileAdapter,
}


def get_adapter(adapter_type: str) -> BaseAdapter | None:
    cls = ADAPTERS.get(adapter_type.lower())
    if cls:
        return cls()
    return None


__all__ = [
    "ADAPTERS",
    "BaseAdapter",
    "SourceStatus",
    "format_human_age",
    "get_adapter",
    "parse_duration",
]
