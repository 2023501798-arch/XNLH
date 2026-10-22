#![deny(unreachable_pub)]
extern crate self as ethers;
// Preserve SDK imports while excluding the unused ethers HTTP/provider dependency tree.
mod core {
    pub(crate) use ethers_core::k256;
}
mod prelude_compat {
    pub(crate) use ethers_core::k256;
}
mod contract {
    pub(crate) use ethers_contract_derive::{Eip712, EthAbiType};
}
use ethers_core::{abi, types, utils};
use ethers_signers as signers;
mod consts;
mod errors;
mod exchange;
mod helpers;
mod info;
mod market_maker;
mod meta;
mod prelude;
mod proxy_digest;
mod req;
mod signature;
mod ws;
pub use consts::{EPSILON, LOCAL_API_URL, MAINNET_API_URL, TESTNET_API_URL};
pub use errors::Error;
pub use exchange::*;
pub use helpers::{bps_diff, truncate_float, BaseUrl};
pub use info::{info_client::*, *};
pub use market_maker::{MarketMaker, MarketMakerInput, MarketMakerRestingOrder};
pub use meta::{AssetMeta, Meta};
pub use ws::*;
