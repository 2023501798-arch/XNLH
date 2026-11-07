//! The one way any XNLH program reaches Telegram.
//!
//! `xnlh-real` and `xnlh-ops` link this crate. Python goes through `xnlh-ops notify`.
use std::time::Duration;

const TIMEOUT: Duration = Duration::from_secs(10);

/// Holds the bot token inside its URL, so it has no `Debug` and is never formatted.
#[derive(Clone)]
pub struct Target {
    url: String,
    chat: String,
}

impl Target {
    pub fn new(url: impl Into<String>, chat: impl Into<String>) -> Self {
        Self {
            url: url.into(),
            chat: chat.into(),
        }
    }

    /// `None` when either setting is missing or empty.
    pub fn from_env() -> Option<Self> {
        let token = std::env::var("TELEGRAM_BOT_TOKEN").ok()?;
        let chat = std::env::var("TELEGRAM_CHAT_ID").ok()?;
        (!token.is_empty() && !chat.is_empty()).then(|| {
            Self::new(
                format!("https://api.telegram.org/bot{token}/sendMessage"),
                chat,
            )
        })
    }
}

/// Sends HTML. Telegram answers 400 to bad markup, so only that is retried, as plain text.
/// The error text is safe to log.
pub async fn send(
    client: &reqwest::Client,
    target: &Target,
    text: &str,
) -> std::result::Result<(), String> {
    let html = serde_json::json!({"chat_id": target.chat, "text": text, "parse_mode": "HTML"});
    match post(client, &target.url, &html).await {
        Err(Failure::BadRequest) => {
            let plain = serde_json::json!({"chat_id": target.chat, "text": text});
            post(client, &target.url, &plain)
                .await
                .map_err(Failure::into_text)
        }
        other => other.map_err(Failure::into_text),
    }
}

enum Failure {
    BadRequest,
    Text(String),
}

impl Failure {
    fn into_text(self) -> String {
        match self {
            Failure::BadRequest => "telegram rejected: HTTP 400 Bad Request".to_string(),
            Failure::Text(text) => text,
        }
    }
}

