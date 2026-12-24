import json
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from loki_watchtower.api import build_app
from loki_watchtower.config import Config

TEST_TOKEN = "test-token-fixed-for-unit-tests"
AUTH_HEADERS = {"Authorization": f"Bearer {TEST_TOKEN}"}

AI_EDR_LINES = (
    '{"ts": "2026-08-03T16:00:01+00:00", "event": "snapshot_taken"}\n'
    '{"ts": "2026-08-03T16:00:03+00:00", "event": "action_executed"}\n'
)
# 2026-08-04T01:00:02+09:00 == 2026-08-03T16:00:02+00:00 (ai-edrの2件の間の時刻)
LOKI_PROTECTION_LINES = (
    '{"timestamp": "2026-08-04T01:00:02+09:00", "event_type": "test_notify", '
    '"severity": "warning", "details": {}}\n'
)


class ApiTestBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        tmp_path = Path(self._tmp.name)
        self.ai_edr_log = tmp_path / "ai_edr_audit.log.jsonl"
        self.loki_protection_log = tmp_path / "loki-protection.log"
        self.addCleanup(self._tmp.cleanup)

    def _client(self, ai_edr_client=None) -> TestClient:
        config = Config(
            ai_edr_log_path=str(self.ai_edr_log),
            loki_protection_log_path=str(self.loki_protection_log),
        )
        return TestClient(build_app(config, TEST_TOKEN, ai_edr_client=ai_edr_client))


class GetEventsTest(ApiTestBase):
    def test_merges_both_sources_in_descending_chronological_order(self):
        self.ai_edr_log.write_text(AI_EDR_LINES)
        self.loki_protection_log.write_text(LOKI_PROTECTION_LINES)

        response = self._client().get("/events", headers=AUTH_HEADERS)

        self.assertEqual(response.status_code, 200)
        events = response.json()
        self.assertEqual(
            [e["event_type"] for e in events],
            ["action_executed", "test_notify", "snapshot_taken"],
        )
        self.assertEqual([e["source"] for e in events], ["ai-edr", "loki-protection", "ai-edr"])

    def test_routine_records_can_be_hidden_but_exposed_ports_stay(self):
        self.ai_edr_log.write_text(AI_EDR_LINES)

        def port(second, details):
            return json.dumps({"timestamp": f"2026-08-04T01:00:{second}+09:00", "event_type": "new_listen_port",
                               "severity": "low", "details": details}) + "\n"

        self.loki_protection_log.write_text(
            port(10, {"port": 1, "bind_addrs": ["127.0.0.1", "::1"]})
            + port(11, {"port": 2, "bind_addrs": ["127.0.0.1", "0.0.0.0"]})
            + port(12, {"port": 3})
        )
        client = self._client()
        hidden = client.get("/events", params={"routine": "false"}, headers=AUTH_HEADERS).json()
        self.assertEqual([e["raw"].get("details", {}).get("port") for e in hidden], [3, 2, None])
        self.assertEqual(hidden[-1]["event_type"], "action_executed")
        self.assertEqual(len(client.get("/events", headers=AUTH_HEADERS).json()), 5)

    def test_missing_log_files_return_empty_list(self):
        response = self._client().get("/events", headers=AUTH_HEADERS)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [])

    def test_limit_returns_only_most_recent_events(self):
        self.ai_edr_log.write_text(AI_EDR_LINES)
        self.loki_protection_log.write_text(LOKI_PROTECTION_LINES)

        response = self._client().get("/events", params={"limit": 2}, headers=AUTH_HEADERS)

        self.assertEqual(response.status_code, 200)
        events = response.json()
        self.assertEqual([e["event_type"] for e in events], ["action_executed", "test_notify"])

    def test_non_positive_limit_is_rejected(self):
        response = self._client().get("/events", params={"limit": 0}, headers=AUTH_HEADERS)

        self.assertEqual(response.status_code, 422)


class GetEventsAuthTest(ApiTestBase):
    """docs/ROADMAP.md Phase 3 T3-1: トークン無し/不一致は401。"""

    def test_missing_token_is_rejected(self):
        response = self._client().get("/events")

        self.assertEqual(response.status_code, 401)

    def test_wrong_token_is_rejected(self):
        response = self._client().get(
            "/events", headers={"Authorization": "Bearer not-the-right-token"}
        )

        self.assertEqual(response.status_code, 401)

    def test_correct_token_is_accepted(self):
        response = self._client().get("/events", headers=AUTH_HEADERS)

        self.assertEqual(response.status_code, 200)


