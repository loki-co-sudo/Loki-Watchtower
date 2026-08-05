"""ログの読み込みと正規化。docs/ROADMAP.md Phase 1 T1-1。

ai-edrとLoki Protectionはログの形式(キー名)が異なるため、共通の`Event`形式へ
正規化してからマージする。

- ai-edr: `{"ts": "2026-08-03T16:31:52.384569+00:00", "event": "snapshot_taken", ...}`
- Loki Protection: `{"timestamp": "2026-07-14T23:37:50+09:00", "event_type": "test_notify",
  "severity": "critical", "details": {...}}`

タイムゾーンが異なる(ai-edrはUTC、Loki Protectionはローカル時刻のオフセット付き)ため、
時系列マージは**生のts文字列ではなく、パースした日時**で行う(`_sort_key`)。
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import TypedDict


class Event(TypedDict):
    ts: str
    source: str
    event_type: str
    severity: str | None
    raw: dict


def parse_ai_edr_line(line: str) -> Event | None:
    """ai-edrの監査ログ(JSON Lines)1行をEventへ正規化する。
    パース失敗・必須キー欠如の行はNoneを返す(呼び出し側で静かにスキップする想定。
    壊れた1行のせいで一覧表示全体が落ちるのを避けるため)。
    """
    line = line.strip()
    if not line:
        return None
    try:
        record = json.loads(line)
    except json.JSONDecodeError:
        return None
    ts = record.get("ts")
    event_type = record.get("event")
    if not ts or not event_type:
        return None
    return Event(ts=ts, source="ai-edr", event_type=event_type, severity=None, raw=record)


def parse_loki_protection_line(line: str) -> Event | None:
    """Loki Protectionのログ(JSON Lines)1行をEventへ正規化する。"""
    line = line.strip()
    if not line:
        return None
    try:
        record = json.loads(line)
    except json.JSONDecodeError:
        return None
    ts = record.get("timestamp")
    event_type = record.get("event_type")
    if not ts or not event_type:
        return None
    return Event(
        ts=ts,
        source="loki-protection",
        event_type=event_type,
        severity=record.get("severity"),
        raw=record,
    )


_PARSERS = {
    "ai-edr": parse_ai_edr_line,
    "loki-protection": parse_loki_protection_line,
}


def _sort_key(event: Event) -> datetime:
    """異なるタイムゾーン表記のtsを、比較可能な単一の日時に変換する。
    パース失敗時は日時の最小値扱いにして例外で全体の処理を止めない(安全側)。
    """
    try:
        dt = datetime.fromisoformat(event["ts"])
    except ValueError:
        return datetime.min.replace(tzinfo=timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def read_events(path: str | Path, source: str) -> list[Event]:
    """指定ソースのログファイルを読み込み、Eventのリストとして返す(ts昇順)。
    ファイルが存在しない場合、または読み取り権限が無い場合は空リストを返す
    (ツールが未インストール/未起動でもWatchtower自体は落ちないようにするため。
    Loki Protectionのログ`/var/log/loki-protection.log`はroot書き込みのため、
    一般ユーザーで実行すると権限が無いケースが実機で確認されている)。
    """
    if source not in _PARSERS:
        raise ValueError(f"unknown source: {source!r} (expected one of {list(_PARSERS)})")
    parser = _PARSERS[source]
    p = Path(path)
    if not p.exists():
        return []
    try:
        text = p.read_text(encoding="utf-8")
    except PermissionError:
        return []
    events: list[Event] = []
    for line in text.splitlines():
        event = parser(line)
        if event is not None:
            events.append(event)
    events.sort(key=_sort_key)
    return events


def merge_events(*event_lists: list[Event]) -> list[Event]:
    """複数ソースのEventリストをts昇順でマージする。"""
    merged: list[Event] = []
    for events in event_lists:
        merged.extend(events)
    merged.sort(key=_sort_key)
    return merged
