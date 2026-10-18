use chrono::{DateTime, TimeZone, Utc};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::fmt;
use uuid::Uuid;

/// C-05: 全局唯一时间类型
pub type Timestamp = DateTime<Utc>;

pub fn from_ms(ms: i64) -> Option<Timestamp> {
    Utc.timestamp_millis_opt(ms).single()
}

pub fn from_s(s: i64) -> Option<Timestamp> {
    Utc.timestamp_opt(s, 0).single()
}

/// C-07: 价格 newtype (非法值 0/NaN/负数不可表示)
#[derive(Debug, Clone, Copy, PartialEq, PartialOrd, Serialize, Deserialize)]
pub struct Price(f64);

impl Price {
    pub fn new(v: f64) -> Option<Self> {
        (v.is_finite() && v > 0.0).then_some(Self(v))
    }

    #[inline]
    pub fn as_f64(&self) -> f64 {
        self.0
    }
}

impl fmt::Display for Price {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{}", self.0)
    }
}

/// C-07: 数量 newtype (非法值 0/NaN/负数不可表示)
#[derive(Debug, Clone, Copy, PartialEq, PartialOrd, Serialize, Deserialize)]
pub struct Quantity(f64);

impl Quantity {
    pub fn new(v: f64) -> Option<Self> {
        (v.is_finite() && v > 0.0).then_some(Self(v))
    }

    #[inline]
    pub fn as_f64(&self) -> f64 {
        self.0
    }
}

impl fmt::Display for Quantity {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{}", self.0)
    }
}

/// 标的代码 newtype
#[derive(Debug, Clone, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub struct Symbol(String);

impl Symbol {
    pub fn new(s: impl Into<String>) -> Self {
        Self(s.into().trim().to_uppercase())
    }

    pub fn as_str(&self) -> &str {
        &self.0
    }
}

impl fmt::Display for Symbol {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{}", self.0)
    }
}

/// 交易 ID newtype
#[derive(Debug, Clone, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub struct TradeId(String);

impl TradeId {
    pub fn new(s: impl Into<String>) -> Self {
        Self(s.into().trim().to_string())
    }

    pub fn as_str(&self) -> &str {
        &self.0
    }
}

impl fmt::Display for TradeId {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{}", self.0)
    }
}

/// C-03 / C-08: 订单用途
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[repr(u8)]
pub enum OrderPurpose {
    Entry = 1,
    StopLoss = 2,
    TakeProfit = 3,
    Reduce = 4,
}

/// C-03 / C-08: 确定性派生客户端订单 ID (newtype u128)
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub struct ClientOrderId(u128);

impl ClientOrderId {
    pub const fn from_raw(v: u128) -> Self {
        Self(v)
    }

    /// 纯函数：由 (trade_id, purpose, attempt) 确定性派生，跨进程稳定
    pub fn derive(trade_id: &TradeId, purpose: OrderPurpose, attempt: u8) -> Self {
        let mut hasher = Sha256::new();
        hasher.update(trade_id.as_str().as_bytes());
        hasher.update([purpose as u8, attempt]);
        let hash = hasher.finalize();

        let mut bytes = [0u8; 16];
        bytes.copy_from_slice(&hash[0..16]);
        Self(u128::from_be_bytes(bytes))
    }

    #[inline]
    pub fn as_u128(&self) -> u128 {
        self.0
    }

    pub fn to_uuid(&self) -> Uuid {
        Uuid::from_u128(self.0)
    }

    pub fn to_hex(&self) -> String {
        format!("0x{:032x}", self.0)
    }

    pub fn from_hex(s: &str) -> std::result::Result<Self, String> {
        let clean = s.trim().strip_prefix("0x").unwrap_or(s.trim());
        u128::from_str_radix(clean, 16)
            .map(Self)
            .map_err(|e| format!("invalid hex for ClientOrderId '{}': {}", s, e))
    }
}

impl fmt::Display for ClientOrderId {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{}", self.to_hex())
    }
}

