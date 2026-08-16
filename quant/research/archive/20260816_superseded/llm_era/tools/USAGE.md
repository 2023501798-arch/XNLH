# Research Tools Usage

## Quick Start

```bash
cd D:/XNLH/quant

# Run behavioral analysis
python research/tools/run_research.py behavioral

# Run deep behavioral analysis
python research/tools/run_research.py behavioral_deep

# Run comprehensive behavioral analysis
python research/tools/run_research.py behavioral_all

# Run time-based strategy research
python research/tools/run_research.py time_strategy

# Run OI factor validation
python research/tools/run_research.py validate_oi

# Run5min backtest
python research/tools/run_research.py backtest_5min
```

## Individual Tools

### Behavioral Analysis

```bash
# Basic patterns
python research/tools/behavioral_patterns.py

# Deep patterns
python research/tools/behavioral_deep.py

# Comprehensive patterns
python research/tools/behavioral_comprehensive.py

# Time-based strategy
python research/tools/time_based_strategy.py
```

### Factor Validation

```bash
# OI factor v1
python research/tools/validate_oi_factor.py

# OI factor v2
python research/tools/validate_oi_factor_v2.py

# OI factor final
python research/tools/validate_oi_final.py

# General factors
python research/tools/validate_factors.py
```

### Backtest

```bash
#5min vs hourly comparison
python research/tools/ob_5min_backtest.py

# Corrected version
python research/tools/ob_5min_backtest_v2.py

# No look-ahead bias
python research/tools/ob_5min_backtest_v3.py
```

## Data Sources

| Database | Content |
|----------|---------|
| clean_data.db | Binance OHLCV (1H) |
| okx_klines.db | OKX OHLCV (1H) |
| binance_metrics.db | Binance OI (5min) |
| binance_ls_ratio.db | Long/Short ratio |
| funding_binance.db | Funding rate |
| fng.db | Fear & Greed Index |

## Key Findings

### Behavioral Patterns

1. **Mean Reversion**: BTC is a mean reversion market
2. **Time Effect**: Best entry at3-4:00 UTC (11-12 Beijing)
3. **Volume**: High volume up = reliable, low volume up = fake
4. **Volatility**: Clusters, high vol persists
5. **Cross-asset**: No lead-lag, BTC doesn't predict alts

### OI Factor

- Factor: oi_val_chg_24h
- Signal: Pulse at20% threshold
- Backtest: +200x over2.5 years
- Shadow: Validating now
