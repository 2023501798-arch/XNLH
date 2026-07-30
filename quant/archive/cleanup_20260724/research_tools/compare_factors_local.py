"""比较oi_val_chg_6h和oi_val_chg_24h因子的回测结果（本地运行）"""
import sqlite3
import pandas as pd
import numpy as np
from scipy import stats

def load_data():
    """加载本地数据"""
    # 加载价格数据（clean_data.db）
    price_conn = sqlite3.connect('D:/XNLH/data/clean_data.db')
    price = pd.read_sql("""
        SELECT ts, symbol, open, high, low, close, volume
        FROM ohlc_1h
        WHERE symbol IN ('BTC-USDT-SWAP', 'ETH-USDT-SWAP', 'ZEC-USDT-SWAP')
        ORDER BY ts
    """, price_conn)
    price['ts'] = pd.to_datetime(price['ts'])
    price_conn.close()
    
    # 加载OI数据（alpha_os.db）
    oi_conn = sqlite3.connect('D:/XNLH/data/alpha_os.db')
    oi = pd.read_sql("""
        SELECT ts, symbol, oi_value
        FROM open_interest
        ORDER BY ts
    """, oi_conn)
    oi['ts'] = pd.to_datetime(oi['ts'])
    oi_conn.close()
    
    return oi, price

def compute_factors(oi, price):
    """计算因子"""
    results = []
    
    # 映射symbol（只比较有OI数据的币种）
    symbol_map = {
        'ETH-USDT-SWAP': 'ETH',
        'ZEC-USDT-SWAP': 'ZEC',
    }
    
    for price_sym, oi_sym in symbol_map.items():
        # 获取价格数据
        price_sym_data = price[price['symbol'] == price_sym].set_index('ts')
        
        # 获取OI数据
        oi_sym_data = oi[oi['symbol'] == oi_sym].set_index('ts')
        
        if len(price_sym_data) < 200 or len(oi_sym_data) < 200:
            print(f'Insufficient data for {oi_sym}: price={len(price_sym_data)}, oi={len(oi_sym_data)}')
            continue
        
        # 合并数据
        merged = price_sym_data.join(oi_sym_data, how='inner', lsuffix='_price', rsuffix='_oi')
        merged = merged.rename(columns={'close': 'price', 'oi_value': 'oi'})
        
        if len(merged) < 200:
            print(f'Insufficient merged data for {oi_sym}: {len(merged)}')
            continue
        
        print(f'{oi_sym}: {len(merged)} rows ({merged.index[0]} to {merged.index[-1]})')
        
        # 计算因子
        merged['oi_val_chg_6h'] = merged['oi'].pct_change(6)
        merged['oi_val_chg_24h'] = merged['oi'].pct_change(24)
        
        # 计算未来收益
        merged['fwd_6h'] = merged['price'].pct_change(6).shift(-6)
        merged['fwd_24h'] = merged['price'].pct_change(24).shift(-24)
        
        # 去除NaN
        merged = merged.dropna()
        
        if len(merged) < 100:
            print(f'Insufficient clean data for {oi_sym}: {len(merged)}')
            continue
        
        results.append({
            'symbol': oi_sym,
            'data': merged
        })
    
    return results

def validate_factor(factor_vals, fwd_vals, name):
    """验证单个因子"""
    if len(factor_vals) < 100:
        return None
    
    # IC
    ic, p = stats.spearmanr(factor_vals, fwd_vals)
    
    # IR
    window = 100
    rolling_ics = []
    for i in range(window, len(factor_vals)):
        chunk_factor = factor_vals.iloc[i-window:i]
        chunk_fwd = fwd_vals.iloc[i-window:i]
        if len(chunk_factor) >= 50:
            ric, _ = stats.spearmanr(chunk_factor, chunk_fwd)
            rolling_ics.append(ric)
    
    if rolling_ics:
        ic_mean = np.mean(rolling_ics)
        ic_std = np.std(rolling_ics)
        ir = ic_mean / ic_std if ic_std > 0 else 0
    else:
        ir = 0
    
    # 分位收益
    try:
        df = pd.DataFrame({'factor': factor_vals, 'fwd': fwd_vals})
        df['q'] = pd.qcut(df['factor'], 5, labels=False, duplicates='drop')
        q_ret = df.groupby('q')['fwd'].mean()
        spread = q_ret.iloc[-1] - q_ret.iloc[0] if len(q_ret) >= 2 else 0
        monotonic = all(q_ret.iloc[i] <= q_ret.iloc[i+1] for i in range(len(q_ret)-1))
    except:
        spread = 0
        monotonic = False
    
    return {
        'name': name,
        'ic': ic,
        'p': p,
        'ir': ir,
        'spread': spread,
        'monotonic': monotonic,
        'n': len(factor_vals),
    }

def main():
    print('='*80)
    print('FACTOR COMPARISON: oi_val_chg_6h vs oi_val_chg_24h')
    print('='*80)
    
    # 加载数据
    print('\nLoading local data...')
    oi, price = load_data()
    print(f'OI data: {len(oi)} rows')
    print(f'Price data: {len(price)} rows')
    
    # 计算因子
    print('\nComputing factors...')
    results = compute_factors(oi, price)
    
    # 验证因子
    print('\n' + '='*80)
    print('RESULTS')
    print('='*80)
    
    all_results = []
    
    for r in results:
        symbol = r['symbol']
        data = r['data']
        
        print(f'\n--- {symbol} ---')
        
        # 验证oi_val_chg_6h
        r6 = validate_factor(data['oi_val_chg_6h'], data['fwd_6h'], f'{symbol}_oi_val_chg_6h')
        if r6:
            all_results.append(r6)
            sig = '***' if r6['p'] < 0.01 else '**' if r6['p'] < 0.05 else '*' if r6['p'] < 0.1 else ''
            print(f"  oi_val_chg_6h:  IC={r6['ic']:+.4f} IR={r6['ir']:+.4f} p={r6['p']:.4f} spread={r6['spread']:+.4f} {sig}")
        
        # 验证oi_val_chg_24h
        r24 = validate_factor(data['oi_val_chg_24h'], data['fwd_24h'], f'{symbol}_oi_val_chg_24h')
        if r24:
            all_results.append(r24)
            sig = '***' if r24['p'] < 0.01 else '**' if r24['p'] < 0.05 else '*' if r24['p'] < 0.1 else ''
            print(f"  oi_val_chg_24h: IC={r24['ic']:+.4f} IR={r24['ir']:+.4f} p={r24['p']:.4f} spread={r24['spread']:+.4f} {sig}")
    
    # 汇总
    if all_results:
        print('\n' + '='*80)
        print('SUMMARY')
        print('='*80)
        
        df_results = pd.DataFrame(all_results)
        
        # 按因子类型分组
        for factor_type in ['oi_val_chg_6h', 'oi_val_chg_24h']:
            subset = df_results[df_results['name'].str.contains(factor_type)]
            if len(subset) > 0:
                avg_ic = subset['ic'].mean()
                avg_ir = subset['ir'].mean()
                sig_count = (subset['p'] < 0.05).sum()
                print(f'\n{factor_type}:')
                print(f'  Average IC: {avg_ic:+.4f}')
                print(f'  Average IR: {avg_ir:+.4f}')
                print(f'  Significant (p<0.05): {sig_count}/{len(subset)}')
    else:
        print('\nNo results to summarize')

if __name__ == '__main__':
    main()
