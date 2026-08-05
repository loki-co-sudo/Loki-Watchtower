import tempfile
import unittest
from pathlib import Path

from loki_watchtower.sources import (
    merge_events,
    parse_ai_edr_line,
    parse_loki_protection_line,
    read_events,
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


if __name__ == "__main__":
    unittest.main()
