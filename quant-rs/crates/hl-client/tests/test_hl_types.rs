use hl_client::{CancelOutcome, OrderIntent, OrderKind, OrderOutcome};
use quant_core::{
    round_price, round_size, AssetMeta, ClientOrderId, OrderPurpose, Price, Quantity, Symbol,
    TradeId,
};

#[test]
fn test_order_intent_contract_enforcement() {
    let trade_id = TradeId::new("TRD_20260916_ETH_001");
    let cloid = ClientOrderId::derive(&trade_id, OrderPurpose::StopLoss, 1);

    let symbol = Symbol::new("ETH");
    let quantity = Quantity::new(0.5).expect("valid quantity");
    let stop_px = Price::new(2450.0).expect("valid price");

    let intent = OrderIntent {
        client_order_id: cloid,
        symbol: symbol.clone(),
        is_buy: false,
        quantity,
        price: None,
        reduce_only: true,
        kind: OrderKind::Trigger {
            trigger_px: stop_px,
            is_market: true,
            tpsl: "sl".to_string(),
        },
    };

    // 验证 client_order_id 是非零 u128，且能转为标准 Hyperliquid 32 字符十六进制
    assert!(intent.client_order_id.as_u128() > 0);
    assert_eq!(intent.client_order_id.to_hex().len(), 34); // 0x + 32 hex chars
    assert_eq!(intent.symbol.as_str(), "ETH");
    assert_eq!(intent.quantity.as_f64(), 0.5);

    // 验证同入参再次派生绝对一致 (C-08)
    let cloid_repeat = ClientOrderId::derive(&trade_id, OrderPurpose::StopLoss, 1);
    assert_eq!(intent.client_order_id, cloid_repeat);
}

#[test]
fn test_order_outcome_and_cancel_outcome_variants() {
    let resting = OrderOutcome::Resting { oid: 12345 };
    assert_eq!(resting, OrderOutcome::Resting { oid: 12345 });

    let filled = OrderOutcome::Filled {
        oid: 12345,
        avg_px: "2500.0".to_string(),
        total_sz: "1.0".to_string(),
    };
    assert!(matches!(filled, OrderOutcome::Filled { oid: 12345, .. }));

    // 三态撤销结果验证 (C-03)
    let cancelled = CancelOutcome::Cancelled;
    let gone = CancelOutcome::AlreadyGone;
    let failed = CancelOutcome::Failed("network timeout".to_string());

    assert_eq!(cancelled, CancelOutcome::Cancelled);
    assert_eq!(gone, CancelOutcome::AlreadyGone);
    assert_ne!(cancelled, gone);
    assert!(matches!(failed, CancelOutcome::Failed(_)));
}

#[test]
fn test_golden_vectors_precision() {
    // 黄金向量与 AssetMeta 结合验证 (C-06)
    let meta = AssetMeta::new(3, 1, 10.0);
    let rounded_sz = round_size(&meta, 12.345678).unwrap();
    assert_eq!(rounded_sz.as_f64(), 12.345);

    let rounded_px = round_price(&meta, 123.456).unwrap();
    assert_eq!(rounded_px.as_f64(), 123.5);
}
