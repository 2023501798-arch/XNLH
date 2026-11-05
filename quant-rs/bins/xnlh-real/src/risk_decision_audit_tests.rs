// Real engine entrypoints; only broker responses and SQLite failures are controlled.
fn risk_audit_count(conn: &Connection) -> i64 {
    let present:bool=conn.query_row("SELECT EXISTS(SELECT 1 FROM sqlite_master WHERE type='table' AND name='risk_decision_audit')",[],|r|r.get(0)).unwrap();
    if !present {
        return 0;
    }
    conn.query_row("SELECT COUNT(*) FROM risk_decision_audit", [], |r| r.get(0))
        .unwrap()
}
#[tokio::test]
async fn risk_audit_normal_and_partial_real_exit() {
    for (side, partial) in [(1.0, false), (-1.0, false), (1.0, true), (-1.0, true)] {
        let (mut e, b, _, _) =
            exit_residual_engine("risk-audit", side, partial, false, true, true).await;
        b.inner.mids.lock().unwrap().insert(
            "XYZ-ARM".into(),
            Price::new(if side > 0.0 { 96.0 } else { 104.0 }).unwrap(),
        );
        e.evaluate_exits_and_risk(exit_residual_now(), true)
            .await
            .unwrap();
        let trades: i64 = e
            .conn
            .query_row("SELECT COUNT(*) FROM trades", [], |r| r.get(0))
            .unwrap();
        assert_eq!(trades, 1);
        assert_eq!(
            risk_audit_count(&e.conn),
            1,
            "each real risk decision needs its own basis, including partial exits"
        );
        let id: String = e
            .conn
            .query_row("SELECT trade_id FROM trades", [], |r| r.get(0))
            .unwrap();
        let audit = db::load_risk_decision(&e.conn, &id).unwrap().unwrap();
        assert_eq!(audit.commit_mode, db::RiskCommitMode::LegacySeparateWrites);
        assert_eq!(audit.transition.after, e.breaker.consecutive_losses);
        assert_eq!(audit.transition.before, 0);
        assert_eq!(audit.transition.write, db::RiskStateWrite::Persisted);
        assert_eq!(audit.trade_binding, db::RiskTradeBinding::Matched);
        assert_eq!(audit.risk_store, db::RiskStoreObservation::Matched);
        assert_eq!(
            audit.cost_input,
            db::RiskCostInput::ConfiguredTakerFundingUnallocatedV1
        );
        assert_eq!(audit.scope, db::RiskAuditScope::Unbound);
        assert_eq!(audit.quantity.as_f64(), if partial { 0.5 } else { 2.0 });
        set_shadow_str(&e.conn, "consecutive_losses", "0").unwrap();
        db::store_risk_decision(&e.conn, &audit).unwrap();
        assert_eq!(
            db::load_risk_decision(&e.conn, &id).unwrap().unwrap(),
            audit
        );
    }
}
#[tokio::test]
async fn risk_audit_external_real_exit_is_atomic_and_idempotent() {
    let (mut e, b, path, now) = ef_engine(None, 1.0).await;
    *b.history.lock().unwrap() = Ok(vec![
        ef_fill(now, true, 1.0, 100.0, 1.0, 1),
        ef_fill(now, false, 1.0, 96.0, 1.0, 2),
    ]);
    e.reconcile_external_closes(&[], now).await.unwrap();
    assert_eq!(risk_audit_count(&e.conn), 1);
    let losses = e.breaker.consecutive_losses;
    e.reconcile_external_closes(&[], now + chrono::Duration::seconds(60))
        .await
        .unwrap();
    assert_eq!(risk_audit_count(&e.conn), 1);
    assert_eq!(e.breaker.consecutive_losses, losses);
    drop(e);
    let _ = std::fs::remove_file(path);
}

