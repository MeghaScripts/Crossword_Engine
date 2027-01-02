"""UI tests with harmless test processes and temporary folders. No model calls."""
import sys
import tempfile
import time
import types
import unittest
import warnings
from pathlib import Path
from unittest import mock

try:
    import psutil  # noqa: F401
    from streamlit.testing.v1 import AppTest
except ImportError:
    AppTest = None

ROOT = Path(__file__).resolve().parent.parent


@unittest.skipIf(AppTest is None, "UI packages not installed")
class ProcessTests(unittest.TestCase):
    def setUp(self):
        warnings.simplefilter("ignore", ResourceWarning)  # jobs outlive their Popen handle
        from ui import process_manager as jobs
        self.jobs = jobs
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        base = Path(folder.name) / "path with spaces"
        for name, value in (("FOLDER", base), ("STATE", base / "job.json"),
                            ("EXIT", base / "exit.json")):
            patcher = mock.patch.object(jobs, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(jobs.stop)

    def python(self, code):
        return [sys.executable, "-c", code]

    def test_duplicate_blocked_then_stopped(self):
        self.jobs.start("train", command=self.python("import time; time.sleep(30)"))
        with self.assertRaises(RuntimeError):
            self.jobs.start("evaluate", command=self.python("pass"))
        self.assertEqual(self.jobs.status()["state"], "running")
        self.assertTrue(self.jobs.stop())
        self.assertEqual(self.jobs.status()["state"], "stopped")

    def test_completion_and_crash(self):
        ok = ("from ui import process_manager as p; from pathlib import Path;"
              "f=Path(r'{}'); p.FOLDER, p.EXIT=f, f/'exit.json'; p.finish(0)")
        self.jobs.start("train", command=self.python(ok.format(self.jobs.FOLDER)))
        self.assertEqual(self.wait(), "completed")
        self.jobs.start("train", command=self.python("raise SystemExit(3)"))
        self.assertEqual(self.wait(), "failed")

    def wait(self):
        for _ in range(200):
            state = self.jobs.status()["state"]
            if state != "running":
                return state
            time.sleep(0.1)
        return "timeout"


@unittest.skipIf(AppTest is None, "UI packages not installed")
class PageTests(unittest.TestCase):
    def test_every_page_renders(self):
        for name in ("live", "overview", "training", "learning", "story", "watch", "players", "evaluation",
                     "finals", "logs", "configuration"):
            script = (f"import sys; sys.path.insert(0, r'{ROOT}')\n"
                      f"import runpy, streamlit as st\n"
                      f"class Nav:\n    def run(self): pass\n"
                      f"st.navigation = lambda *a, **k: Nav()\n"
                      f"runpy.run_path(r'{ROOT / 'app.py'}')['{name}']()\n")
            page = AppTest.from_string(script, default_timeout=60).run()
            self.assertEqual([e.value for e in page.exception], [], name)


@unittest.skipIf(AppTest is None, "UI packages not installed")
class LogTests(unittest.TestCase):
    def test_levels_meanings_and_secrets(self):
        from ui import data_loader as data
        rows = data.parse_log("2026-12-31 15:13:38,928 llm: HTTP 503, retrying in 15s\n"
                              "RuntimeError: api-key=abc123 failed")
        self.assertEqual([r["level"] for r in rows], ["WARNING", "ERROR"])
        self.assertIn("503", data.explain(rows[0]["message"]))
        self.assertNotIn("abc123", rows[1]["message"])


class ActivityTests(unittest.TestCase):
    def setUp(self):
        from engine import activity
        self.activity = activity
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "activity.jsonl"
        for patcher in (mock.patch.object(activity, "PATH", self.path),
                        mock.patch.dict(activity._state, failed=False)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_watching_changes_nothing_and_never_breaks_a_run(self):
        module = types.SimpleNamespace(add=lambda a, b=0: a + b)
        self.activity.watch(module, "add", before=lambda args, kwargs: 1 / 0,
                            after=lambda args, kwargs, out: ("sum", {"value": out}))
        self.assertEqual(module.add(2, b=3), 5)
        self.assertIn('"value": 5', self.path.read_text())
        with mock.patch.object(self.activity, "PATH", self.path / "no" / "folder"):
            self.assertEqual(module.add(1), 1)

    def test_errors_are_recorded_and_still_raised(self):
        def fail():
            raise RuntimeError("HTTP 429")
        module = types.SimpleNamespace(fail=fail)
        self.activity.watch(module, "fail")
        with self.assertRaises(RuntimeError):
            module.fail()
        self.assertIn('"kind": "error"', self.path.read_text())


if __name__ == "__main__":
    unittest.main()