class GetSourcesTest(ApiTestBase):
    """`GET /sources`: 各ログソースの状態(ok/missing/unreadable)をそのまま返す。
    `GET /events`はunreadableでも空リストにして落ちないが、それだけでは利用者から
    「イベントが無い」のか「読めていない」のか区別が付かないため別エンドポイントで公開する。"""

    def test_requires_auth(self):
        response = self._client().get("/sources")

        self.assertEqual(response.status_code, 401)

    def test_reports_missing_when_files_absent(self):
        response = self._client().get("/sources", headers=AUTH_HEADERS)

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["ai-edr"]["status"], "missing")
        self.assertEqual(body["loki-protection"]["status"], "missing")
        self.assertEqual(body["ai-edr"]["path"], str(self.ai_edr_log))

    def test_reports_ok_when_file_readable(self):
        self.ai_edr_log.write_text(AI_EDR_LINES)

        response = self._client().get("/sources", headers=AUTH_HEADERS)

        self.assertEqual(response.json()["ai-edr"]["status"], "ok")

    def test_reports_unreadable_when_permission_denied(self):
        self.loki_protection_log.write_text(LOKI_PROTECTION_LINES)
        self.loki_protection_log.chmod(0o000)
        try:
            response = self._client().get("/sources", headers=AUTH_HEADERS)
        finally:
            self.loki_protection_log.chmod(0o600)

        self.assertEqual(response.json()["loki-protection"]["status"], "unreadable")


class GetEventsFilterTest(ApiTestBase):
    """docs/ROADMAP.md Phase 2 T2-1: source/severity/since/qによる絞り込み。"""

    def setUp(self):
        super().setUp()
        self.ai_edr_log.write_text(
            '{"ts": "2026-08-03T16:00:00+00:00", "event": "snapshot_taken", "process_count": 5}\n'
            '{"ts": "2026-08-03T16:05:00+00:00", "event": "action_executed", "action": "quarantine"}\n'
        )
        self.loki_protection_log.write_text(
            '{"timestamp": "2026-08-03T16:02:00+00:00", "event_type": "block", '
            '"severity": "critical", "details": {"ip": "1.2.3.4"}}\n'
            '{"timestamp": "2026-08-03T16:10:00+00:00", "event_type": "test_notify", '
            '"severity": "info", "details": {}}\n'
        )

    def test_filter_by_source(self):
        response = self._client().get(
            "/events", params={"source": "loki-protection"}, headers=AUTH_HEADERS
        )

        self.assertEqual(response.status_code, 200)
        sources = {e["source"] for e in response.json()}
        self.assertEqual(sources, {"loki-protection"})

    def test_filter_by_invalid_source_is_rejected(self):
        response = self._client().get(
            "/events", params={"source": "not-a-real-source"}, headers=AUTH_HEADERS
        )

        self.assertEqual(response.status_code, 422)

    def test_filter_by_severity(self):
        response = self._client().get(
            "/events", params={"severity": "critical"}, headers=AUTH_HEADERS
        )

        self.assertEqual(response.status_code, 200)
        events = response.json()
        self.assertEqual([e["event_type"] for e in events], ["block"])

    def test_filter_by_since(self):
        response = self._client().get(
            "/events", params={"since": "2026-08-03T16:04:00+00:00"}, headers=AUTH_HEADERS
        )

        self.assertEqual(response.status_code, 200)
        events = response.json()
        self.assertEqual(
            {e["event_type"] for e in events}, {"action_executed", "test_notify"}
        )

    def test_filter_by_invalid_since_is_rejected(self):
        response = self._client().get(
            "/events", params={"since": "not-a-date"}, headers=AUTH_HEADERS
        )

        self.assertEqual(response.status_code, 422)

    def test_filter_by_keyword(self):
        response = self._client().get("/events", params={"q": "1.2.3.4"}, headers=AUTH_HEADERS)

        self.assertEqual(response.status_code, 200)
        events = response.json()
        self.assertEqual([e["event_type"] for e in events], ["block"])


