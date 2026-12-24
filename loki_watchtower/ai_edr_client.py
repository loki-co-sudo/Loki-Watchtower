"""ai-edrのcontrol_apiへの読み取り専用クライアント。docs/ROADMAP.md Phase 4 T4-2。

Watchtowerはai-edrの設定・状態を一切変更しない(docs/ROADMAP.md Phase 0の前提)。
ここでは`GET /pending`と`GET /sensor/quarantine`のみを呼び出し、結果をそのまま中継する。
承認/却下/復元等のPOSTエンドポイントは意図的に実装しない
(操作したい場合はai-edr本体のGUIを使う)。
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Callable

import httpx


def default_ai_edr_token_path() -> Path:
    state_home = os.environ.get("XDG_STATE_HOME")
    base = Path(state_home) if state_home else Path.home() / ".local" / "state"
    return base / "ai-edr" / "control_token"


def load_ai_edr_token(path: Path | None = None) -> str | None:
    """ai-edrのcontrol_apiトークンを読む。ai-edrが未セットアップ/未起動の場合はNoneを返し、
    呼び出し側でai-edr連携機能を無効化する(トークンが無いことでWatchtower自体は落とさない)。
    """
    env_token = os.environ.get("AI_EDR_CONTROL_API_TOKEN")
    if env_token:
        return env_token
    token_path = path or default_ai_edr_token_path()
    try:
        return token_path.read_text(encoding="utf-8").strip()
    except (FileNotFoundError, PermissionError):
        return None


class AiEdrClient:
    """`GET /pending` / `GET /sensor/quarantine`を読み取り専用で中継するクライアント。"""

    def __init__(
        self,
        base_url: str,
        token: str | None,
        *,
        http_client: httpx.Client | None = None,
        token_loader: Callable[[], str | None] | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._token = token
        self._token_loader = token_loader
        self._http_client = http_client or httpx.Client(timeout=3.0)

    @property
    def available(self) -> bool:
        """トークンが見つかっているか(=ai-edr連携機能を提供できるか)。"""
        if self._token is None and self._token_loader is not None:
            self._token = self._token_loader()
        return self._token is not None

    def _request(self, path: str) -> httpx.Response:
        return self._http_client.get(
            f"{self._base_url}{path}",
            headers={"Authorization": f"Bearer {self._token}"},
        )

    def _get(self, path: str) -> list[dict]:
        response = self._request(path)
        if response.status_code == 401 and self._token_loader is not None:
            # ai-edrは起動のたびにトークンを作り直す。Watchtowerを開いたままでも復帰できるよう読み直す。
            fresh = self._token_loader()
            if fresh is not None and fresh != self._token:
                self._token = fresh
                response = self._request(path)
        response.raise_for_status()
        return response.json()

    def get_pending(self) -> list[dict]:
        return self._get("/pending")

    def get_quarantine(self) -> list[dict]:
        return self._get("/sensor/quarantine")
