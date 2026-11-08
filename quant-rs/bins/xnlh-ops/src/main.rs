//! xnlh-ops: the two server commands every strategy needs.
//!
//! `notify` sends one Telegram message read from stdin; all Python alerts go through it, so the bot token
//! lives in one process only. `cancel-all` lists every open order and cancels them only with `--execute`.

use anyhow::Result;
use clap::{Parser, Subcommand};
use std::path::{Path, PathBuf};

#[derive(Parser, Debug)]
#[command(name = "xnlh-ops", about = "XNLH 服务器运维：发告警、紧急撤单")]
struct Cli {
    #[command(subcommand)]
    command: Commands,
}

#[derive(Subcommand, Debug)]
enum Commands {
    /// 从标准输入读一条消息发到 Telegram。Python 的告警都走这里
    Notify,
    /// 列出交易所上的全部挂单; 加 --execute 才真撤 (紧急清场用)
    CancelAll {
        /// 真的撤单 (不带则只列不撤)
        #[arg(long)]
        execute: bool,
    },
}

/// Fill unset variables from the first env file found; values already in the environment win.
fn load_dotenv_from(candidates: &[PathBuf]) {
    for path in candidates {
        let Ok(content) = std::fs::read_to_string(path) else {
            continue;
        };
        for line in content.lines() {
            let line = line.trim();
            if line.is_empty() || line.starts_with('#') {
                continue;
            }
            if let Some((key, value)) = line.split_once('=') {
                let key = key.trim();
                if std::env::var(key).is_err() {
                    std::env::set_var(key, value.trim().trim_matches('"').trim_matches('\''));
                }
            }
        }
        return;
    }
}

fn load_dotenv() {
    load_dotenv_from(&[
        Path::new("/opt/xnlh/.env").to_path_buf(),
        PathBuf::from(".env"),
        PathBuf::from("../.env"),
    ]);
}

async fn notify(text: &str) -> Result<()> {
    anyhow::ensure!(!text.trim().is_empty(), "notify: empty message");
    load_dotenv();
    let target = telegram::Target::from_env().ok_or_else(|| anyhow::anyhow!("notify: telegram not configured"))?;
    telegram::send(&reqwest::Client::new(), &target, text)
        .await
        .map_err(|message| anyhow::anyhow!("notify: not delivered: {message}"))
}

async fn cancel_all(execute: bool) -> Result<()> {
    load_dotenv();
    let client = hl_client::HlClient::from_env().await?;
    let orders = client.get_open_orders().await?;
    if orders.is_empty() {
        println!("[CancelAll] 交易所上无挂单");
        return Ok(());
    }
    println!("[CancelAll] 当前挂单 {} 笔:", orders.len());
    for o in &orders {
        println!(
            "  {:<8} oid={:<14} side={} px={:<10} sz={:<8} trigger={} cond={:<20} cloid={}",
            o.symbol.as_str(),
            o.oid,
            o.side,
            o.limit_px.as_f64(),
            o.quantity.as_f64(),
            o.is_trigger,
            o.trigger_condition.as_deref().unwrap_or("-"),
            o.cloid.as_deref().unwrap_or("(none)")
        );
    }
    if !execute {
        println!("[CancelAll] 只读模式 — 加 --execute 才真撤");
        return Ok(());
    }
    let (ok, failed) = client.cancel_all_orders().await?;
    println!("[CancelAll] 撤单完成: 成功 {} 失败 {}", ok, failed);
    anyhow::ensure!(failed == 0, "{} 笔撤单失败", failed);
    Ok(())
}

#[tokio::main]
async fn main() -> Result<()> {
    match Cli::parse().command {
        Commands::Notify => {
            let mut text = String::new();
            std::io::Read::read_to_string(&mut std::io::stdin(), &mut text)?;
            notify(&text).await
        }
        Commands::CancelAll { execute } => cancel_all(execute).await,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use clap::CommandFactory;

    #[test]
    fn the_command_line_is_well_formed() {
        Cli::command().debug_assert();
        assert!(matches!(Cli::try_parse_from(["xnlh-ops", "notify"]).unwrap().command, Commands::Notify));
        let parsed = Cli::try_parse_from(["xnlh-ops", "cancel-all"]).unwrap();
        assert!(matches!(parsed.command, Commands::CancelAll { execute: false }), "listing is the default");
        assert!(Cli::try_parse_from(["xnlh-ops", "heartbeat"]).is_err(), "retired commands are gone");
    }

    #[test]
    fn the_env_file_never_overrides_what_is_already_set() {
        let dir = std::env::temp_dir().join(format!("xnlh-ops-env-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let file = dir.join(".env");
        std::fs::write(&file, "# comment\nXNLH_OPS_TEST_A=\"from-file\"\nXNLH_OPS_TEST_B='file'\n").unwrap();
        std::env::set_var("XNLH_OPS_TEST_B", "already");
        load_dotenv_from(&[dir.join("missing"), file]);
        assert_eq!(std::env::var("XNLH_OPS_TEST_A").unwrap(), "from-file");
        assert_eq!(std::env::var("XNLH_OPS_TEST_B").unwrap(), "already");
        std::fs::remove_dir_all(dir).unwrap();
    }

    #[tokio::test]
    async fn an_empty_message_is_refused_before_any_network() {
        assert!(notify("  \n").await.is_err());
    }
}
