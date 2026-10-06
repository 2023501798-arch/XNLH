use crate::tslog::{ts_eprintln, ts_println};
use std::env;

#[derive(Clone)]
pub struct TelegramAlert {
    bot_token: String,
    chat_id: String,
    client: reqwest::Client,
}

impl TelegramAlert {
    pub fn from_env() -> Self {
        let bot_token = env::var("TELEGRAM_BOT_TOKEN").unwrap_or_default();
        let chat_id = env::var("TELEGRAM_CHAT_ID").unwrap_or_default();
        let client = reqwest::Client::builder()
            .timeout(std::time::Duration::from_secs(5))
            .build()
            .unwrap_or_default();
        Self {
            bot_token,
            chat_id,
            client,
        }
    }

    pub async fn send(&self, text: &str) {
        if self.bot_token.is_empty() || self.chat_id.is_empty() {
            return;
        }
        let url = format!("https://api.telegram.org/bot{}/sendMessage", self.bot_token);
        let payload = serde_json::json!({
            "chat_id": self.chat_id,
            "text": text,
            "parse_mode": "HTML"
        });
        match self.client.post(&url).json(&payload).send().await {
            Ok(resp) if resp.status().is_success() => {}
            Ok(resp) => {
                // 2026-09-21: Telegram 对非法 HTML 标签直接 400 丢消息 (静默丢给用户)。
                // 降级纯文本重发一次 (对齐 Python alert.py 的 Plaintext Fallback);
                // 仍失败则本地留痕 — 至少有据可查。
                let status = resp.status();
                let body = resp.text().await.unwrap_or_default();
                let head: String = body.chars().take(200).collect();
                ts_eprintln!("[Alert] Telegram HTML 发送失败 ({}): {}", status, head);
                let plain = serde_json::json!({ "chat_id": self.chat_id, "text": text });
                match self.client.post(&url).json(&plain).send().await {
                    Ok(r) if r.status().is_success() => {
                        ts_println!("[Alert] Telegram 已降级纯文本重发成功");
                    }
                    Ok(r) => ts_eprintln!("[Alert] Telegram 纯文本重发失败: {}", r.status()),
                    Err(e) => ts_eprintln!("[Alert] Telegram 纯文本重发异常: {}", e),
                }
            }
            Err(e) => ts_eprintln!("[Alert] Telegram send failed: {}", e),
        }
    }
}
