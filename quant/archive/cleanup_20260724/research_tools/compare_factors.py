"""比较oi_val_chg_6h和oi_val_chg_24h因子的回测结果"""
import sqlite3
import pandas as pd
import numpy as np
from scipy import stats

def load_data(db_path):
    """加载数据"""
    conn = sqlite3.connect(db_path)
    
    # 加载OI数据
    oi = pd.read_sql("""
        SELECT ts, symbol, oi_value 
        FROM open_interest 
        WHERE symbol IN ('BTC', 'ETH', 'ZEC')
        ORDER BY ts
    """, conn)
    oi['ts'] = pd.to_datetime(oi['ts'])
    
    # 加载价格数据
    price = pd.read_sql("""
        SELECT ts, symbol, close 
        FROM ohlcv_1h 
        WHERE symbol IN ('BTC-USDT-SWAP', 'ETH-USDT-SWAP', 'ZEC-USDT-SWAP')
        ORDER BY ts
    """, conn)
    price['ts'] = pd.to_datetime(price['ts'])
    
    conn.close()
    return oi, price

def compute_factors(oi, price):
    """计算因子"""
    results = []
    
    symbols = ['BTC', 'ETH', 'ZEC']
    
    for symbol in symbols:
        # 获取OI数据
        oi_sym = oi[oi['symbol'] == symbol].set_index('ts')
        
        # 获取价格数据
        price_sym = price[price['symbol'] == f'{symbol}-USDT-SWAP'].set_index('ts')
        
        if len(oi_sym) < 200 or len(price_sym) < 200:
            continue
        
        # 合并数据
        merged = oi_sym.join(price_sym, how='inner', lsuffix='_oi', rsuffix='_price')
        merged = merged.rename(columns={'oi_value': 'oi', 'close': 'price'})
        
        if len(merged) < 200:
            continue
        
        # 计算因子
        merged['oi_val_chg_6h'] = merged['oi'].pct_change(6)
        merged['oi_val_chg_24h'] = merged['oi'].pct_change(24)
        
        # 计算未来收益
        merged['fwd_6h'] = merged['price'].pct_change(6).shift(-6)
        merged['fwd_24h'] = merged['price'].pct_change(24).shift(-24)
        
        # 去除NaN
        merged = merged.dropna()
        
        if len(merged) < 100:
            continue
        
        results.append({
            'symbol': symbol,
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
    db_path = '/opt/xnlh/data/alpha_os.db'
    print(f'\nLoading data from {db_path}...')
    oi, price = load_data(db_path)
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

if __name__ == '__main__':
    main()
