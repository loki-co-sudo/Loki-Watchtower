import tempfile
import unittest
from pathlib import Path
from unittest import mock

import httpx

from loki_watchtower.ai_edr_client import AiEdrClient, load_ai_edr_token


class LoadAiEdrTokenTest(unittest.TestCase):
    def test_reads_token_from_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "control_token"
            path.write_text("file-token\n", encoding="utf-8")

            self.assertEqual(load_ai_edr_token(path), "file-token")

    def test_missing_file_returns_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "does-not-exist"

            self.assertIsNone(load_ai_edr_token(path))

    def test_env_var_overrides_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "control_token"
            path.write_text("file-token", encoding="utf-8")

            with mock.patch.dict("os.environ", {"AI_EDR_CONTROL_API_TOKEN": "env-token"}):
                self.assertEqual(load_ai_edr_token(path), "env-token")


class AiEdrClientTest(unittest.TestCase):
    def _client_with_handler(self, handler, token="tok") -> AiEdrClient:
        http_client = httpx.Client(transport=httpx.MockTransport(handler))
        return AiEdrClient("http://127.0.0.1:8766", token, http_client=http_client)

    def test_available_reflects_token_presence(self):
        self.assertTrue(self._client_with_handler(lambda r: httpx.Response(200, json=[])).available)
        client = AiEdrClient("http://127.0.0.1:8766", None)
        self.assertFalse(client.available)

    def test_token_is_reloaded_after_ai_edr_restarts(self):
        def handler(request):
            ok = request.headers["Authorization"] == "Bearer new"
            return httpx.Response(200 if ok else 401, json=[])

        client = AiEdrClient("http://127.0.0.1:8766", "old", token_loader=lambda: "new",
                             http_client=httpx.Client(transport=httpx.MockTransport(handler)))
        self.assertEqual(client.get_pending(), [])

    def test_get_pending_returns_json_and_sends_bearer_token(self):
        seen = {}

        def handler(request: httpx.Request) -> httpx.Response:
            seen["path"] = request.url.path
            seen["auth"] = request.headers.get("authorization")
            return httpx.Response(200, json=[{"id": "abc", "action": {"action": "kill_process"}}])

        client = self._client_with_handler(handler, token="secret-token")
        result = client.get_pending()

        self.assertEqual(seen["path"], "/pending")
        self.assertEqual(seen["auth"], "Bearer secret-token")
        self.assertEqual(result, [{"id": "abc", "action": {"action": "kill_process"}}])

    def test_get_quarantine_hits_expected_path(self):
        seen = {}

        def handler(request: httpx.Request) -> httpx.Response:
            seen["path"] = request.url.path
            return httpx.Response(200, json=[])

        client = self._client_with_handler(handler)
        client.get_quarantine()

        self.assertEqual(seen["path"], "/sensor/quarantine")

    def test_http_error_status_raises(self):
        client = self._client_with_handler(lambda r: httpx.Response(401))

        with self.assertRaises(httpx.HTTPStatusError):
            client.get_pending()


if __name__ == "__main__":
    unittest.main()
