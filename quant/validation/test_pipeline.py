"""
Pipeline 校准测试
================
验证 Pipeline 自身是否可信：
1. 随机数应该 REJECT
2. 未来函数应该 PROCEED
3. 经典因子应该弱 PASS
4. 噪声应该 REJECT

用法:
    cd D:/XNLH/quant
    python validation/test_pipeline.py
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')

import numpy as np
import pandas as pd
from validation.pipeline import validate_alpha


def make_ohlcv(n=5000, seed=42):
    """生成模拟 OHLCV 数据。"""
    np.random.seed(seed)
    dates = pd.date_range('2020-01-01', periods=n, freq='4h')
    price = 100 * np.cumprod(1 + np.random.normal(0, 0.01, n))
    df = pd.DataFrame({
        'timestamp': dates,
        'symbol': 'TEST',
        'open': price * (1 + np.random.uniform(-0.005, 0.005, n)),
        'high': price * (1 + np.random.uniform(0, 0.02, n)),
        'low': price * (1 - np.random.uniform(0, 0.02, n)),
        'close': price,
        'vol': np.random.uniform(1000, 10000, n),
    })
    return df


def make_orderbook(n=5000, seed=42):
    """生成模拟 orderbook 数据。"""
    np.random.seed(seed)
    dates = pd.date_range('2026-01-01', periods=n, freq='10s')
    price = 60000 * np.cumprod(1 + np.random.normal(0, 0.0001, n))
    df = pd.DataFrame({
        'timestamp': dates,
        'symbol': 'BTC/USDT:USDT',
        'last_price': price,
        'bid': price * 0.9999,
        'ask': price * 1.0001,
        'spread': price * 0.0002,
        'imbalance': np.random.normal(0, 0.3, n),
        'bid_wall_20': np.random.uniform(100, 500, n),
        'ask_wall_20': np.random.uniform(100, 500, n),
    })
    return df


def test_random_should_reject():
    """Test 1: 随机数据应该 REJECT。"""
    print("\n" + "=" * 60)
    print("  TEST 1: Random Alpha → should REJECT")
    print("=" * 60)

    r = validate_alpha(
        name='test_random',
        feature_fn=lambda df: pd.Series(np.random.normal(0, 1, len(df)), index=df.index),
        data_path='D:/XNLH/data/market_data.duckdb',
        data_type='ohlcv',
        symbols=['BTC-USDT-SWAP'],
        bar='4H',
    )

    passed = r['decision'] == 'REJECT'
    print(f"\nResult: {'✅ CORRECT' if passed else '❌ WRONG'} (expected REJECT, got {r['decision']})")
    return passed


def test_future_should_proceed():
    """Test 2: 未来函数应该 PROCEED（IC 超高）。"""
    print("\n" + "=" * 60)
    print("  TEST 2: Future Alpha → should PROCEED (or have very high IC)")
    print("=" * 60)

    r = validate_alpha(
        name='test_future',
        feature_fn=lambda df: df['close'].pct_change(6).shift(-6) if 'close' in df.columns else df['last_price'].pct_change(6).shift(-6),
        data_path='D:/XNLH/data/market_data.duckdb',
        data_type='ohlcv',
        symbols=['BTC-USDT-SWAP'],
        bar='4H',
    )

    # 未来函数应该有很高的 IC
    ic = r.get('tests', {}).get('ic', {}).get('ic', 0)
    passed = abs(ic) > 0.5
    print(f"\nResult: {'✅ CORRECT' if passed else '❌ WRONG'} (IC should be > 0.5, got {ic:.4f})")
    return passed


def test_known_good_should_weakly_pass():
    """Test 3: 经典 12M Momentum 应该弱 PASS。"""
    print("\n" + "=" * 60)
    print("  TEST 3: 12M Momentum → should weakly PASS")
    print("=" * 60)

    r = validate_alpha(
        name='test_momentum_12m',
        feature_fn=lambda df: df['close'].pct_change(720),  # 12M in 4H bars
        data_path='D:/XNLH/data/market_data.duckdb',
        data_type='ohlcv',
        symbols=['BTC-USDT-SWAP'],
        bar='4H',
    )

    ic = r.get('tests', {}).get('ic', {}).get('ic', 0)
    # 经典 momentum 应该有弱 IC
    passed = abs(ic) > 0.01
    print(f"\nResult: {'✅ CORRECT' if passed else '❌ WRONG'} (IC should be > 0.01, got {ic:.4f})")
    return passed


def test_noise_should_reject():
    """Test 4: 纯噪声应该 REJECT。"""
    print("\n" + "=" * 60)
    print("  TEST 4: Noise → should REJECT")
    print("=" * 60)

    np.random.seed(99)
    r = validate_alpha(
        name='test_noise',
        feature_fn=lambda df: pd.Series(np.random.uniform(0, 1, len(df)), index=df.index),
        data_path='D:/XNLH/data/market_data.duckdb',
        data_type='ohlcv',
        symbols=['BTC-USDT-SWAP'],
        bar='4H',
    )

    passed = r['decision'] == 'REJECT'
    print(f"\nResult: {'✅ CORRECT' if passed else '❌ WRONG'} (expected REJECT, got {r['decision']})")
    return passed


def main():
    print("=" * 60)
    print("  Pipeline Calibration Tests")
    print("=" * 60)

    results = []
    results.append(('Random → REJECT', test_random_should_reject()))
    results.append(('Future → PROCEED', test_future_should_proceed()))
    results.append(('Momentum → weak PASS', test_known_good_should_weakly_pass()))
    results.append(('Noise → REJECT', test_noise_should_reject()))

    print("\n" + "=" * 60)
    print("  SUMMARY")
    print("=" * 60)
    all_pass = True
    for name, passed in results:
        status = "✅ PASS" if passed else "❌ FAIL"
        print(f"  {status}  {name}")
        if not passed:
            all_pass = False

    print()
    if all_pass:
        print("  Pipeline is CALIBRATED ✅")
    else:
        print("  Pipeline needs adjustment ❌")
    print("=" * 60)


if __name__ == '__main__':
    main()
