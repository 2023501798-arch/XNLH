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
        if let Err(e) = self.client.post(&url).json(&payload).send().await {
            eprintln!("[Alert] Telegram send failed: {}", e);
        }
    }
}
