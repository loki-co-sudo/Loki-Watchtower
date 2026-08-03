"""FastAPIアプリ本体。docs/ROADMAP.md Phase 1 T1-2。

**現時点では未実装。** 実装時の方針:
- ai-edrの`agent_controller/control_api.py`と同じ設計(ループバックbind、
  Bearerトークン認証は T3-1 で追加)を踏襲する。
- `GET /events`: `sources.read_events()` で両ソースを読み、`sources.merge_events()`で
  マージして返す。クエリパラメータ(`limit`, `source`, `severity`, `since`, `q`)は
  T2-1で追加する。
- 読み取り専用(Phase 0の前提)。POST/PUT/DELETEエンドポイントは一切持たせない。
"""
from __future__ import annotations

from .config import Config


def build_app(config: Config):  # -> fastapi.FastAPI (T1-2で実装)
    """FastAPIアプリを構築する。T1-2で実装すること。"""
    raise NotImplementedError("T1-2で実装する(docs/ROADMAP.md参照)")
