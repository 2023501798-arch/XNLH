use crate::{consts::*, prelude::*, Error};
use chrono::prelude::Utc;
use lazy_static::lazy_static;
use log::info;
use rand::{thread_rng, Rng};
use std::sync::atomic::{AtomicU64, Ordering};
use uuid::Uuid;

fn now_timestamp_ms() -> u64 {
    let now = Utc::now();
    now.timestamp_millis() as u64
}

pub(crate) fn next_nonce() -> Result<u64> {
    reserve_nonce(&CUR_NONCE, now_timestamp_ms())
}

fn reserve_nonce(counter: &AtomicU64, now_ms: u64) -> Result<u64> {
    let mut previous = counter.load(Ordering::Relaxed);
    loop {
        let nonce = previous
            .checked_add(1)
            .ok_or(Error::NonceExhausted)?
            .max(now_ms);
        // The CAS reserves the value returned by this call, not merely the next call.
        // Relaxed is sufficient: this atomic orders nonce allocation, not order payloads.
        match counter.compare_exchange_weak(previous, nonce, Ordering::Relaxed, Ordering::Relaxed) {
            Ok(_) => {
                if nonce > now_ms.saturating_add(1000) {
                    info!("nonce progressed too far ahead {nonce} {now_ms}");
                }
                return Ok(nonce);
            }
            Err(actual) => previous = actual,
        }
    }
}

pub(crate) const WIRE_DECIMALS: u8 = 8;

pub(crate) fn float_to_string_for_hashing(x: f64) -> String {
    let mut x = format!("{:.*}", WIRE_DECIMALS.into(), x);
    while x.ends_with('0') {
        x.pop();
    }
    if x.ends_with('.') {
        x.pop();
    }
    if x == "-0" {
        "0".to_string()
    } else {
        x
    }
}

pub(crate) fn uuid_to_hex_string(uuid: Uuid) -> String {
    let hex_string = uuid
        .as_bytes()
        .iter()
        .map(|byte| format!("{:02x}", byte))
        .collect::<Vec<String>>()
        .join("");
    format!("0x{}", hex_string)
}

pub(crate) fn generate_random_key() -> Result<[u8; 32]> {
    let mut arr = [0u8; 32];
    thread_rng()
        .try_fill(&mut arr[..])
        .map_err(|e| Error::RandGen(e.to_string()))?;
    Ok(arr)
}

pub fn truncate_float(float: f64, decimals: u32, round_up: bool) -> f64 {
    let pow10 = 10i64.pow(decimals) as f64;
    let mut float = (float * pow10) as u64;
    if round_up {
        float += 1;
    }
    float as f64 / pow10
}

pub fn bps_diff(x: f64, y: f64) -> u16 {
    if x.abs() < EPSILON {
        INF_BPS
    } else {
        (((y - x).abs() / (x)) * 10_000.0) as u16
    }
}

#[derive(Copy, Clone)]
pub enum BaseUrl {
    Localhost,
    Testnet,
    Mainnet,
}

impl BaseUrl {
    pub(crate) fn get_url(&self) -> String {
        match self {
            BaseUrl::Localhost => LOCAL_API_URL.to_string(),
            BaseUrl::Mainnet => MAINNET_API_URL.to_string(),
            BaseUrl::Testnet => TESTNET_API_URL.to_string(),
        }
    }
}

