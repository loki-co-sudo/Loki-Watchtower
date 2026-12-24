import json
import tempfile
import unittest
from pathlib import Path

from loki_watchtower import sources
from loki_watchtower.sources import (
    filter_events,
    group_by_time_window,
    is_cross_source_group,
    merge_events,
    parse_ai_edr_line,
    parse_loki_protection_line,
    read_events,
    source_status,
)

# 実際のai-edr監査ログ・Loki Protectionログから採ったサンプル行(2026-08-04時点)。
AI_EDR_SAMPLE_LINE = (
    '{"ts": "2026-08-03T16:31:52.384569+00:00", "event": "snapshot_taken", '
    '"snapshot_id": "2026-08-03T16:31:51.473837012+00:00-8529715a", "process_count": 425}'
)
LOKI_PROTECTION_SAMPLE_LINE = (
    '{"timestamp": "2026-07-14T23:37:50+09:00", "event_type": "test_notify", '
    '"severity": "critical", "details": {"title": "Loki Protection テスト通知", '
    '"message": "この通知が表示されれば、デスクトップ通知は正常に動作しています。"}}'
)


class ParseAiEdrLineTest(unittest.TestCase):
    def test_parses_real_sample_line(self):
        event = parse_ai_edr_line(AI_EDR_SAMPLE_LINE)
        self.assertIsNotNone(event)
        self.assertEqual(event["source"], "ai-edr")
        self.assertEqual(event["event_type"], "snapshot_taken")
        self.assertEqual(event["ts"], "2026-08-03T16:31:52.384569+00:00")
        self.assertIsNone(event["severity"])
        self.assertEqual(event["raw"]["process_count"], 425)

    def test_blank_line_returns_none(self):
        self.assertIsNone(parse_ai_edr_line("   "))

    def test_malformed_json_returns_none(self):
        self.assertIsNone(parse_ai_edr_line("{not valid json"))

    def test_missing_required_key_returns_none(self):
        self.assertIsNone(parse_ai_edr_line('{"event": "snapshot_taken"}'))  # tsが無い


class ParseLokiProtectionLineTest(unittest.TestCase):
    def test_parses_real_sample_line(self):
        event = parse_loki_protection_line(LOKI_PROTECTION_SAMPLE_LINE)
        self.assertIsNotNone(event)
        self.assertEqual(event["source"], "loki-protection")
        self.assertEqual(event["event_type"], "test_notify")
        self.assertEqual(event["severity"], "critical")
        self.assertEqual(event["raw"]["details"]["title"], "Loki Protection テスト通知")

    def test_malformed_json_returns_none(self):
        self.assertIsNone(parse_loki_protection_line("{not valid json"))


class ReadEventsTest(unittest.TestCase):
    def test_missing_file_returns_empty_list(self):
        events = read_events("/tmp/this-log-should-not-exist-loki-watchtower.jsonl", "ai-edr")
        self.assertEqual(events, [])

    def test_reads_and_sorts_real_format_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "audit.jsonl"
            # 意図的に時系列を逆順で書き込み、ts昇順に並び替わることを確認する。
            path.write_text(
                '{"ts": "2026-08-03T16:31:53.000000+00:00", "event": "b"}\n'
                '{"ts": "2026-08-03T16:31:52.000000+00:00", "event": "a"}\n'
            )
            events = read_events(path, "ai-edr")
            self.assertEqual([e["event_type"] for e in events], ["a", "b"])

    def test_unknown_source_raises(self):
        with self.assertRaises(ValueError):
            read_events("/tmp/does-not-matter.jsonl", "not-a-real-source")

    def test_unreadable_file_returns_empty_list(self):
        # 実機で確認された事象: /var/log/loki-protection.log はroot書き込みのため、
        # 一般ユーザーで実行すると権限エラーになりうる。ファイル欠如と同様に
        # 空リストで扱い、Watchtower全体が落ちないようにする。
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "unreadable.jsonl"
            path.write_text('{"ts": "2026-08-03T16:00:00+00:00", "event": "a"}\n')
            path.chmod(0o000)
            try:
                events = read_events(path, "ai-edr")
            finally:
                path.chmod(0o600)  # TemporaryDirectoryのクリーンアップのために戻す
            self.assertEqual(events, [])


