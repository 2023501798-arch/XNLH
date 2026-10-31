//! Immutable execution addressing plus provider-scoped quote freshness.
//! Metadata changes require a controlled restart; do not hot-patch an SDK map independently.
use anyhow::{anyhow, bail, ensure, Context, Result};
use quant_core::{AssetMeta, Price};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::collections::{BTreeMap, HashMap, HashSet};
use std::time::{Duration, Instant};

#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExecutionPolicy {
    pub schema: u32,
    pub prepared_dexes: Vec<String>,
    pub legacy_entry_dexes: Vec<String>,
    pub reviewed_contracts: BTreeMap<String, Admission>,
}
#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Admission {
    pub enabled: bool,
    pub underlying_id: String,
    pub market: String,
    pub asset_class: String,
    pub asset_id: u32,
    pub sz_decimals: u8,
    pub max_leverage: u32,
    pub collateral_token: u32,
    pub only_isolated: bool,
}
impl ExecutionPolicy {
    pub fn embedded() -> Result<Self> {
        Self::parse(include_str!(
            "../../../../contracts/instrument-execution.rules.json"
        ))
    }
    pub fn parse(text: &str) -> Result<Self> {
        let p: Self = serde_json::from_str(text)?;
        ensure!(p.schema == 1, "unsupported execution policy schema");
        let dexes: HashSet<_> = p.prepared_dexes.iter().collect();
        ensure!(
            !dexes.is_empty()
                && dexes.len() <= 16
                && dexes.len() == p.prepared_dexes.len()
                && p.prepared_dexes.first().is_some_and(|s| s == "main"),
            "invalid prepared DEX set"
        );
        ensure!(
            p.prepared_dexes.iter().all(|d| valid_dex(d)),
            "invalid DEX name"
        );
        ensure!(
            p.legacy_entry_dexes
                .iter()
                .all(|d| d == "main" || d == "xyz"),
            "legacy compatibility cannot admit a new provider"
        );
        ensure!(
            p.legacy_entry_dexes.iter().all(|d| dexes.contains(d)),
            "entry DEX not prepared"
        );
        for (key, a) in &p.reviewed_contracts {
            let parts: Vec<_> = key.split('/').collect();
            ensure!(
                parts.len() == 3
                    && parts[0] == "hyperliquid"
                    && dexes.contains(&parts[1].to_string()),
                "invalid reviewed instrument key: {key}"
            );
            ensure!(
                valid_coin(parts[1], parts[2]),
                "reviewed namespace mismatch: {key}"
            );
            ensure!(
                !a.underlying_id.trim().is_empty()
                    && a.market == "US"
                    && ["equity", "etf", "index"].contains(&a.asset_class.as_str()),
                "new provider admission requires reviewed US stock/index classification: {key}"
            );
            ensure!(
                a.sz_decimals <= 6 && a.max_leverage > 0 && a.collateral_token == 0,
                "unsupported reviewed trading rules: {key}"
            );
        }
        Ok(p)
    }
}
pub fn production_leverage() -> Result<u32> {
    let profile: Value = serde_json::from_str(include_str!(
        "../../../../contracts/strategy-profiles.rules.json"
    ))?;
    let n = profile["allocation"]["leverage"]
        .as_f64()
        .context("missing production leverage")?;
    ensure!(
        n.is_finite() && n > 0.0 && n.fract() == 0.0 && n <= u32::MAX as f64,
        "invalid production leverage"
    );
    Ok(n as u32)
}
fn valid_dex(dex: &str) -> bool {
    !dex.is_empty()
        && dex.len() <= 32
        && dex.bytes().next().is_some_and(|b| b.is_ascii_lowercase())
        && dex
            .bytes()
            .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'_' || b == b'-')
}
fn valid_coin(dex: &str, coin: &str) -> bool {
    if coin.is_empty()
        || coin.len() > 128
        || coin
            .chars()
            .any(|c| c.is_whitespace() || c.is_control() || c == '/' || c == '\\')
    {
        return false;
    }
    if dex == "main" {
        !coin.contains(':')
    } else {
        coin.strip_prefix(&format!("{dex}:"))
            .is_some_and(|tail| !tail.is_empty() && !tail.contains(':'))
    }
}
fn uint(value: Option<&Value>, field: &str) -> Result<u32> {
    value
        .and_then(Value::as_u64)
        .and_then(|v| u32::try_from(v).ok())
        .ok_or_else(|| anyhow!("invalid/missing {field}"))
}
fn flag(asset: &Value, field: &str) -> Result<bool> {
    match asset.get(field) {
        None => Ok(false),
        Some(Value::Bool(v)) => Ok(*v),
        _ => bail!("invalid {field}"),
    }
}
fn registry_indices(raw: &Value) -> Result<BTreeMap<String, u32>> {
    let entries = raw.as_array().context("perpDexs must be an array")?;
    ensure!(
        !entries.is_empty() && entries.len() <= 64 && entries[0].is_null(),
        "invalid main DEX registry slot"
    );
    let mut result = BTreeMap::from([("main".to_string(), 0)]);
    for (i, item) in entries.iter().enumerate().skip(1) {
        if item.is_null() {
            continue;
        }
        let name = item
            .get("name")
            .and_then(Value::as_str)
            .context("registry entry missing name")?;
        ensure!(
            valid_dex(name) && name != "main" && !result.contains_key(name),
            "duplicate/invalid registry DEX: {name}"
        );
        result.insert(name.to_string(), i as u32);
    }
    Ok(result)
}
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct Binding {
    pub instrument_key: String,
    pub dex: String,
    pub native_coin: String,
    pub asset_id: u32,
    pub sz_decimals: u8,
    pub max_leverage: u32,
    pub collateral_token: u32,
    pub only_isolated: bool,
    pub delisted: bool,
}
impl Binding {
    pub fn meta(&self) -> AssetMeta {
        AssetMeta::new(self.sz_decimals, 6 - self.sz_decimals, 10.0)
    }
}
#[derive(Debug, Clone)]
pub struct Catalog {
    pub policy: ExecutionPolicy,
    pub registry: BTreeMap<String, u32>,
    pub assets: BTreeMap<String, Binding>,
    pub failures: BTreeMap<String, String>,
    raw: BTreeMap<String, Value>,
    aliases: HashMap<String, String>,
}
fn parse_provider(dex: &str, index: u32, raw: &Value) -> Result<Vec<Binding>> {
    let list = raw
        .get("universe")
        .and_then(Value::as_array)
        .context("missing universe")?;
    ensure!(list.len() <= 10000, "too many contracts in {dex}");
    let collateral = if dex == "main" && raw.get("collateralToken").is_none() {
        0
    } else {
        uint(raw.get("collateralToken"), "collateralToken")?
    };
    let mut names = HashSet::new();
    let mut result = Vec::new();
    for (i, item) in list.iter().enumerate() {
        let name = item
            .get("name")
            .and_then(Value::as_str)
            .context("missing contract name")?;
        ensure!(
            valid_coin(dex, name) && names.insert(name.to_uppercase()),
            "duplicate/foreign contract: {name}"
        );
        let sz = uint(item.get("szDecimals"), "szDecimals")?;
        let leverage = uint(item.get("maxLeverage"), "maxLeverage")?;
        ensure!(
            sz <= 6 && leverage > 0,
            "invalid precision/leverage for {name}"
        );
        let delisted = flag(item, "isDelisted")?;
        let mut isolated = flag(item, "onlyIsolated")?;
        if let Some(mode) = item.get("marginMode") {
            match mode.as_str() {
                Some("strictIsolated" | "noCross") => isolated = true,
                Some("cross") => {}
                _ => bail!("unsupported marginMode for {name}"),
            }
        }
        if let Some(id) = item.get("marginTableId") {
            let id = uint(Some(id), "marginTableId")?;
            if id >= 50 {
                let tables = raw
                    .get("marginTables")
                    .and_then(Value::as_array)
                    .context("missing margin tables")?;
                let table = tables
                    .iter()
                    .find(|v| v.get(0).and_then(Value::as_u64) == Some(id as u64))
                    .and_then(|v| v.get(1))
                    .context("unknown margin table")?;
                let tiers = table
                    .get("marginTiers")
                    .and_then(Value::as_array)
                    .context("missing margin tiers")?;
                ensure!(!tiers.is_empty(), "empty margin table");
                let mut previous = -1.0;
                let mut prior_max = u32::MAX;
                for tier in tiers {
                    let bound = tier
                        .get("lowerBound")
                        .and_then(Value::as_str)
                        .context("missing margin lowerBound")?
                        .parse::<f64>()?;
                    let max = uint(tier.get("maxLeverage"), "tier maxLeverage")?;
                    ensure!(
                        bound.is_finite()
                            && bound >= 0.0
                            && bound > previous
                            && max > 0
                            && max <= prior_max,
                        "invalid margin tier"
                    );
                    if previous < 0.0 {
                        ensure!(bound == 0.0 && max >= leverage, "invalid first margin tier");
                    }
                    previous = bound;
                    prior_max = max;
                }
            } else {
                ensure!(id > 0, "invalid implicit margin table");
            }
        }
        result.push(Binding {
            instrument_key: format!("hyperliquid/{dex}/{name}"),
            dex: dex.to_string(),
            native_coin: name.to_string(),
            asset_id: if dex == "main" {
                i as u32
            } else {
                100_000 + index * 10_000 + i as u32
            },
            sz_decimals: sz as u8,
            max_leverage: leverage,
            collateral_token: collateral,
            only_isolated: isolated,
            delisted,
        });
    }
    Ok(result)
}
impl Catalog {
    pub fn parse(
        policy: ExecutionPolicy,
        registry: Value,
        payloads: HashMap<String, Value>,
    ) -> Result<Self> {
        let registry = registry_indices(&registry)?;
        let mut c = Self {
            policy,
            registry,
            assets: BTreeMap::new(),
            failures: BTreeMap::new(),
            raw: BTreeMap::new(),
            aliases: HashMap::new(),
        };
        for dex in &c.policy.prepared_dexes {
            let parsed = (|| {
                let index = *c.registry.get(dex).context("prepared DEX not registered")?;
                let raw = payloads.get(dex).context("provider metadata unavailable")?;
                let items =
                    parse_provider(dex, index, raw).with_context(|| format!("DEX {dex}"))?;
                let mut aliases = HashMap::new();
                for item in &items {
                    for key in crate::client::instrument_aliases(&item.native_coin) {
                        ensure!(
                            !c.aliases.contains_key(&key)
                                && aliases.insert(key, item.native_coin.clone()).is_none(),
                            "ambiguous instrument alias in {dex}"
                        );
                    }
                }
                Ok::<_, anyhow::Error>((raw.clone(), items, aliases))
            })();
            match parsed {
                Ok((raw, items, aliases)) => {
                    c.raw.insert(dex.clone(), raw);
                    c.aliases.extend(aliases);
                    for item in items {
                        c.assets.insert(item.native_coin.clone(), item);
                    }
                }
                Err(error) => {
                    c.failures.insert(dex.clone(), format!("{error:#}"));
                }
            }
        }
        Ok(c)
    }
    pub async fn fetch(policy: ExecutionPolicy, http: &reqwest::Client, url: &str) -> Result<Self> {
        async fn query(http: &reqwest::Client, url: &str, body: Value) -> Result<Value> {
            let response = http.post(url).json(&body).send().await?;
            let response = response.error_for_status()?;
            Ok(response.json().await?)
        }
        let raw = query(http, url, json!({"type":"perpDexs"})).await?;
        let indices = registry_indices(&raw)?;
        let mut payloads = HashMap::new();
        for dex in &policy.prepared_dexes {
            if !indices.contains_key(dex) {
                continue;
            }
            tokio::time::sleep(Duration::from_millis(150)).await;
            let mut body = json!({"type":"meta"});
            if dex != "main" {
                body["dex"] = json!(dex);
            }
            // A 429 terminates the scan; other provider failures are isolated without guessed IDs.
            match query(http, url, body).await {
                Ok(value) => {
                    payloads.insert(dex.clone(), value);
                }
                Err(error) => {
                    if error
                        .downcast_ref::<reqwest::Error>()
                        .and_then(|e| e.status())
                        == Some(reqwest::StatusCode::TOO_MANY_REQUESTS)
                    {
                        return Err(error);
                    }
                    eprintln!("[ExecutionCatalog] {dex}: {error}");
                }
            }
        }
        let after = query(http, url, json!({"type":"perpDexs"})).await?;
        ensure!(
            registry_indices(&after)? == indices,
            "registry changed during metadata assembly"
        );
        Self::parse(policy, raw, payloads)
    }
    pub fn asset(&self, symbol: &str) -> Result<&Binding> {
        let key = self
            .aliases
            .get(symbol)
            .or_else(|| self.aliases.get(&symbol.to_uppercase()))
            .with_context(|| format!("no verified execution identity: {symbol}"))?;
        self.assets
            .get(key)
            .context("execution identity missing binding")
    }
    pub fn entry_check(&self, symbol: &str) -> Result<()> {
        let a = self.asset(symbol)?;
        ensure!(
            !a.delisted && a.collateral_token == 0,
            "delisted or unsupported collateral: {}",
            a.instrument_key
        );
        let profile: Value = serde_json::from_str(include_str!(
            "../../../../contracts/strategy-profiles.rules.json"
        ))?;
        let required = profile["allocation"]["leverage"]
            .as_f64()
            .context("missing production leverage")?;
        ensure!(
            required.is_finite() && required > 0.0 && a.max_leverage as f64 >= required,
            "insufficient leverage: {}",
            a.instrument_key
        );
        if self.policy.legacy_entry_dexes.contains(&a.dex) {
            return Ok(());
        }
        let rule = self
            .policy
            .reviewed_contracts
            .get(&a.instrument_key)
            .context("new provider has no reviewed admission")?;
        ensure!(
            rule.enabled
                && rule.asset_id == a.asset_id
                && rule.sz_decimals == a.sz_decimals
                && rule.max_leverage == a.max_leverage
                && rule.collateral_token == a.collateral_token
                && rule.only_isolated == a.only_isolated,
            "disabled or changed admission binding: {}",
            a.instrument_key
        );
        Ok(())
    }
    pub fn underlying(&self, symbol: &str) -> Result<String> {
        let a = self.asset(symbol)?;
        if let Some(rule) = self.policy.reviewed_contracts.get(&a.instrument_key) {
            return Ok(rule.underlying_id.clone());
        }
        ensure!(
            self.policy.legacy_entry_dexes.contains(&a.dex),
            "underlying not reviewed: {}",
            a.instrument_key
        );
        Ok(crate::client::from_hl_api_coin(&a.native_coin))
    }
    pub fn entry_metas(&self, stale: &HashSet<String>) -> HashMap<String, AssetMeta> {
        self.aliases
            .iter()
            .filter_map(|(key, wire)| {
                let asset = &self.assets[wire];
                (!stale.contains(&asset.dex) && self.entry_check(key).is_ok())
                    .then(|| (key.clone(), asset.meta()))
            })
            .collect()
    }
    pub fn combined_meta(&self) -> Result<hyperliquid_rust_sdk::Meta> {
        let mut assets = Vec::new();
        for raw in self.raw.values() {
            for item in raw["universe"]
                .as_array()
                .context("metadata universe missing")?
            {
                assets.push(serde_json::from_value(item.clone())?);
            }
        }
        Ok(hyperliquid_rust_sdk::Meta { universe: assets })
    }
    pub fn install(&self, exchange: &mut hyperliquid_rust_sdk::ExchangeClient) -> Result<()> {
        exchange.meta = self.combined_meta()?;
        // This broker trades perps only. Remove all SDK-inferred and spot aliases, then install exact IDs.
        exchange.coin_to_asset = self
            .assets
            .values()
            .map(|a| (a.native_coin.clone(), a.asset_id))
            .collect();
        Ok(())
    }
    pub fn changed_dexs(&self, next: &Self) -> HashSet<String> {
        self.policy
            .prepared_dexes
            .iter()
            .filter(|dex| {
                self.registry.get(*dex) != next.registry.get(*dex)
                    || next
                        .raw
                        .get(*dex)
                        .is_some_and(|raw| Some(raw) != self.raw.get(*dex))
            })
            .cloned()
            .collect()
    }
    /// Only a changed/removed known binding invalidates its old signed addressing.
    /// A new unrelated contract can require an entry restart without stopping existing protection.
    pub fn changed_existing_bindings(&self, next: &Self) -> HashSet<String> {
        self.assets
            .values()
            .filter(|asset| {
                self.registry.get(&asset.dex) != next.registry.get(&asset.dex)
                    || (!next.failures.contains_key(&asset.dex)
                        && next.assets.get(&asset.native_coin) != Some(*asset))
            })
            .map(|asset| asset.native_coin.clone())
            .collect()
    }

