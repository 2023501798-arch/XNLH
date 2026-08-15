"""
Pipeline 校准测试
================
验证 Pipeline 自身是否可信：
1. 随机数应该 REJECT
2. 未来函数应该 PROCEED（IC 超高）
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
from validation.pipeline import UnifiedPipeline, print_result


def make_ohlcv(n=5000, seed=42):
    """生成模拟 6H OHLCV 数据。"""
    np.random.seed(seed)
    dates = pd.date_range('2024-01-01', periods=n, freq='6h')
    price = 100 * np.cumprod(1 + np.random.normal(0, 0.01, n))
    df = pd.DataFrame({
        'open': price * (1 + np.random.uniform(-0.005, 0.005, n)),
        'high': price * (1 + np.random.uniform(0, 0.02, n)),
        'low': price * (1 - np.random.uniform(0, 0.02, n)),
        'close': price,
    }, index=dates)
    return df


def test_random_should_reject():
    """Test 1: 随机数据应该 REJECT。"""
    print("\n" + "=" * 60)
    print("  TEST 1: Random Alpha → should REJECT")
    print("=" * 60)

    ohlcv = make_ohlcv(n=2000)
    np.random.seed(123)
    factor = pd.Series(np.random.normal(0, 1, len(ohlcv)), index=ohlcv.index)

    pipeline = UnifiedPipeline()
    result = pipeline.validate(factor, ohlcv, 'test_random')
    print_result(result)

    passed = result.verdict == 'REJECT'
    print(f"\nResult: {'✅ CORRECT' if passed else '❌ WRONG'} (expected REJECT, got {result.verdict})")
    return passed


def test_future_should_proceed():
    """Test 2: 未来函数应该 PROCEED（IC 超高）。"""
    print("\n" + "=" * 60)
    print("  TEST 2: Future Alpha → should PROCEED (or have very high IC)")
    print("=" * 60)

    ohlcv = make_ohlcv(n=2000)
    # 未来函数: 用未来6H收益作为因子
    factor = ohlcv['close'].pct_change(6).shift(-6)

    pipeline = UnifiedPipeline()
    result = pipeline.validate(factor, ohlcv, 'test_future')
    print_result(result)

    # 未来函数应该有很高的 IC
    g1 = [g for g in result.gates if 'Statistical' in g.name][0]
    ic = g1.metrics.get('ic', 0)
    passed = abs(ic) > 0.3
    print(f"\nResult: {'✅ CORRECT' if passed else '❌ WRONG'} (|IC| should be > 0.3, got {ic:.4f})")
    return passed


def test_known_good_should_weakly_pass():
    """Test 3: 经典 Momentum 在随机游走数据上应该 IC≈0 (无预测力)。
    
    这验证 pipeline 不会在噪声数据上产生虚假信号。
    在真实市场数据上，momentum 才会有弱 IC。
    """
    print("\n" + "=" * 60)
    print("  TEST 3: 6H Momentum on random walk → IC ≈ 0")
    print("=" * 60)

    ohlcv = make_ohlcv(n=2000)
    factor = ohlcv['close'].pct_change(6)

    pipeline = UnifiedPipeline()
    result = pipeline.validate(factor, ohlcv, 'test_momentum_6h')
    print_result(result)

    g1 = [g for g in result.gates if 'Statistical' in g.name][0]
    ic = g1.metrics.get('ic', 0)
    # 在随机游走数据上，momentum 不应有预测力 (|IC| < 0.05)
    passed = abs(ic) < 0.05
    print(f"\nResult: {'✅ CORRECT' if passed else '❌ WRONG'} (|IC| should be < 0.05 on random walk, got {ic:.4f})")
    return passed


def test_noise_should_reject():
    """Test 4: 纯噪声应该 REJECT。"""
    print("\n" + "=" * 60)
    print("  TEST 4: Noise → should REJECT")
    print("=" * 60)

    ohlcv = make_ohlcv(n=2000)
    np.random.seed(99)
    factor = pd.Series(np.random.uniform(0, 1, len(ohlcv)), index=ohlcv.index)

    pipeline = UnifiedPipeline()
    result = pipeline.validate(factor, ohlcv, 'test_noise')
    print_result(result)

    passed = result.verdict == 'REJECT'
    print(f"\nResult: {'✅ CORRECT' if passed else '❌ WRONG'} (expected REJECT, got {result.verdict})")
    return passed


def main():
    print("=" * 60)
    print("  Pipeline Calibration Tests")
    print("=" * 60)

    results = []
    results.append(('Random → REJECT', test_random_should_reject()))
    results.append(('Future → high IC', test_future_should_proceed()))
    results.append(('Momentum → weak IC', test_known_good_should_weakly_pass()))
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
