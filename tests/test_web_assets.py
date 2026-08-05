"""docs/ROADMAP.md Phase 3 T3-2: web/app.jsのポーリング間隔がテストで固定化されていること。

web/はビルド無しの素のJSで、npm test等のJSテストランナーは本プロジェクトに存在しない
(CLAUDE.md/README.md参照)。そのためJSを実行するのではなく、値がソースコード上で
意図せず変わっていないことをpytestからファイル内容の確認で検証する。
"""
import unittest
from pathlib import Path

WEB_DIR = Path(__file__).resolve().parent.parent / "web"


class PollIntervalTest(unittest.TestCase):
    def test_poll_interval_is_pinned_to_3_seconds(self):
        # ai-edrのGUIと同じ3秒間隔(README「技術スタック」参照)。
        # 変更する場合はROADMAP T3-2の判断ごと見直すこと。
        app_js = (WEB_DIR / "app.js").read_text(encoding="utf-8")
        self.assertIn("const POLL_INTERVAL_MS = 3000;", app_js)


if __name__ == "__main__":
    unittest.main()