async fn post(
    client: &reqwest::Client,
    url: &str,
    body: &serde_json::Value,
) -> std::result::Result<(), Failure> {
    let response = client
        .post(url)
        .json(body)
        .timeout(TIMEOUT)
        .send()
        .await
        // The request URL holds the bot token.
        .map_err(|e| Failure::Text(format!("telegram send failed: {}", e.without_url())))?;
    let status = response.status();
    if status == reqwest::StatusCode::BAD_REQUEST {
        return Err(Failure::BadRequest);
    }
    let accepted = status.is_success()
        && response
            .json::<serde_json::Value>()
            .await
            .ok()
            .and_then(|value| value.get("ok")?.as_bool())
            .unwrap_or(false);
    if accepted {
        Ok(())
    } else {
        Err(Failure::Text(format!("telegram rejected: HTTP {status}")))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::{Arc, Mutex};
    use tokio::io::{AsyncReadExt, AsyncWriteExt};

    /// Answers each request with the next reply and records every JSON body it received.
    async fn fixture(
        replies: Vec<(&'static str, &'static str)>,
    ) -> (String, Arc<Mutex<Vec<serde_json::Value>>>) {
        let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
        let url = format!(
            "http://{}/botSECRET123/sendMessage",
            listener.local_addr().unwrap()
        );
        let seen = Arc::new(Mutex::new(Vec::new()));
        let log = seen.clone();
        tokio::spawn(async move {
            for (status, body) in replies {
                let (mut socket, _) = listener.accept().await.unwrap();
                let mut buf = Vec::new();
                let payload = loop {
                    let mut chunk = [0u8; 4096];
                    let count = socket.read(&mut chunk).await.unwrap();
                    buf.extend_from_slice(&chunk[..count]);
                    let Some(end) = buf.windows(4).position(|w| w == b"\r\n\r\n") else {
                        continue;
                    };
                    let header = String::from_utf8_lossy(&buf[..end]).to_lowercase();
                    let length: usize = header
                        .lines()
                        .find_map(|line| line.strip_prefix("content-length:"))
                        .unwrap()
                        .trim()
                        .parse()
                        .unwrap();
                    if buf.len() >= end + 4 + length {
                        break serde_json::from_slice::<serde_json::Value>(
                            &buf[end + 4..end + 4 + length],
                        )
                        .unwrap();
                    }
                };
                log.lock().unwrap().push(payload);
                let reply = format!(
                    "HTTP/1.1 {status}\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",
                    body.len()
                );
                socket.write_all(reply.as_bytes()).await.unwrap();
            }
        });
        (url, seen)
    }

    fn client() -> reqwest::Client {
        reqwest::Client::builder().no_proxy().build().unwrap()
    }

    const OK: (&str, &str) = ("200 OK", r#"{"ok":true}"#);
    const BAD: (&str, &str) = ("400 Bad Request", r#"{"ok":false}"#);

    #[tokio::test]
    async fn sends_html_once_when_accepted() {
        let (url, seen) = fixture(vec![OK]).await;
        assert!(send(&client(), &Target::new(url, "7"), "<b>hi</b>")
            .await
            .is_ok());
        let seen = seen.lock().unwrap();
        assert_eq!(seen.len(), 1);
        assert_eq!(seen[0]["chat_id"], "7");
        assert_eq!(seen[0]["parse_mode"], "HTML");
    }

    #[tokio::test]
    async fn bad_markup_is_resent_as_plain_text() {
        let (url, seen) = fixture(vec![BAD, OK]).await;
        assert!(send(&client(), &Target::new(url, "7"), "a < b")
            .await
            .is_ok());
        let seen = seen.lock().unwrap();
        assert_eq!(seen.len(), 2);
        assert!(seen[1].get("parse_mode").is_none());
        assert_eq!(seen[1]["text"], "a < b");
    }

    #[tokio::test]
    async fn a_second_rejection_is_reported() {
        let (url, seen) = fixture(vec![BAD, BAD]).await;
        let error = send(&client(), &Target::new(url, "7"), "x")
            .await
            .unwrap_err();
        assert!(error.contains("400"), "{error}");
        assert_eq!(seen.lock().unwrap().len(), 2);
    }

    #[tokio::test]
    async fn other_failures_are_not_retried() {
        for reply in [
            ("401 Unauthorized", r#"{"ok":false}"#),
            ("429 Too Many Requests", r#"{"ok":false}"#),
            ("500 Internal Server Error", "{}"),
            ("200 OK", r#"{"ok":false}"#),
            ("200 OK", "not json"),
        ] {
            let (url, seen) = fixture(vec![reply]).await;
            assert!(
                send(&client(), &Target::new(url, "7"), "x").await.is_err(),
                "{reply:?}"
            );
            assert_eq!(seen.lock().unwrap().len(), 1, "{reply:?}");
        }
    }

    #[tokio::test]
    async fn a_transport_error_does_not_carry_the_token() {
        let target = Target::new("http://127.0.0.1:1/botSECRET123/sendMessage", "7");
        let error = send(&client(), &target, "x").await.unwrap_err();
        assert!(error.contains("telegram send failed"), "{error}");
        assert!(!error.contains("SECRET123"), "{error}");
    }

    #[test]
    fn missing_settings_mean_no_target() {
        // Env is process-wide, so this is the only test here that touches it.
        std::env::remove_var("TELEGRAM_BOT_TOKEN");
        std::env::set_var("TELEGRAM_CHAT_ID", "7");
        assert!(Target::from_env().is_none());
        std::env::set_var("TELEGRAM_BOT_TOKEN", "");
        assert!(Target::from_env().is_none());
        std::env::set_var("TELEGRAM_BOT_TOKEN", "t");
        assert_eq!(
            Target::from_env().unwrap().url,
            "https://api.telegram.org/bott/sendMessage"
        );
        std::env::remove_var("TELEGRAM_CHAT_ID");
        assert!(Target::from_env().is_none());
    }
}
