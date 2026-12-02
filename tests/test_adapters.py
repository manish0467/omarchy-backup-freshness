"""Unit tests for backup-freshness adapters and models."""

from __future__ import annotations

import sys
import tempfile
import time
import unittest
from pathlib import Path

SELF_DIR = Path(__file__).resolve().parent
REPO_ROOT = SELF_DIR.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from adapters.base import SourceStatus, format_human_age, parse_duration
from adapters.git_repo import GitRepoAdapter
from adapters.rsync_rclone import MAX_LOG_TAIL_BYTES, RsyncRcloneAdapter, _read_tail_lines
from adapters.touch_file import TouchFileAdapter


class TestAdapterModels(unittest.TestCase):
    def test_parse_duration(self):
        self.assertEqual(parse_duration("30s"), 30.0)
        self.assertEqual(parse_duration("15m"), 900.0)
        self.assertEqual(parse_duration("2h"), 7200.0)
        self.assertEqual(parse_duration("1d"), 86400.0)
        self.assertEqual(parse_duration("1w"), 604800.0)
        self.assertEqual(parse_duration(3600), 3600.0)

    def test_format_human_age(self):
        self.assertEqual(format_human_age(None), "never")
        self.assertEqual(format_human_age(-5), "now")
        self.assertEqual(format_human_age(45), "45s")
        self.assertEqual(format_human_age(120), "2m")
        self.assertEqual(format_human_age(7200), "2h")
        self.assertEqual(format_human_age(172800), "2d")
        self.assertEqual(format_human_age(1209600), "2w")

    def test_source_status_evaluation(self):
        now = 1000000.0

        # OK status
        st_ok = SourceStatus(
            name="test",
            adapter="test",
            last_success=now - 3600,
            warning_after=7200,
            stale_after=14400,
        )
        st_ok.evaluate_state(now)
        self.assertEqual(st_ok.state, "ok")
        self.assertEqual(st_ok.human_age, "1h")

        # Warning status
        st_warn = SourceStatus(
            name="test",
            adapter="test",
            last_success=now - 8000,
            warning_after=7200,
            stale_after=14400,
        )
        st_warn.evaluate_state(now)
        self.assertEqual(st_warn.state, "warning")
        self.assertEqual(st_warn.human_age, "2h")

        # Stale status
        st_stale = SourceStatus(
            name="test",
            adapter="test",
            last_success=now - 20000,
            warning_after=7200,
            stale_after=14400,
        )
        st_stale.evaluate_state(now)
        self.assertEqual(st_stale.state, "stale")

        # Error status
        st_err = SourceStatus(
            name="test",
            adapter="test",
            last_success=now - 3600,
            error="Connection refused",
        )
        st_err.evaluate_state(now)
        self.assertEqual(st_err.state, "error")

        # Unknown / never run
        st_unk = SourceStatus(name="test", adapter="test")
        st_unk.evaluate_state(now)
        self.assertEqual(st_unk.state, "unknown")
        self.assertEqual(st_unk.human_age, "never")


class TestTouchFileAdapter(unittest.TestCase):
    def test_touch_file(self):
        adapter = TouchFileAdapter()
        with tempfile.NamedTemporaryFile("w", delete=False) as tf:
            tf.write("Backup complete successfully\n")
            tf_path = tf.name

        cfg = {"name": "test-marker", "path": tf_path, "warning_after": "1h", "stale_after": "2h"}
        status = adapter.check(cfg, {})
        self.assertEqual(status.state, "ok")
        self.assertEqual(status.detail, "Backup complete successfully")
        self.assertIsNotNone(status.last_success)
        Path(tf_path).unlink(missing_ok=True)


class TestRsyncRcloneAdapter(unittest.TestCase):
    def test_bounded_tail_on_large_log(self):
        adapter = RsyncRcloneAdapter()
        now_str = time.strftime("%Y/%m/%d %H:%M:%S")
        with tempfile.NamedTemporaryFile("w", delete=False) as tf:
            # Write > 2x MAX_LOG_TAIL_BYTES of old error lines, then a clean recent tail
            old_line = "2020/01/01 00:00:00 ERROR old failure that should be outside tail\n"
            repeat = (MAX_LOG_TAIL_BYTES * 2) // len(old_line) + 10
            tf.write(old_line * repeat)
            for i in range(55):
                tf.write(f"{now_str} INFO: Transferred file {i}, 0 errors\n")
            log_path = tf.name

        try:
            tail = _read_tail_lines(Path(log_path))
            self.assertEqual(len(tail), 50)
            self.assertNotIn("2020/01/01", "\n".join(tail))

            cfg = {"name": "rclone-job", "log_file": log_path, "warning_after": "1h", "stale_after": "2h"}
            status = adapter.check(cfg, {})
            self.assertEqual(status.state, "ok")
            self.assertEqual(status.detail, f"Log updated {Path(log_path).name}")
            self.assertIsNotNone(status.last_success)
        finally:
            Path(log_path).unlink(missing_ok=True)

    def test_empty_and_single_long_line_log(self):
        with tempfile.NamedTemporaryFile("wb", delete=False) as tf:
            empty_path = tf.name
        try:
            self.assertEqual(_read_tail_lines(Path(empty_path)), [])
        finally:
            Path(empty_path).unlink(missing_ok=True)

        with tempfile.NamedTemporaryFile("wb", delete=False) as tf:
            tf.write(b"x" * (MAX_LOG_TAIL_BYTES * 2))
            long_path = tf.name
        try:
            tail = _read_tail_lines(Path(long_path))
            self.assertEqual(len(tail), 1)
            self.assertEqual(len(tail[0]), MAX_LOG_TAIL_BYTES)
        finally:
            Path(long_path).unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
