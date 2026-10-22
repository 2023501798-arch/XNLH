use anyhow::{anyhow, Context, Result};
use ethers_core::types::H160;
use std::env;
use std::str::FromStr;

#[derive(Debug, Clone)]
pub struct HlConfig {
    pub agent_private_key: String,
    pub master_address: H160,
    pub is_testnet: bool,
    pub vault_address: Option<H160>,
    pub custom_info_url: Option<String>,
}

impl HlConfig {
    pub fn from_env() -> Result<Self> {
        let raw_key = env::var("HL_AGENT_PRIVATE_KEY")
            .context("HL_AGENT_PRIVATE_KEY environment variable is required")?;
        let clean_key = raw_key.trim();
        let agent_private_key = clean_key
            .strip_prefix("0x")
            .unwrap_or(clean_key)
            .to_string();

        if agent_private_key.len() != 64 {
            return Err(anyhow!(
                "HL_AGENT_PRIVATE_KEY must be a 64-character hex string (got length {})",
                agent_private_key.len()
            ));
        }

        let raw_master = env::var("HL_MASTER_ADDRESS")
            .or_else(|_| env::var("HL_ACCOUNT_ADDRESS"))
            .context("Either HL_MASTER_ADDRESS or HL_ACCOUNT_ADDRESS must be set")?;
        let clean_master = raw_master.trim();
        let master_address = H160::from_str(clean_master)
            .map_err(|e| anyhow!("Invalid master address '{}': {}", clean_master, e))?;

        let is_testnet = env::var("HL_TESTNET")
            .map(|v| v.trim() == "1" || v.trim().eq_ignore_ascii_case("true"))
            .unwrap_or(false);

        let vault_address = match env::var("HL_VAULT_ADDRESS") {
            Ok(v) if !v.trim().is_empty() => {
                let clean = v.trim();
                Some(
                    H160::from_str(clean)
                        .map_err(|e| anyhow!("Invalid vault address '{}': {}", clean, e))?,
                )
            }
            _ => None,
        };

        Ok(Self {
            agent_private_key,
            master_address,
            is_testnet,
            vault_address,
            custom_info_url: None,
        })
    }

    pub fn with_custom_info_url(mut self, url: impl Into<String>) -> Self {
        self.custom_info_url = Some(url.into());
        self
    }

    pub fn info_url(&self) -> &str {
        if let Some(ref url) = self.custom_info_url {
            return url.as_str();
        }
        if self.is_testnet {
            "https://api.hyperliquid-testnet.xyz/info"
        } else {
            "https://api.hyperliquid.xyz/info"
        }
    }

    pub fn ws_url(&self) -> &'static str {
        if self.is_testnet {
            "wss://api.hyperliquid-testnet.xyz/ws"
        } else {
            "wss://api.hyperliquid.xyz/ws"
        }
    }
}
