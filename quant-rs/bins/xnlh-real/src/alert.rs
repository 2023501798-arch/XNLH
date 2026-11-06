use crate::tslog::{ts_eprintln, ts_println};
use std::env;

/// The request URL holds the bot token, so an error must lose its URL before it is logged.
fn send_error_text(error: reqwest::Error) -> String {
    error.without_url().to_string()
}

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

    /// T-OPS-37: 异步非阻塞发送告警 — 在独立 tokio 任务中后台执行 HTTP 请求，
    /// 彻底消除 Telegram API 偶发超时 (5~10s) 阻塞风控与交易主循环的风险。
    pub async fn send(&self, text: &str) {
        if self.bot_token.is_empty() || self.chat_id.is_empty() {
            return;
        }
        let this = self.clone();
        let content = text.to_string();
        tokio::spawn(async move {
            this.send_internal(&content).await;
        });
    }

    async fn send_internal(&self, text: &str) {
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
                    Err(e) => {
                        ts_eprintln!("[Alert] Telegram 纯文本重发异常: {}", send_error_text(e))
                    }
                }
            }
            // The URL holds the bot token, so it must never reach a log.
            Err(e) => ts_eprintln!("[Alert] Telegram send failed: {}", send_error_text(e)),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[tokio::test]
    async fn logged_send_errors_do_not_carry_the_token() {
        let error = reqwest::Client::builder()
            .no_proxy()
            .build()
            .unwrap()
            .post("http://127.0.0.1:1/botSECRET123/sendMessage")
            .send()
            .await
            .unwrap_err();
        assert!(format!("{error}").contains("SECRET123"), "this is the leak");
        assert!(!send_error_text(error).contains("SECRET123"));
    }

    #[tokio::test]
    async fn test_tops37_send_returns_immediately_without_blocking() {
        let alert = TelegramAlert {
            bot_token: "test_token".to_string(),
            chat_id: "test_chat".to_string(),
            client: reqwest::Client::new(),
        };
        let t0 = std::time::Instant::now();
        alert.send("test non-blocking alert").await;
        let elapsed = t0.elapsed();
        assert!(
            elapsed < std::time::Duration::from_millis(50),
            "send 必须在 50ms 内立即返回 (实测 {:?})，不得等待 HTTP 往返",
            elapsed
        );
    }
}
