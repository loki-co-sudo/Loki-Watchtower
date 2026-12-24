"""FastAPIアプリ本体。docs/ROADMAP.md Phase 1 T1-2/T1-3、Phase 2 T2-1/T2-2、
Phase 3 T3-1、Phase 4 T4-2。

ai-edrの`agent_controller/control_api.py`と同じ設計方針(ループバックbind + Bearerトークン認証)を
踏襲する。読み取り専用(Phase 0の前提)。POST/PUT/DELETEエンドポイントは一切持たせない。
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Literal

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.staticfiles import StaticFiles

from .ai_edr_client import AiEdrClient, load_ai_edr_token
from .config import Config
from .sources import (
    filter_events,
    group_by_time_window,
    is_cross_source_group,
    is_routine,
    merge_events,
    read_events,
    source_status,
)


def _resolve_web_dir() -> Path:
    """`web/`の場所を解決する。

    通常はリポジトリ直下の`web/`(このファイルの2階層上)。ブラウザからは
    FastAPI自身が静的配信する(下記のStaticFilesマウント)。

    PyInstallerで単体バイナリに凍結されている場合(デスクトップアプリ`gui/`の
    サイドカーとして動く場合。`scripts/build-sidecar.sh`参照)は、ソースツリーの
    相対パスが存在しないため、PyInstallerが展開する一時ディレクトリ(`sys._MEIPASS`)
    配下の`web/`を見る(`--add-data`で同梱、ビルドスクリプト参照)。
    """
    if hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / "web"  # type: ignore[attr-defined]
    return Path(__file__).resolve().parent.parent / "web"


WEB_DIR = _resolve_web_dir()

# 異ソースイベントを相関候補として見せる時間窓(秒)。docs/ROADMAP.md Phase 2 T2-2。
CORRELATION_WINDOW_SECONDS = 10.0


def build_app(config: Config, token: str, ai_edr_client: AiEdrClient | None = None) -> FastAPI:
    def require_auth(authorization: str | None = Header(default=None)) -> None:
        if authorization != f"Bearer {token}":
            raise HTTPException(status_code=401, detail="unauthorized")

    client = ai_edr_client or AiEdrClient(config.ai_edr_control_api_url, load_ai_edr_token(), token_loader=load_ai_edr_token)

    app = FastAPI(title="Loki Watchtower")

    @app.get("/events", dependencies=[Depends(require_auth)])
    def get_events(
        limit: int = Query(default=200, gt=0),
        source: Literal["ai-edr", "loki-protection"] | None = None,
        severity: str | None = None,
        since: str | None = None,
        q: str | None = None,
        routine: bool = True,
    ) -> list[dict]:
        """両ソースをマージし、フィルタを適用した上で直近`limit`件をts降順(新しい順)で返す。
        各イベントには、直近の異ソースイベントと時間的に近い(既定10秒以内)場合に
        `correlated: true`が付与される(厳密な因果関係の断定ではなく、目視で追いやすくする
        ための目印。docs/ROADMAP.md Phase 2 T2-2)。
        `routine=false`で、正常時に絶え間なく出る記録(`sources.is_routine`)を除く。
        """
        ai_edr_events = read_events(config.ai_edr_log_path, "ai-edr")
        loki_events = read_events(config.loki_protection_log_path, "loki-protection")
        merged = merge_events(ai_edr_events, loki_events)  # ts昇順

        correlated_ids = {
            id(event)
            for group in group_by_time_window(merged, CORRELATION_WINDOW_SECONDS)
            if is_cross_source_group(group)
            for event in group
        }

        try:
            filtered = filter_events(merged, source=source, severity=severity, since=since, q=q)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=f"invalid 'since': {e}") from e

        if not routine:
            filtered = [event for event in filtered if not is_routine(event)]
        recent = filtered[-limit:]
        recent.reverse()  # ts降順(新しいものが先頭)
        return [{**event, "correlated": id(event) in correlated_ids} for event in recent]

    @app.get("/sources", dependencies=[Depends(require_auth)])
    def get_sources() -> dict[str, dict]:
        """各ログソースの状態(`ok`/`missing`/`unreadable`)をそのまま返す。
        `GET /events`はunreadableな場合も黙って空リストにするため、そのソースが
        「イベントが無い」のか「読めていない」のかをフロントエンドが見分けるために使う
        (docs/HANDOFF.mdの実機確認事項を参照)。"""
        return {
            "ai-edr": {
                "path": str(config.ai_edr_log_path),
                "status": source_status(config.ai_edr_log_path),
            },
            "loki-protection": {
                "path": str(config.loki_protection_log_path),
                "status": source_status(config.loki_protection_log_path),
            },
        }

    def _proxy_ai_edr(call) -> list[dict]:
        if not client.available:
            raise HTTPException(
                status_code=503,
                detail="ai-edr control APIのトークンが見つかりません(未起動または未セットアップ)",
            )
        try:
            return call()
        except httpx.HTTPError as e:
            raise HTTPException(
                status_code=502, detail=f"ai-edr control APIとの通信に失敗しました: {e}"
            ) from e

    @app.get("/ai-edr/pending", dependencies=[Depends(require_auth)])
    def get_ai_edr_pending() -> list[dict]:
        """ai-edrのcontrol_apiのGET /pendingをそのまま中継する(読み取りのみ)。"""
        return _proxy_ai_edr(client.get_pending)

    @app.get("/ai-edr/quarantine", dependencies=[Depends(require_auth)])
    def get_ai_edr_quarantine() -> list[dict]:
        """ai-edrのcontrol_apiのGET /sensor/quarantineをそのまま中継する(読み取りのみ)。"""
        return _proxy_ai_edr(client.get_quarantine)

    # /eventsより後にmountすること(StaticFilesは"/"配下を丸ごと引き受けるcatch-allのため、
    # 先に定義しておかないと/eventsまで静的ファイル探索に奪われてしまう)。web/自体は
    # 非公開データを含まないため認証不要(T3-1のトークンは/eventsのみを保護する)。
    if WEB_DIR.is_dir():
        app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")

    return app