/// C-06: 标的元数据与精度
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct AssetMeta {
    pub sz_decimals: u8,
    pub price_decimals: u8,
    pub min_cost: f64,
    pub tick_size: f64,
}

impl AssetMeta {
    pub fn new(sz_decimals: u8, price_decimals: u8, min_cost: f64) -> Self {
        let tick_size = 10.0f64.powi(-(price_decimals as i32));
        Self {
            sz_decimals,
            price_decimals,
            min_cost,
            tick_size,
        }
    }
}

/// C-06: 全仓单一数量截断函数 (向下取整至 sz_decimals)
pub fn round_size(meta: &AssetMeta, qty: f64) -> Option<Quantity> {
    if !qty.is_finite() || qty <= 0.0 {
        return None;
    }
    let factor = 10f64.powi(meta.sz_decimals as i32);
    let floored = (qty * factor).floor() / factor;
    Quantity::new(floored)
}

/// C-06: 全仓单一定价取整函数 (四舍五入 half-away-from-zero 至 price_decimals)
pub fn round_price(meta: &AssetMeta, px: f64) -> Option<Price> {
    if !px.is_finite() || px <= 0.0 {
        return None;
    }
    let factor = 10f64.powi(meta.price_decimals as i32);
    let rounded = (px * factor).round() / factor;
    Price::new(rounded)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_golden_vectors() {
        // 黄金测试向量 C-06 验收
        let meta_samsung = AssetMeta::new(3, 1, 10.0);
        let q1 = round_size(&meta_samsung, 112.99999999).unwrap();
        assert_eq!(q1.as_f64(), 112.999);

        // 数量过小
        let q2 = round_size(&meta_samsung, 0.0005);
        assert!(q2.is_none() || q2.unwrap().as_f64() == 0.0);

        let meta_sndk = AssetMeta::new(2, 1, 10.0);
        let p1 = round_price(&meta_sndk, 1535.55).unwrap();
        assert_eq!(p1.as_f64(), 1535.6);

        let p2 = round_price(&meta_sndk, 1535.45).unwrap();
        assert_eq!(p2.as_f64(), 1535.5);
    }

    #[test]
    fn test_cloid_deterministic_derivation() {
        // C-08 验收: 同一输入调用 1000 次，结果必须全等
        let tid = TradeId::new("TRD_20260916_001");
        let first = ClientOrderId::derive(&tid, OrderPurpose::StopLoss, 1);
        for _ in 0..1000 {
            let next = ClientOrderId::derive(&tid, OrderPurpose::StopLoss, 1);
            assert_eq!(first, next);
        }

        // 不同 attempt 或 purpose 派生出的 ID 必须互斥
        let attempt2 = ClientOrderId::derive(&tid, OrderPurpose::StopLoss, 2);
        assert_ne!(first, attempt2);

        let tp = ClientOrderId::derive(&tid, OrderPurpose::TakeProfit, 1);
        assert_ne!(first, tp);
    }

    #[test]
    fn test_cloid_hex_roundtrip() {
        let tid = TradeId::new("TRD_20261018_TEST");
        let cloid = ClientOrderId::derive(&tid, OrderPurpose::Entry, 1);
        let hex = cloid.to_hex();
        assert!(hex.starts_with("0x"));
        assert_eq!(hex.len(), 34);

        let parsed = ClientOrderId::from_hex(&hex).expect("valid hex");
        assert_eq!(parsed, cloid);

        let parsed_no_prefix =
            ClientOrderId::from_hex(&hex[2..]).expect("valid hex without prefix");
        assert_eq!(parsed_no_prefix, cloid);

        assert!(ClientOrderId::from_hex("0xinvalid").is_err());
    }

    #[test]
    fn test_missing_values_enforcement() {
        // C-07 验收: 0.0 / NaN / 负数不可构造 Price 或 Quantity
        assert!(Price::new(0.0).is_none());
        assert!(Price::new(-10.5).is_none());
        assert!(Price::new(f64::NAN).is_none());

        assert!(Quantity::new(0.0).is_none());
        assert!(Quantity::new(-1.0).is_none());
        assert!(Quantity::new(f64::NAN).is_none());
    }
}
