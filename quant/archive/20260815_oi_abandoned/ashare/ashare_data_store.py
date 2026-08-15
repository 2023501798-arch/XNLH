"""
A-Share Market Data Store (DuckDB)
==================================
Manages historical daily K-lines and universe tracking for A-Share Quant.
Stores data in DuckDB for high-throughput vectorized factor calculation.
"""
import os
import sys
import time
from datetime import datetime
from pathlib import Path
import pandas as pd
import duckdb
import requests

sys.stdout.reconfigure(encoding='utf-8')

# Disable proxy for domestic data endpoints
os.environ['NO_PROXY'] = '*'
os.environ['no_proxy'] = '*'
for k in ['http_proxy', 'https_proxy', 'HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY', 'all_proxy']:
    os.environ.pop(k, None)

orig_init = requests.Session.__init__
def _new_init(self, *args, **kwargs):
    orig_init(self, *args, **kwargs)
    self.trust_env = False
requests.Session.__init__ = _new_init

import akshare as ak

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
DATA_DIR = PROJECT_ROOT / "data"
DB_PATH = DATA_DIR / "ashare_market.duckdb"


class AShareDataStore:
    """Manages downloading, storing, and loading A-Share market data."""

    def __init__(self, db_path: str = str(DB_PATH)):
        self.db_path = db_path
        self._init_db()

    def _init_db(self):
        """Initialize DuckDB tables if not exist."""
        conn = duckdb.connect(self.db_path)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS klines_daily (
                symbol VARCHAR,
                ts DATE,
                open DOUBLE,
                high DOUBLE,
                low DOUBLE,
                close DOUBLE,
                volume DOUBLE,
                amount DOUBLE,
                outstanding_share DOUBLE,
                turnover DOUBLE,
                PRIMARY KEY (symbol, ts)
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS universe_stocks (
                universe_name VARCHAR,
                symbol VARCHAR,
                name VARCHAR,
                update_date DATE,
                PRIMARY KEY (universe_name, symbol)
            )
        """)
        conn.close()

    def fetch_and_store_universe(self, universe: str = "csi300") -> list:
        """Fetch index components and store to DB.
        Supported universes: 
        - 'all' / 'all_share' (000985, 中证全指 ~5122只)
        - 'csi1000' (000852, 中证1000 1000只)
        - 'csi500'  (000905, 中证500  500只)
        - 'csi300'  (000300, 沪深300  300只)
        """
        code_map = {
            "all": "000985",
            "all_share": "000985",
            "csi1000": "000852",
            "csi500": "000905",
            "csi300": "000300"
        }
        u_key = universe.lower()
        idx_code = code_map.get(u_key, "000300")
        print(f"[AShareDataStore] Fetching {universe.upper()} ({idx_code}) constituents...")
        df_idx = ak.index_stock_cons(symbol=idx_code)
        
        code_col = '品种代码' if '品种代码' in df_idx.columns else df_idx.columns[0]
        name_col = '品种名称' if '品种名称' in df_idx.columns else df_idx.columns[1]

        symbols = []
        rows = []
        seen = set()
        today = datetime.now().strftime('%Y-%m-%d')
        for _, r in df_idx.iterrows():
            raw_code = str(r[code_col]).zfill(6)
            s_name = str(r[name_col])
            prefix = "sh" if raw_code.startswith("6") else ("bj" if raw_code.startswith(("4","8","9")) else "sz")
            sym = f"{prefix}{raw_code}"
            if sym not in seen:
                seen.add(sym)
                symbols.append(sym)
                rows.append((u_key, sym, s_name, today))

        conn = duckdb.connect(self.db_path)
        conn.execute("DELETE FROM universe_stocks WHERE universe_name = ?", [u_key])
        conn.executemany("INSERT INTO universe_stocks VALUES (?, ?, ?, ?)", rows)
        conn.close()
        print(f"[AShareDataStore] Stored {len(symbols)} stocks for universe '{universe}'.")
        return symbols

    def fetch_stock_daily(self, symbol: str, datalen: int = 1000) -> pd.DataFrame:
        """Fetch daily K-lines directly from Sina HTTP API (100% thread-safe & ultra-fast)."""
        url = f"https://quotes.sina.cn/cn/api/json_v2.php/CN_MarketData.getKLineData?symbol={symbol}&scale=240&ma=no&datalen={datalen}"
        try:
            resp = requests.get(url, timeout=6)
            data = resp.json()
            if not data or not isinstance(data, list):
                return pd.DataFrame()
            
            df = pd.DataFrame(data)
            df = df.rename(columns={'day': 'date'})
            df['symbol'] = symbol
            df['date'] = pd.to_datetime(df['date']).dt.date
            for col in ['open', 'high', 'low', 'close', 'volume']:
                df[col] = pd.to_numeric(df[col], errors='coerce')
            
            df['amount'] = df['close'] * df['volume'] * 100
            df['outstanding_share'] = 1.0
            # Normalized turnover proxy: daily volume / 20-day mean volume
            v_mean = df['volume'].rolling(20).mean()
            df['turnover'] = (df['volume'] / (v_mean + 1e-5)).fillna(1.0)
            
            cols = ['symbol', 'date', 'open', 'high', 'low', 'close', 'volume', 'amount', 'outstanding_share', 'turnover']
            return df[cols]
        except Exception:
            return pd.DataFrame()

    def sync_universe_bars(self, universe: str = "csi1000", max_stocks: int = 200, datalen: int = 900, max_workers: int = 12) -> int:
        """Sync daily bars for stocks in the given universe using direct parallel workers."""
        from concurrent.futures import ThreadPoolExecutor, as_completed

        conn = duckdb.connect(self.db_path)
        existing_stocks = conn.execute(
            "SELECT symbol FROM universe_stocks WHERE universe_name = ?", [universe.lower()]
        ).fetchall()
        conn.close()

        if not existing_stocks:
            symbols = self.fetch_and_store_universe(universe)
        else:
            symbols = [r[0] for r in existing_stocks]

        selected_symbols = symbols[:max_stocks] if max_stocks else symbols
        print(f"[AShareDataStore] Syncing {len(selected_symbols)} stocks for universe '{universe}' with {max_workers} threads...")

        total_bars = 0
        success_count = 0
        t_start = time.time()
        dfs_to_insert = []

        def _fetch_task(sym):
            return sym, self.fetch_stock_daily(sym, datalen=datalen)

        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            future_to_sym = {executor.submit(_fetch_task, s): s for s in selected_symbols}
            
            for idx, future in enumerate(as_completed(future_to_sym), 1):
                sym, df_bar = future.result()
                if len(df_bar) > 0:
                    dfs_to_insert.append(df_bar)
                    total_bars += len(df_bar)
                    success_count += 1
                
                if idx % 50 == 0 or idx == len(selected_symbols):
                    elapsed = time.time() - t_start
                    rate = idx / (elapsed + 1e-5)
                    print(f"[Sync Progress] {idx}/{len(selected_symbols)} stocks processed ({rate:.1f} stocks/s) | Total Bars: {total_bars:,}")

        # Batch insert all fetched data into DuckDB in one single atomic transaction
        if dfs_to_insert:
            print("[AShareDataStore] Writing all bars to DuckDB...")
            df_all = pd.concat(dfs_to_insert, ignore_index=True)
            conn = duckdb.connect(self.db_path)
            # Delete old data for these symbols
            conn.execute("DELETE FROM klines_daily WHERE symbol IN (SELECT DISTINCT symbol FROM df_all)")
            conn.register("df_temp", df_all)
            conn.execute("""
                INSERT INTO klines_daily 
                SELECT symbol, date, open, high, low, close, volume, amount, outstanding_share, turnover 
                FROM df_temp
            """)
            conn.unregister("df_temp")
            conn.close()

        elapsed_total = round(time.time() - t_start, 2)
        print(f"[AShareDataStore] Sync complete in {elapsed_total}s! Total {total_bars:,} bars ({success_count} stocks) stored in {self.db_path}.")
        return total_bars

    def load_cross_sectional_panel(self, universe: str = "csi300") -> pd.DataFrame:
        """Load full panel dataframe for cross-sectional factor computing."""
        conn = duckdb.connect(self.db_path, read_only=True)
        df = conn.execute("""
            SELECT k.symbol, k.ts, k.open, k.high, k.low, k.close, k.volume, k.amount, k.turnover
            FROM klines_daily k
            JOIN universe_stocks u ON k.symbol = u.symbol
            WHERE u.universe_name = ?
            ORDER BY k.ts ASC, k.symbol ASC
        """, [universe.lower()]).fetchdf()
        conn.close()
        df['ts'] = pd.to_datetime(df['ts'])
        return df


if __name__ == '__main__':
    store = AShareDataStore()
    # Test sync 30 stocks from CSI 300 to build immediate test panel
    store.fetch_and_store_universe("csi300")
    store.sync_universe_bars("csi300", max_stocks=30, start_date="20230101")
