# Loki Watchtower

> **現在の状態: 実用ライン到達済み(Phase 1〜6)。** ログの読み込み・正規化(T1-1)、
> 一覧表示API(T1-2)、Web UI配信(T1-3)、フィルタ・検索(T2-1)、近接イベントの
> 相関表示(T2-2)、Bearerトークン認証(T3-1)、ai-edrの承認待ち/隔離状態の参照表示(T4-2)、
> ログソースが読めない場合の警告表示(T5-1)、CLIの自動テスト(T5-2)、
> **デスクトップアプリ化(T6-1、Tauri。`gui/`)** まで実装・確認済み。T3-3(systemd化)は
> オンデマンド起動の方針により見送り、T4-1(Loki Protectionの`event_export`取り込み)は
> Loki Protection側のフォーマット未確定によりブロック中(詳細はROADMAP参照)。
> Loki Protectionのログが読めない問題への対処法は下記「既知の制約」を参照
> (Loki Protection側に対応済みのopt-in設定あり)。

## これは何のためのツールか(パソコン操作に詳しくない方向けの説明)

**一言でいうと、複数の監視ツールのログを1つの画面にまとめて時系列で見せてくれる「まとめ台帳」です。**

このマシンには、[Loki Hearing (ai-edr)](../Loki-Hearing/ai-edr/)(AIによるプロセス監視)と
[Loki Protection](../Loki-Protection-for-Kali-Linux/)(ネットワーク境界防御)という
2つの自作セキュリティツールが動いています。それぞれ別々にログを記録しているため、
「あるインシデントの一部始終」を追おうとすると、2つの別々のログファイルを
手作業で見比べる必要があります。

Loki Watchtowerは、この2つのログを読み込んで**時系列順に1つの画面にまとめて表示**します。
何かを検知・遮断・実行する機能は一切持たず、**見るだけの読み取り専用ツール**です。

- **何をしてくれるの?**
  - ai-edrの監査ログ(`ai_edr_audit.log.jsonl`)とLoki Protectionのログ
    (`loki-protection.log`)を読み込み、共通の形式に変換します。
  - 2つを時系列でマージして一覧表示します(`loki-watchtower serve`を起動し、
    表示されたトークン付きURLをブラウザで開くだけの簡単な画面。3秒ごとに自動更新)。
  - ソース・重要度での絞り込みや、イベント種別・詳細のキーワード検索ができます。
  - 異なるツールのイベントが10秒以内など近接して発生している場合、目印(色付きの
    左ボーダー)で「近くで何か起きていたかもしれない」ことに気づけるようにします
    (厳密な因果関係の断定はしません)。
  - 「何が最初のきっかけだったか」をさかのぼって追いやすくなります。
  - どちらかのログファイルが存在しない場合(ツール未インストール等)は、そのソースを
    空として扱い、アプリ全体は落ちません。**読み取り権限が無い場合**(例: Loki Protection
    のログはroot書き込みのため一般ユーザーで読めないことがある。実機で実際に発生している)
    は、画面上部に警告バナーで対象パスとともに表示します。「イベントが無い」のか
    「見えていないだけ」なのかを区別できるようにするためです。
  - ai-edr本体のcontrol APIから「承認待ちのアクション」「隔離中のファイル」も参照できます
    (読み取りのみ。承認・却下・復元はai-edr本体のGUIで行ってください)。ai-edrが未起動、
    またはトークンが見つからない場合はその旨を表示するだけで、Watchtower自体は動き続けます。

- **なぜ必要なの?**
  - 実際に、ai-edrの誤検知やLoki Protectionの誤検知を調査する際、両方のログ・
    `systemctl`・`ps`を手作業で突き合わせる場面が何度もありました。この手間を減らすためです。

## 位置づけ: 他の2ツールとの関係

**Loki Watchtowerはどちらのツールの設定・状態も変更しません**(読み取り専用)。
Loki Protectionには元々この用途のために`event_export`という連携用の出力口が
用意されており(`docs/ROADMAP.md`のPhase 4で対応予定)、ai-edrの監査ログも
そのままJSON Linesとして読める形式になっています。

