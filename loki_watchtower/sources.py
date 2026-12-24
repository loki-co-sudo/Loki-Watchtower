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


# ai-edrの記録には重要度が無いため、人が見るべきものにだけWatchtower側で付ける。
_AI_EDR_SEVERITY = {
    "pending_approval": "critical",
    "action_executed": "warning",
    "circuit_breaker_tripped": "critical",
    "sensor_unreachable": "warning",
    "llm_unavailable": "warning",
    "llm_output_invalid": "warning",
}
_HUGINN_SEVERITY = {
    "malicious": "critical", "suspicious": "critical", "needs_investigation": "warning", "benign": "info",
}


def _ai_edr_severity(record: dict) -> str | None:
    if record["event"] == "huginn_judgment":
        return _HUGINN_SEVERITY.get(record.get("verdict"), "warning")
    return _AI_EDR_SEVERITY.get(record["event"])


def is_routine(event: Event) -> bool:
    """正常時に絶え間なく出る記録か。既定の表示から外し、大事なイベントが流れないようにする。"""
    raw = event["raw"]
    kind = event["event_type"]
    if event["source"] == "ai-edr":
        return kind in ("snapshot_taken", "huginn_batch")
    if kind == "root_process_spawn":
        return event["severity"] == "info"
    if kind == "new_listen_port":
        # 外部から届かない待ち受けだけ。待ち受け先が分からないものは残す。
        details = raw.get("details")
        binds = details.get("bind_addrs") if isinstance(details, dict) else None
        return bool(binds) and all(str(b).startswith("127.") or b == "::1" for b in binds)
    return False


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
    return Event(ts=ts, source="ai-edr", event_type=event_type, severity=_ai_edr_severity(record), raw=record)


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


def parse_ts(ts: str) -> datetime:
    """異なるタイムゾーン表記のtsを、比較可能な単一の日時に変換する。"""
    dt = datetime.fromisoformat(ts)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _sort_key(event: Event) -> datetime:
    """イベントの並び替え用キー。パース失敗時は日時の最小値扱いにして
    例外で全体の処理を止めない(安全側)。
    """
    try:
        return parse_ts(event["ts"])
    except ValueError:
        return datetime.min.replace(tzinfo=timezone.utc)


def source_status(path: str | Path) -> str:
    """ログファイルの状態を`"ok"` / `"missing"` / `"unreadable"`で返す。

    `read_events()`はファイル欠如・権限エラーのどちらも空リストにして落ちないことを
    優先するが、それだけでは利用者から見て「イベントが無い」のか「読めていない」のか
    区別が付かない(Loki Protectionのログ`/var/log/loki-protection.log`が一般ユーザーから
    読めないケースが実機で確認されている。詳細はdocs/HANDOFF.md参照)。`missing`は
    ツール自体が未インストール/未起動の正常な状態だが、`unreadable`は権限設定を見直せば
    直る可能性がある状態のため、API/UIで区別して伝える(`api.py`の`GET /sources`)。
    """
    p = Path(path)
    if not p.exists():
        return "missing"
    try:
        p.open("rb").close()
    except PermissionError:
        return "unreadable"
    return "ok"


def read_events(path: str | Path, source: str) -> list[Event]:
    """指定ソースのログファイルを読み込み、Eventのリストとして返す(ts昇順)。
    ファイルが存在しない場合、または読み取り権限が無い場合は空リストを返す
    (ツールが未インストール/未起動でもWatchtower自体は落ちないようにするため。
    どちらの状態かを利用者に伝える必要がある場合は`source_status()`を使う)。
    """
    if source not in _PARSERS:
        raise ValueError(f"unknown source: {source!r} (expected one of {list(_PARSERS)})")
    parser = _PARSERS[source]
    if source_status(path) != "ok":
        return []
    events: list[Event] = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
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


def filter_events(
    events: list[Event],
    *,
    source: str | None = None,
    severity: str | None = None,
    since: str | None = None,
    q: str | None = None,
) -> list[Event]:
    """docs/ROADMAP.md Phase 2 T2-1。source/severity/since/qで絞り込む。
    `since`はISO8601文字列(タイムゾーン無しの場合UTC扱い)で、その時刻以降のイベントに絞る。
    `q`はevent_typeと元レコード(raw)全体に対する大小文字を無視した部分一致検索。
    各条件はAND結合。"""
    result = events
    if source is not None:
        result = [e for e in result if e["source"] == source]
    if severity is not None:
        result = [e for e in result if e["severity"] == severity]
    if since is not None:
        since_dt = parse_ts(since)
        result = [e for e in result if _sort_key(e) >= since_dt]
    if q is not None:
        needle = q.lower()
        result = [
            e
            for e in result
            if needle in e["event_type"].lower()
            or needle in json.dumps(e["raw"], ensure_ascii=False).lower()
        ]
    return result


def group_by_time_window(events: list[Event], window_seconds: float = 10.0) -> list[list[Event]]:
    """docs/ROADMAP.md Phase 2 T2-2。イベント列をts昇順に並べ直し、隣接イベント間の
    間隔がwindow_seconds以内のもの同士を同じグループにまとめる(3件以上が数珠つなぎに
    近い場合は推移的に同じグループに入る)。異ソースの組み合わせかどうかの判定は
    `is_cross_source_group`で別途行う(厳密な因果関係の断定はしない、ROADMAP Phase 0参照)。
    """
    if not events:
        return []
    sorted_events = sorted(events, key=_sort_key)
    groups: list[list[Event]] = [[sorted_events[0]]]
    for prev, curr in zip(sorted_events, sorted_events[1:]):
        gap = (_sort_key(curr) - _sort_key(prev)).total_seconds()
        if gap <= window_seconds:
            groups[-1].append(curr)
        else:
            groups.append([curr])
    return groups


def is_cross_source_group(group: list[Event]) -> bool:
    """グループ内に複数ソースのイベントが混在しているか(=相関の候補として見せる価値があるか)。"""
    return len({e["source"] for e in group}) > 1