async fn risk_audit_test_exit(case: &str) -> ExitResidualEngine {
    let (mut e, b, _, _) = exit_residual_engine(case, 1.0, false, false, true, true).await;
    b.inner
        .mids
        .lock()
        .unwrap()
        .insert("XYZ-ARM".into(), Price::new(96.0).unwrap());
    e.evaluate_exits_and_risk(exit_residual_now(), true)
        .await
        .unwrap();
    e
}
fn risk_audit_fail_insert(conn: &Connection) {
    conn.execute_batch("CREATE TABLE risk_decision_audit(trade_id TEXT PRIMARY KEY NOT NULL,payload TEXT NOT NULL,sha256 TEXT NOT NULL); CREATE TRIGGER fail_risk_audit BEFORE INSERT ON risk_decision_audit BEGIN SELECT RAISE(ABORT,'audit unavailable'); END;").unwrap();
}
#[tokio::test]
async fn risk_audit_normal_write_failures_are_not_false_atomic_success() {
    for stage in ["trade", "streak", "audit"] {
        let (mut e, b, _, _) = exit_residual_engine(stage, 1.0, false, false, true, true).await;
        match stage {
   "trade"=>e.conn.execute_batch("CREATE TRIGGER reject_trade BEFORE INSERT ON trades BEGIN SELECT RAISE(ABORT,'trade unavailable'); END;").unwrap(),
   "streak"=>e.conn.execute_batch("CREATE TRIGGER reject_streak BEFORE INSERT ON shadow_state WHEN NEW.key='consecutive_losses' BEGIN SELECT RAISE(ABORT,'streak unavailable'); END;").unwrap(),
   _=>risk_audit_fail_insert(&e.conn),
  }
        b.inner
            .mids
            .lock()
            .unwrap()
            .insert("XYZ-ARM".into(), Price::new(96.0).unwrap());
        e.evaluate_exits_and_risk(exit_residual_now(), true)
            .await
            .unwrap();
        assert_eq!(
            e.breaker.consecutive_losses, 1,
            "existing memory-first risk protection must remain"
        );
        // Incomplete completion transactions cannot claim atomic audit success.
        assert_eq!(risk_audit_count(&e.conn), 0);
        if stage == "audit" {
            assert!(
                e.breaker.last_persist_alert.is_none(),
                "audit recovery must not consume the critical persistence limiter"
            );
        }
        assert_eq!(e.pending_internal_exits.len(), 1);
        if stage == "streak" {
            assert!(e.breaker.execution_journal_pending);
        } else {
            assert!(e.pending_internal_exits[0].persisted);
        }
        let trigger = match stage {
            "trade" => "reject_trade",
            "streak" => "reject_streak",
            _ => "fail_risk_audit",
        };
        e.conn
            .execute_batch(&format!("DROP TRIGGER {}", trigger))
            .unwrap();
        e.flush_internal_exits().unwrap();
        assert_eq!(risk_audit_count(&e.conn), 1);
        assert!(e.pending_internal_exits.is_empty());
        assert_eq!(
            e.breaker.consecutive_losses, 1,
            "completion must not count the same loss again"
        );
        let id: String = e
            .conn
            .query_row("SELECT trade_id FROM risk_decision_audit", [], |r| r.get(0))
            .unwrap();
        let a = db::load_risk_decision(&e.conn, &id).unwrap().unwrap();
        assert_eq!(a.trade_binding, db::RiskTradeBinding::Matched);
        assert_eq!(a.commit_mode, db::RiskCommitMode::LegacySeparateWrites);
        assert_eq!((a.transition.before, a.transition.after), (0, 1));
    }
}
#[tokio::test]
async fn risk_audit_external_audit_failure_rolls_back_existing_transaction() {
    let (mut e, b, path, now) = ef_engine(None, 1.0).await;
    risk_audit_fail_insert(&e.conn);
    *b.history.lock().unwrap() = Ok(vec![
        ef_fill(now, true, 1.0, 100.0, 1.0, 1),
        ef_fill(now, false, 1.0, 96.0, 1.0, 2),
    ]);
    e.reconcile_external_closes(&[], now).await.unwrap();
    assert_eq!(risk_audit_count(&e.conn), 0);
    assert_eq!(
        e.conn
            .query_row("SELECT COUNT(*) FROM trades", [], |r| r.get::<_, i64>(0))
            .unwrap(),
        0
    );
    assert_eq!(e.breaker.consecutive_losses, 5);
    assert!(pending_external_exists(&e.conn).unwrap());
    e.conn
        .execute_batch("DROP TRIGGER fail_risk_audit")
        .unwrap();
    e.reconcile_external_closes(&[], now + chrono::Duration::seconds(60))
        .await
        .unwrap();
    assert_eq!(risk_audit_count(&e.conn), 1);
    assert_eq!(e.breaker.consecutive_losses, 6);
    let id: String = e
        .conn
        .query_row("SELECT trade_id FROM trades", [], |r| r.get(0))
        .unwrap();
    let a = db::load_risk_decision(&e.conn, &id).unwrap().unwrap();
    assert_eq!(a.commit_mode, db::RiskCommitMode::SameExecutionTransaction);
    assert_eq!(a.transition.after, 6);
    drop(e);
    let _ = std::fs::remove_file(path);
}
#[tokio::test]
async fn risk_audit_external_replay_captures_decision_order_without_changing_old_rows() {
    let (mut e, b, path, now) = ef_engine(Some(97.0), 1.0).await;
    e.reconcile_external_closes(&[], now).await.unwrap();
    let later = (now + chrono::Duration::seconds(1))
        .format("%Y-%m-%d %H:%M:%S")
        .to_string();
    e.conn.execute("INSERT INTO trades(trade_id,ts,symbol,exit_time,pnl) VALUES('later-loss',?1,'BTC',?1,-1)",[later]).unwrap();
    e.breaker.record_trade_result(&e.conn, -1.0).unwrap();
    b.inner.set_order_status(
        &ClientOrderId::from_raw(701).to_hex(),
        Ok(OrderStatusQuery::Filled {
            oid: 99,
            fills: ef_summary(now, 104.0, 1.0),
        }),
    );
    e.reconcile_external_closes(&[], now + chrono::Duration::seconds(60))
        .await
        .unwrap();
    assert_eq!(e.breaker.consecutive_losses, 1);
    let id: String = e
        .conn
        .query_row("SELECT trade_id FROM risk_decision_audit", [], |r| r.get(0))
        .unwrap();
    let a = db::load_risk_decision(&e.conn, &id).unwrap().unwrap();
    assert_eq!(a.transition.before, 6);
    assert_eq!(a.transition.after, 1);
    let mut mismatched = a.clone();
    if let db::RiskDecisionMode::ExecutionTailReplay { after, .. } = &mut mismatched.mode {
        let step = after.iter_mut().find(|s| s.trade_id == id).unwrap();
        // Same sign and streak, different economic fact: arithmetic alone cannot prove binding.
        step.net_pnl = db::RiskAuditAmount::try_from(999.0).unwrap();
    }
    assert!(mismatched.validate().is_err());
    match a.mode {
        db::RiskDecisionMode::ExecutionTailReplay { before, after, .. } => {
            assert_eq!(before.len(), 1);
            assert_eq!(after.len(), 2);
            assert_eq!(after[1].trade_id, "later-loss");
        }
        _ => panic!("replay must not masquerade as immediate increment"),
    }
    assert!(db::load_risk_decision(&e.conn, "later-loss")
        .unwrap()
        .is_none());
    drop(e);
    let _ = std::fs::remove_file(path);
}
#[tokio::test]
async fn risk_audit_snapshot_rejects_corruption_unknown_versions_and_invalid_numbers() {
    let e = risk_audit_test_exit("risk-corrupt").await;
    let (id, payload, digest): (String, String, String) = e
        .conn
        .query_row(
            "SELECT trade_id,payload,sha256 FROM risk_decision_audit",
            [],
            |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?)),
        )
        .unwrap();
    let original: serde_json::Value = serde_json::from_str(&payload).unwrap();
    for case in 0..9 {
        let mut bad = original.clone();
        match case {
            0 => bad["version"] = json!(99),
            1 => bad["quantity"] = json!(-1),
            2 => bad["gross_pnl"] = json!(10000),
            3 => bad["transition"]["after"] = json!(100),
            4 => bad["parameter_hash"] = json!("invalid"),
            5 => bad["trade"]["direction"] = json!("UNKNOWN"),
            6 => bad["decided_at"] = json!("2026-10-24T00:00:00+08:00"),
            7 => bad["cost_input"] = json!("FullCostSettled"),
            _ => bad["trade"]["pnl"] = serde_json::Value::Null,
        }
        let raw = bad.to_string();
        use sha2::Digest;
        let hash = format!("{:x}", sha2::Sha256::digest(raw.as_bytes()));
        e.conn
            .execute(
                "UPDATE risk_decision_audit SET payload=?1,sha256=?2 WHERE trade_id=?3",
                rusqlite::params![raw, hash, &id],
            )
            .unwrap();
        assert!(db::load_risk_decision(&e.conn, &id).is_err(), "case {case}");
    }
    e.conn
        .execute(
            "UPDATE risk_decision_audit SET payload=?1,sha256=?2",
            rusqlite::params![payload, digest],
        )
        .unwrap();
    let a = db::load_risk_decision(&e.conn, &id).unwrap().unwrap();
    db::store_risk_decision(&e.conn, &a).unwrap();
    assert_eq!(risk_audit_count(&e.conn), 1);
    assert!(db::RiskAuditAmount::try_from(f64::NAN).is_err());
    assert!(db::RiskAuditAmount::try_from(f64::INFINITY).is_err());
}
#[test]
fn risk_audit_legacy_lookup_does_not_create_a_table_or_write_a_database() {
    let path = taud01_db();
    let c = db::open_db(&path).unwrap();
    c.execute("INSERT INTO trades(trade_id,pnl) VALUES('legacy',-1)", [])
        .unwrap();
    assert!(db::load_risk_decision(&c, "legacy").unwrap().is_none());
    assert_eq!(risk_audit_count(&c), 0);
    drop(c);
    let before = std::fs::read(&path).unwrap();
    let ro =
        Connection::open_with_flags(&path, rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY).unwrap();
    assert!(db::load_risk_decision(&ro, "legacy").unwrap().is_none());
    drop(ro);
    assert_eq!(std::fs::read(&path).unwrap(), before);
    let _ = std::fs::remove_file(path);
}