| ツール | 役割 |
|---|---|
| Loki Hearing (ai-edr) | ホスト内の検知・対応(のログを出す側) |
| Loki Protection | ネットワーク境界の検知・対応(のログを出す側) |
| **Loki Watchtower** | **両方のログを読み、横断して見せる(見るだけ)** |

## 技術スタック(方針)

- **バックエンド**: Python + FastAPI(ai-edrの`agent_controller/control_api.py`と同じ構成。
  ループバックbind + Bearerトークン認証)
- **認証**: `serve`起動のたびにランダムなトークンを生成し、`~/.local/state/loki-watchtower/
  control_token`(所有者のみ読み書き可)に書き出す。`GET /events`はこのトークンを要求する。
  ai-edrのGUI(Tauri)と違いWatchtowerのフロントエンドは素のブラウザJSでローカルファイルを
  直接読めないため、`serve`起動時にコンソールへ表示される`?token=...`付きURLをブラウザで
  開いてもらう方式(Jupyter Notebookの起動時トークンURLと同じ考え方)。開いた直後にJS側で
  URLからトークンを取り除き`sessionStorage`に保持する。`web/`配下の静的ファイル自体
  (index.html/app.js/style.css)は非公開データを含まないため認証不要。
- **フロントエンド**: ビルド無しの素のHTML/JS/CSS(`web/`)。ブラウザ(`loki-watchtower serve`
  経由でバックエンド自身が`StaticFiles`で配信)と、デスクトップアプリ(`gui/`、下記参照)の
  両方から同じファイルを使う(`window.__TAURI__`の有無で内部的に分岐する)。
- **デスクトップアプリ(`gui/`、T6-1)**: Tauri製。ai-edrの`gui/`と同じ「Rust側が
  ループバック限定APIへの薄い認証済みクライアントとして`#[tauri::command]`を実装する」
  設計を踏襲しているが、Watchtowerは常時稼働のデーモンではなく開いている間だけ動けば
  よいビューアという性質上、ai-edrのようなsystemdユーザーサービス化はせず、
  **アプリ自身がPythonバックエンドをサイドカー(子プロセス)として起動・終了まで
  管理する**(アイコンをダブルクリックするだけで完結する)。バックエンドは
  PyInstallerで単体バイナリにビルドし、Tauriのサイドカーとしてインストーラに
  同梱するため、エンドユーザーはPython/venvのセットアップ不要。
- **常駐方式**: オンデマンド起動(`loki-watchtower serve`またはデスクトップアプリの起動で
  都度起動)。常時起動する必要性は薄いと判断し、systemdユーザーサービス化(ROADMAP T3-3)は
  見送っている。

## セットアップ(現状でできること)

```bash
cd Loki-Watchtower
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[test]"        # APIテスト(TestClient)に必要なhttpx/pytestも入れる場合
python3 -m pytest tests/ -v     # sources.py / api.py の動作を確認できる

loki-watchtower serve
# => Loki Watchtower: 以下のURLをブラウザで開いてください(トークン付き)。
#      http://127.0.0.1:8768/?token=...
# 表示されたURLをそのままブラウザで開くと一覧が見られる。

# APIだけを叩く場合はトークンをAuthorizationヘッダーに付ける
TOKEN=$(cat ~/.local/state/loki-watchtower/control_token)
curl -H "Authorization: Bearer $TOKEN" \
  "http://127.0.0.1:8768/events?limit=50&source=ai-edr&q=snapshot"

# ai-edrの承認待ち/隔離状態(ai-edr未起動時は503)
curl -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8768/ai-edr/pending
curl -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8768/ai-edr/quarantine

# 各ログソースが読めているか(missing/ok/unreadable)
curl -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8768/sources
```

`GET /events`は`limit`(既定200)、`source`(`ai-edr`/`loki-protection`)、`severity`、
`since`(ISO8601)、`q`(キーワード)のクエリパラメータで絞り込める。`routine=false`を付けると、
正常時に絶え間なく出る記録(ai-edrのスナップショット取得、外部から届かない待ち受けポート、通常のroot
プロセス起動)を除く。画面は既定で除いており、「定期的な記録も表示」で全件を表示できる。ai-edrの記録には
重要度が無いため、承認待ち・実行した対応・Huginnの判定・センサーやAIの停止にだけWatchtower側で付ける。ループバックbind +
Bearerトークン認証(上記参照)。`GET /ai-edr/pending` / `GET /ai-edr/quarantine`は
ai-edr本体のcontrol_apiを読み取り専用で中継する(ai-edrのトークンは
`~/.local/state/ai-edr/control_token`から自動で読み込む。見つからない場合は503)。
`GET /sources`は各ログソースの状態(`ok`/`missing`/`unreadable`)を返す。

