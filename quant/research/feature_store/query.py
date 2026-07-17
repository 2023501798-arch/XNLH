"""
Feature Store Query API
========================
Simple API for strategies to read features.

Usage:
    from research.feature_store.query import FeatureStore

    fs = FeatureStore()
    df = fs.get('BTC-USDT-SWAP', ['ret_6h', 'rsi_14', 'vol_ratio_24h'])
    df = fs.get_since('BTC-USDT-SWAP', ['ema_20_dist'], '2026-06-01')
"""
import sqlite3, pandas as pd
from research.feature_store.schema import DB_PATH, get_conn


class FeatureStore:
    def __init__(self, db_path=None):
        self.db_path = db_path or DB_PATH

    def _conn(self):
        return sqlite3.connect(self.db_path)

    def get(self, symbol, features, start=None, end=None):
        """
        Get features for a symbol as a DataFrame.

        Args:
            symbol: e.g., 'BTC-USDT-SWAP'
            features: list of feature names, e.g., ['ret_6h', 'rsi_14']
            start: optional start timestamp
            end: optional end timestamp

        Returns:
            DataFrame indexed by timestamp, columns = feature names
        """
        if isinstance(features, str):
            features = [features]

        conn = self._conn()
        placeholders = ','.join(['?' for _ in features])
        sql = f"""
            SELECT timestamp, feature, value FROM features
            WHERE symbol=? AND feature IN ({placeholders})
        """
        params = [symbol] + features
        if start:
            sql += " AND timestamp >= ?"
            params.append(start)
        if end:
            sql += " AND timestamp <= ?"
            params.append(end)
        sql += " ORDER BY timestamp"

        rows = conn.execute(sql, params).fetchall()
        conn.close()

        if not rows:
            return pd.DataFrame()

        df = pd.DataFrame(rows, columns=['timestamp', 'feature', 'value'])
        df['timestamp'] = pd.to_datetime(df['timestamp'])
        pivot = df.pivot(index='timestamp', columns='feature', values='value')
        return pivot

    def get_latest(self, symbol, features):
        """Get the latest value for each feature."""
        if isinstance(features, str):
            features = [features]

        conn = self._conn()
        results = {}
        for feat in features:
            row = conn.execute("""
                SELECT timestamp, value FROM features
                WHERE symbol=? AND feature=?
                ORDER BY timestamp DESC LIMIT 1
            """, (symbol, feat)).fetchone()
            if row:
                results[feat] = {'timestamp': row[0], 'value': row[1]}
        conn.close()
        return results

    def list_symbols(self):
        """List all symbols in the store."""
        conn = self._conn()
        rows = conn.execute("SELECT DISTINCT symbol FROM features ORDER BY symbol").fetchall()
        conn.close()
        return [r[0] for r in rows]

    def list_features(self, symbol=None):
        """List all available features."""
        conn = self._conn()
        if symbol:
            rows = conn.execute("SELECT DISTINCT feature FROM features WHERE symbol=?", (symbol,)).fetchall()
        else:
            rows = conn.execute("SELECT DISTINCT feature FROM features").fetchall()
        conn.close()
        return [r[0] for r in rows]

    def feature_info(self):
        """Get metadata about all features."""
        conn = self._conn()
        rows = conn.execute("SELECT * FROM feature_meta ORDER BY category, name").fetchall()
        conn.close()
        return [{'name': r[0], 'category': r[1], 'description': r[2],
                 'unit': r[3], 'window': r[4], 'version': r[5]} for r in rows]

    def stats(self):
        """Get storage statistics."""
        conn = self._conn()
        total = conn.execute("SELECT COUNT(*) FROM features").fetchone()[0]
        symbols = conn.execute("SELECT COUNT(DISTINCT symbol) FROM features").fetchone()[0]
        features = conn.execute("SELECT COUNT(DISTINCT feature) FROM features").fetchone()[0]
        conn.close()
        return {'total_rows': total, 'symbols': symbols, 'features': features}
