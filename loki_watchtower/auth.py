"""Bearerトークンの生成・永続化。docs/ROADMAP.md Phase 3 T3-1。

ai-edrの`agent_controller/control_token.py`と同じ方式(ユーザー専有の状態ディレクトリに
ランダムトークンを書き出し、`Authorization: Bearer`で検証)を踏襲する。ループバックbindだけでは
同一ホストの他ユーザー/他プロセスからの閲覧を防げないため(ai-edrのcontrol_apiで
既に踏まえられている問題と同じ)。

ai-edrのGUI(Tauri)と違い、Watchtowerのフロントエンドは素のブラウザJSでローカルファイルを
直接読めない。そのため`serve`起動時に「トークン付きURL」をコンソールに表示し、
ブラウザがそのURLを開いた際に`?token=...`から読み取ってもらう
(Jupyter Notebookの`--NotebookApp.token`と同じ考え方)。`GET /events`だけがこのトークンを
要求し、`web/`配下の静的ファイル自体(index.html/app.js/style.css)は非公開データを
含まないため認証不要にしている。
"""
from __future__ import annotations

import os
import secrets
from pathlib import Path


def default_token_path() -> Path:
    state_home = os.environ.get("XDG_STATE_HOME")
    base = Path(state_home) if state_home else Path.home() / ".local" / "state"
    return base / "loki-watchtower" / "control_token"


def generate_and_write_token(path: Path | None = None) -> str:
    """新しいトークンを生成し、所有者のみ読み書きできるパーミッションでファイルに書く。
    起動のたびに新しいトークンを発行する(サーバー再起動をまたいだ使い回しはしない)。
    """
    token_path = path or default_token_path()
    token_path.parent.mkdir(parents=True, exist_ok=True)
    token = secrets.token_hex(32)
    token_path.write_text(token, encoding="utf-8")
    os.chmod(token_path, 0o600)
    return token