## デスクトップアプリとして使う(`gui/`)

ブラウザでURLを開く方式が面倒な場合、ダブルクリックで起動できるデスクトップアプリも
使えます。中身はブラウザ版と同じ`web/`のフロントエンドとPythonバックエンドで、
Tauriでネイティブウィンドウにまとめたものです。

```bash
# 1. Pythonバックエンドを単体バイナリにビルド(初回・更新時のみ)
python3 -m venv .venv && source .venv/bin/activate && pip install -e ".[test]" pyinstaller
./scripts/build-sidecar.sh

# 2. Tauriアプリの依存関係をインストール
cd gui && npm install

# 3a. 開発モードで起動して試す
npm run tauri dev

# 3b. または配布用インストーラ(.deb/.rpm/.AppImage)をビルド
npm run tauri build
# => gui/src-tauri/target/release/bundle/{deb,rpm,appimage}/ に生成される
# .debはアプリケーションランチャーにも登録される(sudo dpkg -i "Loki Watchtower_0.1.0_amd64.deb")
```

アプリを起動すると、バックエンド(`loki-watchtower serve`相当)が子プロセスとして
自動的に起動し、アプリを閉じると一緒に終了します(手動で`loki-watchtower serve`を
起動しておく必要はありません)。**ただし同時に両方(デスクトップアプリと手動の
`loki-watchtower serve`)を起動すると、どちらも同じポート(8768)を使おうとして
衝突するため、片方だけ使ってください。**

ブラウザ版のトークンURL方式(T3-1)と違い、デスクトップアプリはRust側が
`~/.local/state/loki-watchtower/control_token`を直接読んで認証するため、
URLをコピーする手間はありません。

## 既知の制約: Loki Protectionのログが読めない場合がある

`/var/log/loki-protection.log`はLoki Protection本体がroot権限で書き込むファイルで、
既定のパーミッション(`rw-------`、root所有)のままだと一般ユーザーで動かすWatchtowerからは
読めません。読めない間はWatchtower側の画面上部に警告バナー(T5-1)が表示されます
(`GET /sources`の`status: "unreadable"`)。

**Loki Protection側(別リポジトリ)に対応済みの解決策があります。** Loki Protectionの
`config.json`に`log_group_readable_group`(既定`null`、opt-in)を追加してあり、
グループ名を指定するとログファイルがそのグループから読み取り可能(`0640`)になります
(ローテーション時も維持される)。次の1回の実行で有効になります(要sudo):

```bash
sudo ./scripts/setup-log-access.sh        # 既定のグループは adm
```

設定ファイルだけを変えても有効になりません。Loki Protectionのサービスには`CAP_CHOWN`が無く、
既存のログには追記専用の属性(`chattr +a`)が付いているため、グループの変更が失敗します。
スクリプトは、権限を増やす代わりにサービスへ補助グループを追加し、今のログの権限を1回だけ直してから
再起動します。行う内容と戻し方はスクリプトの先頭にあります。
有効化後は警告バナーが消え、
Loki Protection側のイベントも一覧に表示されるようになります。

## 開発を始める人へ

1. `docs/ROADMAP.md` を確認する。Phase 1〜6のうち実装可能なタスクは完了済み
   (T3-3は見送り、T4-1はLoki Protection側の仕様待ちでブロック中)。追加改善や
   T4-1のフォローアップから着手する。
2. 開発ルールは `AGENTS.md` に従う(ループ開発・README更新必須・完了後は自動commit/push)。
3. 実装中の判断や引き継ぎ事項は `docs/HANDOFF.md` に随時追記する。
4. ai-edr(`~/projects/Loki-Hearing/ai-edr/agent_controller/control_api.py`と
   `gui/dist/`)のFastAPI+素のJSの実装パターンをそのまま参考にできる
   (ループバックbind、Bearerトークン認証、`overflow-x`のCSS事故に注意、等)。
