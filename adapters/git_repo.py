"""Git repository adapter (specialized for dotfiles and GNU Stow configs)."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any, Dict

from .base import BaseAdapter, SourceStatus, parse_duration


class GitRepoAdapter(BaseAdapter):
    adapter_name = "git"

    def check(self, config: Dict[str, Any], global_defaults: Dict[str, Any]) -> SourceStatus:
        name = config.get("name", "dotfiles")
        raw_path = config.get("path", config.get("repo", "~/dotfiles"))
        repo_path = Path(os.path.expanduser(os.path.expandvars(raw_path))).resolve()

        warning_after = parse_duration(
            config.get("warning_after", global_defaults.get("warning_after", "12h"))
        )
        stale_after = parse_duration(
            config.get("stale_after", global_defaults.get("stale_after", "24h"))
        )
        timeout = float(config.get("timeout", global_defaults.get("timeout", 10)))
        backup_command = config.get(
            "backup_command",
            f"omarchy-launch-floating-terminal-with-presentation 'cd {repo_path} && git status && gum confirm \"Commit and push changes?\" && git add -A && git commit -m \"sync dotfiles\" && git push'",
        )

        check_uncommitted = config.get("check_uncommitted", True)
        check_unpushed = config.get("check_unpushed", True)

        status = SourceStatus(
            name=name,
            adapter=self.adapter_name,
            warning_after=warning_after,
            stale_after=stale_after,
            backup_command=backup_command,
        )

        if not repo_path.is_dir():
            status.error = f"Directory not found: {repo_path}"
            status.evaluate_state()
            return status

        if not (repo_path / ".git").exists():
            status.error = f"Not a git repository: {repo_path}"
            status.evaluate_state()
            return status

        # Safe environment: disable interactive password prompts and terminal hooks
        env = os.environ.copy()
        env["GIT_TERMINAL_PROMPT"] = "0"
        env["GIT_SSH_COMMAND"] = "ssh -o BatchMode=yes"

        def run_git(args: list[str]) -> tuple[int, str, str]:
            res = subprocess.run(
                ["git", "-C", str(repo_path)] + args,
                capture_output=True,
                text=True,
                timeout=timeout,
                stdin=subprocess.DEVNULL,
                env=env,
            )
            return res.returncode, res.stdout.strip(), res.stderr.strip()

        try:
            # 1. Determine last push / commit timestamp
            # Prefer remote tracking branch timestamp if configured
            last_ts: float | None = None
            code, out, _ = run_git(["log", "-1", "--format=%ct", "@{u}"])
            if code == 0 and out.isdigit():
                last_ts = float(out)
            else:
                # Fallback to local HEAD commit timestamp
                code, out, _ = run_git(["log", "-1", "--format=%ct", "HEAD"])
                if code == 0 and out.isdigit():
                    last_ts = float(out)

            status.last_success = last_ts

            # 2. Check uncommitted changes
            uncommitted_count = 0
            untracked_count = 0
            if check_uncommitted:
                code, out, _ = run_git(["status", "--porcelain"])
                if code == 0 and out:
                    lines = [line.strip() for line in out.splitlines() if line.strip()]
                    for line in lines:
                        if line.startswith("??"):
                            untracked_count += 1
                        else:
                            uncommitted_count += 1

            # 3. Check unpushed commits
            unpushed_count = 0
            if check_unpushed:
                code, out, _ = run_git(["rev-list", "--count", "@{u}..HEAD"])
                if code == 0 and out.isdigit():
                    unpushed_count = int(out)

            # Build detail message
            details = []
            if uncommitted_count > 0:
                details.append(f"{uncommitted_count} uncommitted")
            if untracked_count > 0:
                details.append(f"{untracked_count} untracked")
            if unpushed_count > 0:
                details.append(f"{unpushed_count} unpushed")

            if not details:
                status.detail = "clean, in sync"
            else:
                status.detail = ", ".join(details)

            # If there are uncommitted or unpushed changes, we note it
            status.evaluate_state()

            # Optional rule: if there are uncommitted changes and config wants warning/stale:
            if config.get("stale_if_uncommitted", False) and (uncommitted_count > 0 or untracked_count > 0):
                status.state = "stale"
            elif config.get("warning_if_unpushed", False) and unpushed_count > 0 and status.state == "ok":
                status.state = "warning"

            return status

        except subprocess.TimeoutExpired:
            status.error = f"Git command timed out after {timeout}s"
            status.evaluate_state()
            return status
        except Exception as ex:
            status.error = f"Git check failed: {ex}"
            status.evaluate_state()
            return status