class GetEventsCorrelationTest(ApiTestBase):
    """docs/ROADMAP.md Phase 2 T2-2: 近接する異ソースイベントにcorrelated=trueが付く。"""

    def test_close_cross_source_events_are_marked_correlated(self):
        self.ai_edr_log.write_text(
            '{"ts": "2026-08-03T16:00:00+00:00", "event": "snapshot_taken"}\n'
        )
        self.loki_protection_log.write_text(
            '{"timestamp": "2026-08-03T16:00:05+00:00", "event_type": "block", '
            '"severity": "critical", "details": {}}\n'
        )

        response = self._client().get("/events", headers=AUTH_HEADERS)

        self.assertEqual(response.status_code, 200)
        events = response.json()
        self.assertEqual(len(events), 2)
        self.assertTrue(all(e["correlated"] for e in events))

    def test_isolated_event_is_not_marked_correlated(self):
        self.ai_edr_log.write_text(
            '{"ts": "2026-08-03T16:00:00+00:00", "event": "snapshot_taken"}\n'
        )

        response = self._client().get("/events", headers=AUTH_HEADERS)

        self.assertEqual(response.status_code, 200)
        events = response.json()
        self.assertEqual(len(events), 1)
        self.assertFalse(events[0]["correlated"])


class FakeAiEdrClient:
    """docs/ROADMAP.md Phase 4 T4-2のテスト用。実際のHTTP通信をせず、
    AiEdrClientと同じインターフェース(available/get_pending/get_quarantine)を提供する。"""

    def __init__(self, *, available=True, pending=None, quarantine=None, error=None):
        self.available = available
        self._pending = pending or []
        self._quarantine = quarantine or []
        self._error = error

    def get_pending(self):
        if self._error:
            raise self._error
        return self._pending

    def get_quarantine(self):
        if self._error:
            raise self._error
        return self._quarantine


class AiEdrProxyTest(ApiTestBase):
    """docs/ROADMAP.md Phase 4 T4-2: ai-edrのcontrol_apiを読み取り専用で中継する。"""

    def test_get_pending_proxies_fake_client(self):
        fake = FakeAiEdrClient(pending=[{"id": "abc", "action": {"action": "kill_process"}}])

        response = self._client(ai_edr_client=fake).get("/ai-edr/pending", headers=AUTH_HEADERS)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [{"id": "abc", "action": {"action": "kill_process"}}])

    def test_get_quarantine_proxies_fake_client(self):
        fake = FakeAiEdrClient(quarantine=[{"quarantine_id": "q1"}])

        response = self._client(ai_edr_client=fake).get(
            "/ai-edr/quarantine", headers=AUTH_HEADERS
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [{"quarantine_id": "q1"}])

    def test_unavailable_client_returns_503(self):
        fake = FakeAiEdrClient(available=False)

        response = self._client(ai_edr_client=fake).get("/ai-edr/pending", headers=AUTH_HEADERS)

        self.assertEqual(response.status_code, 503)

    def test_upstream_error_returns_502(self):
        import httpx

        fake = FakeAiEdrClient(error=httpx.ConnectError("connection refused"))

        response = self._client(ai_edr_client=fake).get("/ai-edr/pending", headers=AUTH_HEADERS)

        self.assertEqual(response.status_code, 502)

    def test_ai_edr_routes_require_auth(self):
        fake = FakeAiEdrClient()

        response = self._client(ai_edr_client=fake).get("/ai-edr/pending")

        self.assertEqual(response.status_code, 401)


class WebUiStaticFilesTest(unittest.TestCase):
    """T1-3: web/ がFastAPIから配信され、/eventsのAPIルートを奪わないことを確認する。
    静的ファイル自体は非公開データを含まないため認証不要(T3-1参照)。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        config = Config(
            ai_edr_log_path=str(Path(self._tmp.name) / "missing-ai-edr.jsonl"),
            loki_protection_log_path=str(Path(self._tmp.name) / "missing-loki-protection.log"),
        )
        self.client = TestClient(build_app(config, TEST_TOKEN))

    def test_root_serves_index_html_without_auth(self):
        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertIn("Loki Watchtower", response.text)

    def test_events_route_requires_auth_alongside_static_mount(self):
        response = self.client.get("/events", headers=AUTH_HEADERS)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [])


if __name__ == "__main__":
    unittest.main()
