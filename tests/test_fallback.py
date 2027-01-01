"""Model fallback, with fake providers and no network."""
import io
import json
import os
import tempfile
import unittest
import urllib.error
from unittest import mock

import llm


class FallbackTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = mock.patch.dict(os.environ, {
            "CACHE_DIR": folder.name, "CREATOR_MODEL": "gemini:first,gemini:second",
            "PLAYER_MODEL": "gemini:a,gemini:b"})
        env.start()
        self.addCleanup(env.stop)
        llm._SKIP.clear()
        self.addCleanup(llm._SKIP.clear)

    def test_switches_then_reuses_cache(self):
        calls = []

        def fake(model, *args):
            calls.append(model)
            if model == "first":
                raise llm.ModelUnavailable("HTTP 429: per day")
            return '{"ok": [1]}'

        with mock.patch.dict(llm.PROVIDERS, {"gemini": fake}):
            for prompt in ("one", "two", "one"):
                self.assertEqual(llm.ask_json("CREATOR_MODEL", "s", prompt), {"ok": [1]})
        self.assertEqual(calls, ["first", "second", "second"])
        self.assertEqual(llm.USED[-1], ("CREATOR_MODEL", "gemini:second"))

    def test_player_cannot_change(self):
        with self.assertRaises(ValueError):
            llm.ask_json("PLAYER_MODEL", "s", "p")

    def test_daily_limit_fails_without_waiting(self):
        body = json.dumps({"error": {"message": "requests per day limit exceeded"}}).encode()
        error = urllib.error.HTTPError("u", 429, "x", {}, io.BytesIO(body))
        with mock.patch.object(llm.urllib.request, "urlopen", side_effect=error), \
                mock.patch.object(llm.time, "sleep") as sleep:
            with self.assertRaises(llm.ModelUnavailable):
                llm._post("https://example.com", {})
        sleep.assert_not_called()


if __name__ == "__main__":
    unittest.main()