class SourceStatusTest(unittest.TestCase):
    def test_missing_file_is_missing(self):
        status = source_status("/tmp/this-log-should-not-exist-loki-watchtower.jsonl")
        self.assertEqual(status, "missing")

    def test_readable_file_is_ok(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "audit.jsonl"
            path.write_text('{"ts": "2026-08-03T16:00:00+00:00", "event": "a"}\n')

            self.assertEqual(source_status(path), "ok")

    def test_unreadable_file_is_unreadable(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "unreadable.jsonl"
            path.write_text('{"ts": "2026-08-03T16:00:00+00:00", "event": "a"}\n')
            path.chmod(0o000)
            try:
                status = source_status(path)
            finally:
                path.chmod(0o600)
            self.assertEqual(status, "unreadable")


class MergeEventsTest(unittest.TestCase):
    def test_merges_across_timezones_in_chronological_order(self):
        # ai-edr(UTC)とLoki Protection(JST, UTC+9)を混ぜた場合に、
        # 生のts文字列の辞書順ではなく実際の時刻順でマージされることを確認する。
        # 2026-08-03T16:00:00+00:00 == 2026-08-04T01:00:00+09:00 (同時刻)
        ai_edr_events = [
            parse_ai_edr_line('{"ts": "2026-08-03T16:00:01+00:00", "event": "after"}')
        ]
        loki_events = [
            parse_loki_protection_line(
                '{"timestamp": "2026-08-04T01:00:00+09:00", "event_type": "before", "severity": "info", "details": {}}'
            )
        ]
        merged = merge_events(ai_edr_events, loki_events)
        self.assertEqual([e["event_type"] for e in merged], ["before", "after"])


class FilterEventsTest(unittest.TestCase):
    def setUp(self):
        self.ai_edr_a = parse_ai_edr_line(
            '{"ts": "2026-08-03T16:00:00+00:00", "event": "snapshot_taken", "process_count": 5}'
        )
        self.ai_edr_b = parse_ai_edr_line(
            '{"ts": "2026-08-03T16:05:00+00:00", "event": "action_executed", "action": "quarantine"}'
        )
        self.loki_critical = parse_loki_protection_line(
            '{"timestamp": "2026-08-03T16:02:00+00:00", "event_type": "block", '
            '"severity": "critical", "details": {"ip": "1.2.3.4"}}'
        )
        self.loki_info = parse_loki_protection_line(
            '{"timestamp": "2026-08-03T16:10:00+00:00", "event_type": "test_notify", '
            '"severity": "info", "details": {}}'
        )
        self.events = [self.ai_edr_a, self.ai_edr_b, self.loki_critical, self.loki_info]

    def test_filter_by_source(self):
        result = filter_events(self.events, source="loki-protection")
        self.assertEqual(result, [self.loki_critical, self.loki_info])

    def test_filter_by_severity(self):
        result = filter_events(self.events, severity="critical")
        self.assertEqual(result, [self.loki_critical])

    def test_filter_by_since(self):
        result = filter_events(self.events, since="2026-08-03T16:04:00+00:00")
        self.assertEqual(result, [self.ai_edr_b, self.loki_info])

    def test_filter_by_keyword_matches_event_type(self):
        result = filter_events(self.events, q="SNAPSHOT")  # 大小文字を無視
        self.assertEqual(result, [self.ai_edr_a])

    def test_filter_by_keyword_matches_raw_payload(self):
        result = filter_events(self.events, q="1.2.3.4")
        self.assertEqual(result, [self.loki_critical])

    def test_filters_combine_with_and(self):
        result = filter_events(self.events, source="ai-edr", q="quarantine")
        self.assertEqual(result, [self.ai_edr_b])


class GroupByTimeWindowTest(unittest.TestCase):
    def test_empty_list_returns_empty(self):
        self.assertEqual(group_by_time_window([]), [])

    def test_close_events_from_different_sources_are_grouped(self):
        ai_edr = parse_ai_edr_line('{"ts": "2026-08-03T16:00:00+00:00", "event": "snapshot_taken"}')
        loki = parse_loki_protection_line(
            '{"timestamp": "2026-08-03T16:00:05+00:00", "event_type": "block", '
            '"severity": "critical", "details": {}}'
        )
        groups = group_by_time_window([loki, ai_edr], window_seconds=10)
        self.assertEqual(len(groups), 1)
        self.assertEqual(len(groups[0]), 2)
        self.assertTrue(is_cross_source_group(groups[0]))

    def test_events_far_apart_form_separate_groups(self):
        first = parse_ai_edr_line('{"ts": "2026-08-03T16:00:00+00:00", "event": "a"}')
        second = parse_ai_edr_line('{"ts": "2026-08-03T16:05:00+00:00", "event": "b"}')
        groups = group_by_time_window([first, second], window_seconds=10)
        self.assertEqual(groups, [[first], [second]])

    def test_transitive_chain_within_window(self):
        # 各イベント間は7秒(<=10秒)だが、最初と最後は14秒離れている。
        # それでも数珠つなぎで同じグループになる。
        e1 = parse_ai_edr_line('{"ts": "2026-08-03T16:00:00+00:00", "event": "a"}')
        e2 = parse_ai_edr_line('{"ts": "2026-08-03T16:00:07+00:00", "event": "b"}')
        e3 = parse_ai_edr_line('{"ts": "2026-08-03T16:00:14+00:00", "event": "c"}')
        groups = group_by_time_window([e1, e2, e3], window_seconds=10)
        self.assertEqual(groups, [[e1, e2, e3]])

    def test_is_cross_source_group_false_for_single_source(self):
        e1 = parse_ai_edr_line('{"ts": "2026-08-03T16:00:00+00:00", "event": "a"}')
        e2 = parse_ai_edr_line('{"ts": "2026-08-03T16:00:01+00:00", "event": "b"}')
        self.assertFalse(is_cross_source_group([e1, e2]))


class AiEdrSeverityTest(unittest.TestCase):
    def test_records_a_person_should_see_get_a_severity(self):
        def severity(**record):
            return sources.parse_ai_edr_line(json.dumps({"ts": "2026-12-25T00:00:00+00:00", **record}))["severity"]

        self.assertIsNone(severity(event="snapshot_taken"))
        self.assertEqual(severity(event="llm_unavailable"), "warning")
        self.assertEqual(severity(event="pending_approval"), "critical")
        self.assertEqual(severity(event="huginn_judgment", verdict="malicious"), "critical")
        self.assertEqual(severity(event="huginn_judgment", verdict="benign"), "info")
        self.assertEqual(severity(event="huginn_judgment"), "warning")


if __name__ == "__main__":
    unittest.main()
