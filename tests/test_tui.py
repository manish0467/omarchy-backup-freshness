"""Unit tests for bin/backup-freshness-tui safe metadata rendering."""

from __future__ import annotations

import importlib.machinery
import importlib.util
import io
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
TUI_PATH = REPO_ROOT / "bin" / "backup-freshness-tui"


def _load_tui_module():
    loader = importlib.machinery.SourceFileLoader("backup_freshness_tui", str(TUI_PATH))
    spec = importlib.util.spec_from_loader("backup_freshness_tui", loader)
    assert spec is not None
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class TestBackupFreshnessTui(unittest.TestCase):
    def test_show_source_details_renders_quotes_without_shell(self):
        tui = _load_tui_module()
        stdscr = mock.MagicMock()
        source = {
            "name": "borg'; touch /tmp/pwned #",
            "state": "ok",
            "human_age": "5m",
            "detail": "archive-'$(id)'",
        }

        buf = io.StringIO()
        with (
            mock.patch.object(tui.curses, "def_prog_mode"),
            mock.patch.object(tui.curses, "endwin"),
            mock.patch.object(tui.curses, "reset_prog_mode"),
            mock.patch.object(tui.subprocess, "run") as mock_run,
            mock.patch("builtins.input", return_value=""),
            redirect_stdout(buf),
        ):
            tui.show_source_details(stdscr, source)

        mock_run.assert_not_called()
        out = buf.getvalue()
        self.assertIn("Source details for: borg'; touch /tmp/pwned #", out)
        self.assertIn("Detail: archive-'$(id)'", out)

    def test_run_argv_interactive_never_uses_shell(self):
        tui = _load_tui_module()
        stdscr = mock.MagicMock()
        argv = [["git", "-C", "/tmp/repo'; id #", "status"]]

        with (
            mock.patch.object(tui.curses, "def_prog_mode"),
            mock.patch.object(tui.curses, "endwin"),
            mock.patch.object(tui.curses, "reset_prog_mode"),
            mock.patch.object(tui.subprocess, "run") as mock_run,
            mock.patch("builtins.input", return_value=""),
            redirect_stdout(io.StringIO()),
        ):
            tui.run_argv_interactive(stdscr, argv, "Git status")

        mock_run.assert_called_once_with(argv[0], check=False)


if __name__ == "__main__":
    unittest.main()