lazy_static! {
    static ref CUR_NONCE: AtomicU64 = AtomicU64::new(0);
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn float_to_string_for_hashing_test() {
        assert_eq!(float_to_string_for_hashing(0.), "0".to_string());
        assert_eq!(float_to_string_for_hashing(-0.), "0".to_string());
        assert_eq!(float_to_string_for_hashing(-0.0000), "0".to_string());
        assert_eq!(
            float_to_string_for_hashing(0.00076000),
            "0.00076".to_string()
        );
        assert_eq!(
            float_to_string_for_hashing(0.00000001),
            "0.00000001".to_string()
        );
        assert_eq!(
            float_to_string_for_hashing(0.12345678),
            "0.12345678".to_string()
        );
        assert_eq!(
            float_to_string_for_hashing(87654321.12345678),
            "87654321.12345678".to_string()
        );
        assert_eq!(
            float_to_string_for_hashing(987654321.00000000),
            "987654321".to_string()
        );
        assert_eq!(
            float_to_string_for_hashing(87654321.1234),
            "87654321.1234".to_string()
        );
        assert_eq!(float_to_string_for_hashing(0.000760), "0.00076".to_string());
        assert_eq!(float_to_string_for_hashing(0.00076), "0.00076".to_string());
        assert_eq!(
            float_to_string_for_hashing(987654321.0),
            "987654321".to_string()
        );
        assert_eq!(
            float_to_string_for_hashing(987654321.),
            "987654321".to_string()
        );
    }
}

#[cfg(test)]
mod nonce_tests {
    use super::*;
    use std::collections::HashSet;
    use std::sync::{Arc, Barrier};

    #[test]
    fn idle_first_call_returns_current_nonce() {
        let counter = AtomicU64::new(1_793_388_506_457);
        let now = 1_793_592_002_000;
        let first = reserve_nonce(&counter, now).unwrap();
        assert!(
            first >= now,
            "first request after idle must not use the old counter"
        );
        assert!(reserve_nonce(&counter, now).unwrap() > first);
    }

    #[test]
    fn gap_shorter_than_old_five_minute_threshold_is_also_current() {
        let counter = AtomicU64::new(1_000_000);
        assert!(reserve_nonce(&counter, 1_060_000).unwrap() >= 1_060_000);
    }

    #[test]
    fn same_millisecond_calls_are_strictly_increasing() {
        let counter = AtomicU64::new(0);
        let first = reserve_nonce(&counter, 1_000_000).unwrap();
        for offset in 1..256 {
            assert_eq!(reserve_nonce(&counter, 1_000_000).unwrap(), first + offset);
        }
    }

    #[test]
    fn backward_clock_never_reuses_or_rewinds_nonce() {
        let counter = AtomicU64::new(1_000_000);
        assert_eq!(reserve_nonce(&counter, 900_000).unwrap(), 1_000_001);
        assert_eq!(reserve_nonce(&counter, 800_000).unwrap(), 1_000_002);
    }

    #[test]
    fn concurrent_callers_reserve_unique_nonces() {
        let counter = Arc::new(AtomicU64::new(0));
        let barrier = Arc::new(Barrier::new(8));
        let workers: Vec<_> = (0..8)
            .map(|_| {
                let counter = Arc::clone(&counter);
                let barrier = Arc::clone(&barrier);
                std::thread::spawn(move || {
                    barrier.wait();
                    (0..128)
                        .map(|_| reserve_nonce(&counter, 1_000_000).unwrap())
                        .collect::<Vec<_>>()
                })
            })
            .collect();
        let values: HashSet<_> = workers
            .into_iter()
            .flat_map(|w| w.join().unwrap())
            .collect();
        assert_eq!(values.len(), 1024);
        assert_eq!(values.iter().min(), Some(&1_000_000));
        assert_eq!(values.iter().max(), Some(&1_001_023));
    }

    #[test]
    fn exhausted_counter_rejects_without_wrapping() {
        let counter = AtomicU64::new(u64::MAX);
        assert!(reserve_nonce(&counter, 1_000_000).is_err());
        assert_eq!(counter.load(Ordering::Relaxed), u64::MAX);
    }

    #[test]
    fn real_next_nonce_entrypoint_is_current_and_unique() {
        let before = now_timestamp_ms();
        let first = next_nonce().unwrap();
        let second = next_nonce().unwrap();
        assert!(first >= before);
        assert!(second > first);
    }
}
