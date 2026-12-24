//! Loki Watchtower GUI(Tauri)。バックエンド(`loki-watchtower serve`相当)をサイドカーとして
//! 子プロセス起動し、ai-edrのGUI(`~/projects/Loki-Hearing/ai-edr/gui/src-tauri/src/main.rs`)と
//! 同じパターンで、ループバック限定のAPIへの薄い認証済みクライアントとして
//! `#[tauri::command]`を実装する。
//!
//! ai-edrと違い、バックエンドはsystemdサービスではなくアプリ自身が子プロセスとして
//! 起動・終了を管理する(Watchtowerは常時稼働のデーモンではなく、開いている間だけ
//! 動けばよいビューアのため。README「技術スタック」参照)。トークンファイルがまだ
//! 書き出されていない/バックエンドがまだ起動しきっていない間は各コマンドがエラーを
//! 返すが、フロントエンド(`web/app.js`)は3秒間隔でポーリングする作りのため
//! 自然に復帰する(明示的な起動待機は行わない)。

use serde::Serialize;
use serde_json::Value;
use std::path::PathBuf;
use std::sync::Mutex;
use tauri::Manager;
use tauri_plugin_shell::process::CommandChild;
use tauri_plugin_shell::ShellExt;

/// fetch()のResponseに寄せた形。web/app.jsのapiGet()はTauri/ブラウザどちらの経路でも
/// { ok, status, json() } という同じインターフェースで扱うため、HTTPステータスコードを
/// (2xx以外も含めて)JS側にそのまま渡す。バックエンド未起動等の接続不可時のみErr(String)。
#[derive(Serialize)]
struct ApiResponse {
    status: u16,
    body: Value,
}

/// loki_watchtower/config.py の Config.port の既定値と一致させる。
const PORT: u16 = 8768;

struct SidecarState(Mutex<Option<CommandChild>>);

/// loki_watchtower/auth.py の default_token_path() と対になるパス解決。
fn control_token_path() -> PathBuf {
    let base = std::env::var("XDG_STATE_HOME").unwrap_or_else(|_| {
        let home = std::env::var("HOME").unwrap_or_else(|_| ".".to_string());
        format!("{home}/.local/state")
    });
    PathBuf::from(base).join("loki-watchtower").join("control_token")
}

fn read_token() -> Result<String, String> {
    let path = control_token_path();
    std::fs::read_to_string(&path)
        .map(|s| s.trim().to_string())
        .map_err(|e| format!("バックエンドを起動しています… ({path:?}: {e})"))
}

fn base_url() -> String {
    format!("http://127.0.0.1:{PORT}")
}

/// バックエンドへのGETの共通処理。HTTPステータスコードはJS側にそのまま返し
/// (web/app.jsのapiGet()がfetch()のResponseと同じ`{ ok, status, json() }`として扱う)、
/// トークンファイル未検出やネットワーク接続不可等、そもそも応答が得られない場合のみ
/// Err(String)にする。
async fn call_json(path: &str, query: &[(&str, String)]) -> Result<ApiResponse, String> {
    let token = read_token()?;
    let client = reqwest::Client::new();
    let resp = client
        .get(format!("{}{}", base_url(), path))
        .query(query)
        .bearer_auth(&token)
        .send()
        .await
        .map_err(|e| format!("バックエンドに接続できません: {e}"))?;
    let status = resp.status().as_u16();
    let body: Value = resp.json().await.map_err(|e| e.to_string())?;
    Ok(ApiResponse { status, body })
}

#[tauri::command]
async fn get_events(
    limit: Option<u32>,
    source: Option<String>,
    severity: Option<String>,
    since: Option<String>,
    q: Option<String>,
    routine: Option<bool>,
) -> Result<ApiResponse, String> {
    let mut query: Vec<(&str, String)> = vec![];
    if let Some(v) = limit {
        query.push(("limit", v.to_string()));
    }
    if let Some(v) = source {
        query.push(("source", v));
    }
    if let Some(v) = severity {
        query.push(("severity", v));
    }
    if let Some(v) = since {
        query.push(("since", v));
    }
    if let Some(v) = q {
        query.push(("q", v));
    }
    if let Some(v) = routine {
        query.push(("routine", v.to_string()));
    }
    call_json("/events", &query).await
}

#[tauri::command]
async fn get_sources() -> Result<ApiResponse, String> {
    call_json("/sources", &[]).await
}

#[tauri::command]
async fn get_ai_edr_pending() -> Result<ApiResponse, String> {
    call_json("/ai-edr/pending", &[]).await
}

#[tauri::command]
async fn get_ai_edr_quarantine() -> Result<ApiResponse, String> {
    call_json("/ai-edr/quarantine", &[]).await
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .manage(SidecarState(Mutex::new(None)))
        .setup(|app| {
            // サイドカーの起動に失敗してもアプリ自体はクラッシュさせない
            // (ウィンドウは開き、各コマンドがエラーを返してフロントエンドが
            // 「接続できません」を表示する形で気づける)。
            let shell = app.shell();
            match shell.sidecar("loki-watchtower-server") {
                Ok(cmd) => match cmd.spawn() {
                    Ok((_rx, child)) => {
                        *app.state::<SidecarState>().0.lock().unwrap() = Some(child);
                    }
                    Err(e) => {
                        eprintln!("[loki-watchtower-gui] バックエンドの起動に失敗しました: {e}");
                    }
                },
                Err(e) => {
                    eprintln!("[loki-watchtower-gui] サイドカーの設定に失敗しました: {e}");
                }
            }
            Ok(())
        })
        .on_window_event(|window, event| {
            // ウィンドウを閉じたらサイドカー(バックエンド)も終了する
            // (Watchtowerはアプリを開いている間だけ動けばよいビューアのため)。
            if let tauri::WindowEvent::CloseRequested { .. } = event {
                if let Some(child) = window.state::<SidecarState>().0.lock().unwrap().take() {
                    let pid = child.pid();
                    // PyInstallerのonefileバイナリは起動時に実体(Python/uvicorn)を子プロセスとして
                    // forkし、ブートローダー自身は後片付け用に残る(Linux onefileの仕様)。
                    // 直接の子(ブートローダー)をkillするだけでは実体が孤児化して残ってしまう
                    // ことを実機で確認したため、子孫プロセスも含めて先に終了させる。
                    let _ = std::process::Command::new("pkill")
                        .args(["-9", "-P", &pid.to_string()])
                        .status();
                    let _ = child.kill();
                }
            }
        })
        .invoke_handler(tauri::generate_handler![
            get_events,
            get_sources,
            get_ai_edr_pending,
            get_ai_edr_quarantine
        ])
        .run(tauri::generate_context!())
        .expect("error while running loki-watchtower gui");
}