    pub fn subscriptions(&self) -> Vec<Value> {
        self.raw
            .keys()
            .map(|dex| {
                let mut sub = json!({"method":"subscribe","subscription":{"type":"allMids"}});
                if dex != "main" {
                    sub["subscription"]["dex"] = json!(dex);
                }
                sub
            })
            .collect()
    }
    pub fn quote_dexes(&self) -> Vec<String> {
        self.raw.keys().cloned().collect()
    }
}
#[derive(Default)]
pub struct ScopedQuotes {
    providers: HashMap<String, (Instant, HashMap<String, Price>)>,
}
impl ScopedQuotes {
    pub fn update(
        &mut self,
        catalog: &Catalog,
        dex: &str,
        mids: &Value,
        at: Instant,
    ) -> Result<()> {
        ensure!(
            catalog.raw.contains_key(dex),
            "unprepared quote provider: {dex}"
        );
        let rows = mids.as_object().context("mids is not an object")?;
        let mut parsed = HashMap::new();
        for (coin, value) in rows {
            if dex == "main" && (coin.starts_with('@') || coin.contains('/')) {
                continue;
            }
            ensure!(
                valid_coin(dex, coin),
                "quote namespace mismatch: {dex}/{coin}"
            );
            let number = value
                .as_str()
                .context("quote must be decimal text")?
                .parse::<f64>()?;
            let price = Price::new(number).context("non-finite/nonpositive quote")?;
            if catalog.assets.contains_key(coin) {
                crate::client::insert_mid_with_aliases(&mut parsed, coin, price);
            }
        }
        self.providers.insert(dex.to_string(), (at, parsed));
        Ok(())
    }
    pub fn update_ws(&mut self, catalog: &Catalog, data: &Value, at: Instant) -> Result<()> {
        let mids = data.get("mids").context("missing websocket mids")?;
        let rows = mids.as_object().context("invalid websocket mids")?;
        let explicit =
            data.get("dex")
                .and_then(Value::as_str)
                .map(|s| if s.is_empty() { "main" } else { s });
        let inferred = rows
            .keys()
            .next()
            .map(|coin| coin.split_once(':').map_or("main", |(dex, _)| dex));
        let dex = explicit
            .or(inferred)
            .context("empty websocket payload without provider identity")?;
        self.update(catalog, dex, mids, at)
    }
    pub fn is_fresh(&self, dex: &str, now: Instant) -> bool {
        self.providers.get(dex).is_some_and(|(at, _)| {
            now.checked_duration_since(*at)
                .is_some_and(|age| age < Duration::from_secs(5))
        })
    }
    pub fn fresh(&self, catalog: &Catalog, now: Instant) -> HashMap<String, Price> {
        let mut result = HashMap::new();
        for dex in catalog.raw.keys() {
            if self.is_fresh(dex, now) {
                result.extend(self.providers[dex].1.clone());
            }
        }
        result
    }
    pub fn clear(&mut self) {
        self.providers.clear();
    }
}