#[tokio::test]
async fn risk_audit_internal_and_external_reduction_survive_restart() {
    for side in [1.0, -1.0] {
        let (mut e, b, path, now) = ef02_setup(side).await;
        *b.history.lock().unwrap() = Err(anyhow::anyhow!("429 history"));
        e.evaluate_exits_and_risk(now, true).await.unwrap();
        let exit_at = now + chrono::Duration::seconds(3);
        reduction_force_internal(&mut e, &b, exit_at, side, 1.0).await;
        assert_eq!(risk_audit_count(&e.conn), 1);
        let id: String = e
            .conn
            .query_row("SELECT trade_id FROM risk_decision_audit", [], |r| r.get(0))
            .unwrap();
        let original = db::load_risk_decision(&e.conn, &id).unwrap().unwrap();
        assert_eq!(
            original.commit_mode,
            db::RiskCommitMode::SameExecutionTransaction
        );
        assert_eq!(original.mode, db::RiskDecisionMode::Immediate);
        drop(e);
        e = RealTradingEngine::new(
            Arc::new(b.clone()),
            exit_residual_factor(),
            crate::pool::SqliteUniversePool,
            db::open_db(&path).unwrap(),
            &taud01_cfg(),
        )
        .await
        .unwrap();
        *b.history.lock().unwrap() = Ok(vec![
            ef_fill(now, true, side, 100.0, 2.0, 801),
            ef_fill(
                now,
                false,
                side,
                if side > 0.0 { 91.0 } else { 109.0 },
                1.0,
                802,
            ),
            reduction_internal_fill(exit_at, side, 1.0, 803),
        ]);
        e.evaluate_exits_and_risk(now + chrono::Duration::seconds(40), true)
            .await
            .unwrap();
        assert_eq!(risk_audit_count(&e.conn), 2);
        assert_eq!(
            db::load_risk_decision(&e.conn, &id).unwrap().unwrap(),
            original
        );
        assert_eq!(e.breaker.consecutive_losses, 7);
        drop(e);
        let _ = std::fs::remove_file(path);
    }
}
#[tokio::test]
async fn risk_audit_bound_scope_and_conflicting_execution_are_explicit() {
    let (mut e, b, _, _) = exit_residual_engine("risk-scope", 1.0, false, false, true, true).await;
    let scope = crate::cost_attribution::tests::input().scope;
    e.bind_cost_scope(scope.clone());
    b.inner
        .mids
        .lock()
        .unwrap()
        .insert("XYZ-ARM".into(), Price::new(96.0).unwrap());
    e.evaluate_exits_and_risk(exit_residual_now(), true)
        .await
        .unwrap();
    let id: String = e
        .conn
        .query_row("SELECT trade_id FROM risk_decision_audit", [], |r| r.get(0))
        .unwrap();
    let original = db::load_risk_decision(&e.conn, &id).unwrap().unwrap();
    assert_eq!(original.scope, db::RiskAuditScope::Bound(scope));
    let mut changed = original.clone();
    changed.trade.reason = "conflicting execution".into();
    assert!(db::store_risk_decision(&e.conn, &changed).is_err());
    assert_eq!(
        db::load_risk_decision(&e.conn, &id).unwrap().unwrap(),
        original
    );
}
#[tokio::test]
async fn risk_audit_oversized_or_digest_mismatch_is_an_error_not_missing() {
    let e = risk_audit_test_exit("risk-size").await;
    let id: String = e
        .conn
        .query_row("SELECT trade_id FROM risk_decision_audit", [], |r| r.get(0))
        .unwrap();
    e.conn
        .execute("UPDATE risk_decision_audit SET sha256='bad'", [])
        .unwrap();
    assert!(db::load_risk_decision(&e.conn, &id).is_err());
    e.conn
        .execute(
            "UPDATE risk_decision_audit SET payload=?1",
            ["x".repeat(1024 * 1024 + 1)],
        )
        .unwrap();
    assert!(db::load_risk_decision(&e.conn, &id).is_err());
}
