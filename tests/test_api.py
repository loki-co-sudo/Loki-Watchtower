import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from loki_watchtower.api import build_app
from loki_watchtower.config import Config

AI_EDR_LINES = (
    '{"ts": "2026-08-03T16:00:01+00:00", "event": "snapshot_taken"}\n'
    '{"ts": "2026-08-03T16:00:03+00:00", "event": "action_executed"}\n'
)
# 2026-08-04T01:00:02+09:00 == 2026-08-03T16:00:02+00:00 (ai-edrの2件の間の時刻)
LOKI_PROTECTION_LINES = (
    '{"timestamp": "2026-08-04T01:00:02+09:00", "event_type": "test_notify", '
    '"severity": "warning", "details": {}}\n'
)


class GetEventsTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        tmp_path = Path(self._tmp.name)
        self.ai_edr_log = tmp_path / "ai_edr_audit.log.jsonl"
        self.loki_protection_log = tmp_path / "loki-protection.log"
        self.addCleanup(self._tmp.cleanup)

    def _client(self) -> TestClient:
        config = Config(
            ai_edr_log_path=str(self.ai_edr_log),
            loki_protection_log_path=str(self.loki_protection_log),
        )
        return TestClient(build_app(config))

    def test_merges_both_sources_in_descending_chronological_order(self):
        self.ai_edr_log.write_text(AI_EDR_LINES)
        self.loki_protection_log.write_text(LOKI_PROTECTION_LINES)

        response = self._client().get("/events")

        self.assertEqual(response.status_code, 200)
        events = response.json()
        self.assertEqual(
            [e["event_type"] for e in events],
            ["action_executed", "test_notify", "snapshot_taken"],
        )
        self.assertEqual([e["source"] for e in events], ["ai-edr", "loki-protection", "ai-edr"])

    def test_missing_log_files_return_empty_list(self):
        response = self._client().get("/events")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [])

    def test_limit_returns_only_most_recent_events(self):
        self.ai_edr_log.write_text(AI_EDR_LINES)
        self.loki_protection_log.write_text(LOKI_PROTECTION_LINES)

        response = self._client().get("/events", params={"limit": 2})

        self.assertEqual(response.status_code, 200)
        events = response.json()
        self.assertEqual([e["event_type"] for e in events], ["action_executed", "test_notify"])

    def test_non_positive_limit_is_rejected(self):
        response = self._client().get("/events", params={"limit": 0})

        self.assertEqual(response.status_code, 422)


class WebUiStaticFilesTest(unittest.TestCase):
    """T1-3: web/ がFastAPIから配信され、/eventsのAPIルートを奪わないことを確認する。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        config = Config(
            ai_edr_log_path=str(Path(self._tmp.name) / "missing-ai-edr.jsonl"),
            loki_protection_log_path=str(Path(self._tmp.name) / "missing-loki-protection.log"),
        )
        self.client = TestClient(build_app(config))

    def test_root_serves_index_html(self):
        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertIn("Loki Watchtower", response.text)

    def test_events_route_still_reachable_alongside_static_mount(self):
        response = self.client.get("/events")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [])


if __name__ == "__main__":
    unittest.main()
