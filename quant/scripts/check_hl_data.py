import json
import sqlite3

def check():
    with open('quant/data/hl_meta.json', 'r') as f:
        meta_data = json.load(f)
    
    symbols_meta = meta_data.get('symbols', {})
    
    conn = sqlite3.connect('quant/data/hyperliquid_1h.db')
    c = conn.cursor()
    
    c.execute('SELECT DISTINCT symbol FROM ohlcv_1h')
    db_symbols = [r[0] for r in c.fetchall()]
    
    c.execute('SELECT COUNT(*) FROM ohlcv_1h')
    total_bars = c.fetchone()[0]
    
    c.execute('SELECT MIN(ts), MAX(ts) FROM ohlcv_1h')
    min_ts, max_ts = c.fetchone()
    
    print("=== 数据库宏观现状 ===")
    print(f"总 K 线数: {total_bars:,}")
    print(f"落库标的数: {len(db_symbols)}")
    print(f"时间跨度 (ms): {min_ts} -> {max_ts}")
    
    # 分类统计
    db_cat_counts = {}
    db_dex_counts = {}
    unmapped = []
    
    for s in db_symbols:
        if s in symbols_meta:
            cat = symbols_meta[s].get('category', 'unknown')
            dex = symbols_meta[s].get('dex', 'unknown')
        else:
            cat = 'unmapped'
            dex = 'unmapped'
            unmapped.append(s)
        db_cat_counts[cat] = db_cat_counts.get(cat, 0) + 1
        db_dex_counts[dex] = db_dex_counts.get(dex, 0) + 1
        
    print("\n=== 数据库内标的的资产分类分布 ===")
    for cat, cnt in sorted(db_cat_counts.items(), key=lambda x: -x[1]):
        print(f"  - {cat:15s}: {cnt:3d} 只标的")
        
    print("\n=== 数据库内标的的 DEX 归属分布 ===")
    for dex, cnt in sorted(db_dex_counts.items(), key=lambda x: -x[1]):
        print(f"  - DEX {dex:10s}: {cnt:3d} 只标的")
        
    if unmapped:
        print(f"未在 hl_meta.json 匹配的标的 ({len(unmapped)}): {unmapped[:5]}")
    else:
        print("\n所有库内标的 100% 存在于 hl_meta.json 元数据映射中，0 漏配！")

    # 抽样检验各类别的标的
    print("\n=== 各类别落库标的样本与 K 线深度 ===")
    for cat in ['crypto', 'hip2_stock', 'builder_dex']:
        sample_syms = [s for s in db_symbols if symbols_meta.get(s, {}).get('category') == cat][:3]
        print(f"[{cat}]")
        for sym in sample_syms:
            c.execute('SELECT COUNT(*), MIN(ts), MAX(ts) FROM ohlcv_1h WHERE symbol = ?', (sym,))
            cnt, s_min, s_max = c.fetchone()
            api_name = symbols_meta[sym].get('api_name')
            print(f"  - 内部名: {sym:15s} | API原生名: {api_name:15s} | K线数: {cnt:5d} 根 | 杠杆: {symbols_meta[sym].get('max_leverage')}x")

    print("\n=== 主流加密标的 (BTC/ETH/SOL) 检索 ===")
    for sym in ['BTC', 'ETH', 'SOL']:
        c.execute('SELECT COUNT(*), MIN(ts), MAX(ts) FROM ohlcv_1h WHERE symbol = ?', (sym,))
        cnt, s_min, s_max = c.fetchone()
        print(f"  - {sym:5s}: K线数={cnt} 根, 区间={s_min} -> {s_max}")

    # 检查主键冲突或重复
    c.execute('SELECT symbol, ts, COUNT(*) FROM ohlcv_1h GROUP BY symbol, ts HAVING COUNT(*) > 1 LIMIT 5')
    dupes = c.fetchall()
    print(f"\n=== 重复 K 线检查 (symbol, ts 唯一性) ===")
    print(f"  重复项数: {len(dupes)} (预期 0)")

if __name__ == '__main__':
    check()
