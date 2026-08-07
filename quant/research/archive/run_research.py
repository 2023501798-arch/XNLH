"""
Research Tools Runner
=====================
Run different research analyses.
"""
import sys
sys.path.insert(0, 'D:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')

import argparse


def main():
    parser = argparse.ArgumentParser(description='XNLH Research Tools')
    parser.add_argument('tool', choices=[
        'behavioral',
        'behavioral_deep',
        'behavioral_all',
        'time_strategy',
        'validate_oi',
        'validate_oi_v2',
        'validate_oi_final',
        'validate_factors',
        'backtest_5min',
    ], help='Research tool to run')

    parser.add_argument('--symbol', default='BTCUSDT', help='Symbol to analyze')
    parser.add_argument('--start', default='2024-01-01', help='Start date')

    args = parser.parse_args()

    if args.tool == 'behavioral':
        from research.behavioral_patterns import load_btc_hourly, analyze_hour_of_day, analyze_day_of_week, analyze_session_returns, analyze_fear_greed_patterns, analyze_volume_patterns

        print('Loading data...')
        df = load_btc_hourly(args.start)
        print(f'Data: {len(df)} rows')

        analyze_hour_of_day(df)
        analyze_day_of_week(df)
        analyze_session_returns(df)
        analyze_fear_greed_patterns(df)
        analyze_volume_patterns(df)

    elif args.tool == 'behavioral_deep':
        from research.behavioral_deep import load_multi_coin, analyze_momentum_reversal, analyze_volatility_clustering, analyze_intraday_patterns, analyze_lead_lag, analyze_regime_transitions

        print('Loading data...')
        data = load_multi_coin(args.start)
        print(f'Loaded {len(data)} coins')

        analyze_momentum_reversal(data['BTC'], 'BTC')
        analyze_volatility_clustering(data['BTC'], 'BTC')
        analyze_intraday_patterns(data['BTC'], 'BTC')
        analyze_lead_lag(data)
        analyze_regime_transitions(data['BTC'], 'BTC')

    elif args.tool == 'behavioral_all':
        from research.behavioral_comprehensive import load_btc, study_mean_reversion, study_hourly_edge, study_volatility_timing, study_volume_price_divergence, study_consecutive_patterns, study_open_close_patterns

        print('Loading data...')
        df = load_btc(args.start)
        print(f'Data: {len(df)} rows')

        study_mean_reversion(df)
        study_hourly_edge(df)
        study_volatility_timing(df)
        study_volume_price_divergence(df)
        study_consecutive_patterns(df)
        study_open_close_patterns(df)

    elif args.tool == 'time_strategy':
        from research.time_based_strategy import load_data, analyze_hourly_returns, find_best_combinations, test_time_strategy

        print('Loading data...')
        df = load_data(args.start)
        print(f'Data: {len(df)} rows')

        analyze_hourly_returns(df)
        find_best_combinations(df)
        test_time_strategy(df, 4, 0, 'Strategy: Buy 4:00, Sell 0:00')
        test_time_strategy(df, 3, 20, 'Strategy: Buy 3:00, Sell 20:00')

    elif args.tool == 'validate_oi':
        from research.validate_oi_factor import main as validate_main
        validate_main()

    elif args.tool == 'validate_oi_v2':
        from research.validate_oi_factor_v2 import main as validate_main
        validate_main()

    elif args.tool == 'validate_oi_final':
        from research.validate_oi_final import main as validate_main
        validate_main()

    elif args.tool == 'validate_factors':
        from research.validate_factors import main as validate_main
        validate_main()

    elif args.tool == 'backtest_5min':
        from research.ob_5min_backtest_v3 import main as backtest_main
        backtest_main()


if __name__ == '__main__':
    main()
