use crate::tslog::ts_eprintln;

#[derive(Clone)]
pub struct TelegramAlert {
    target: Option<telegram::Target>,
    client: reqwest::Client,
}

impl TelegramAlert {
    pub fn from_env() -> Self {
        Self {
            target: telegram::Target::from_env(),
            client: reqwest::Client::new(),
        }
    }

    /// T-OPS-37: 异步非阻塞发送告警 — 在独立 tokio 任务中后台执行 HTTP 请求，
    /// 彻底消除 Telegram API 偶发超时 (5~10s) 阻塞风控与交易主循环的风险。
    pub async fn send(&self, text: &str) {
        let Some(target) = self.target.clone() else {
            return;
        };
        let client = self.client.clone();
        let content = text.to_string();
        tokio::spawn(async move {
            if let Err(error) = telegram::send(&client, &target, &content).await {
                ts_eprintln!("[Alert] {}", error);
            }
        });
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[tokio::test]
    async fn test_tops37_send_returns_immediately_without_blocking() {
        let alert = TelegramAlert {
            target: Some(telegram::Target::new(
                "http://127.0.0.1:1/botX/sendMessage",
                "test_chat",
            )),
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
