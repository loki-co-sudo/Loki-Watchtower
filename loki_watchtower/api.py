"""FastAPIアプリ本体。docs/ROADMAP.md Phase 1 T1-2/T1-3。

ai-edrの`agent_controller/control_api.py`と同じ設計方針(ループバックbind)を踏襲する。
Bearerトークン認証はT3-1で追加する(現時点では未認証)。

読み取り専用(Phase 0の前提)。POST/PUT/DELETEエンドポイントは一切持たせない。
"""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Query
from fastapi.staticfiles import StaticFiles

from .config import Config
from .sources import Event, merge_events, read_events

# リポジトリ直下の web/ (このファイルの2階層上)。ai-edrのgui/distと違いTauri化しない
# 方針(README「技術スタック」参照)のため、FastAPI自身がここを静的配信する。
WEB_DIR = Path(__file__).resolve().parent.parent / "web"


def build_app(config: Config) -> FastAPI:
    app = FastAPI(title="Loki Watchtower")

    @app.get("/events")
    def get_events(limit: int = Query(default=200, gt=0)) -> list[Event]:
        """両ソースをマージし、直近`limit`件をts降順(新しい順)で返す。"""
        ai_edr_events = read_events(config.ai_edr_log_path, "ai-edr")
        loki_events = read_events(config.loki_protection_log_path, "loki-protection")
        merged = merge_events(ai_edr_events, loki_events)  # ts昇順
        recent = merged[-limit:]
        recent.reverse()  # ts降順(新しいものが先頭)
        return recent

    # /eventsより後にmountすること(StaticFilesは"/"配下を丸ごと引き受けるcatch-allのため、
    # 先に定義しておかないと/eventsまで静的ファイル探索に奪われてしまう)。
    if WEB_DIR.is_dir():
        app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")

    return app
