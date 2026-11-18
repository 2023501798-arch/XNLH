"""
DuckDB 列存目录与 Parquet 时序投影查询适配器
============================================
实现基于 DuckDB 的进程内 OLAP 极速查询，支持 Parquet 分区读取与谓词下推，
为回测上下文提供毫秒级数据流。
"""
import os
from typing import Optional, Dict, Any, List
import duckdb
import pandas as pd
import numpy as np

from quant.config.paths import PROJECT_ROOT


class DuckDBCatalog:
    """DuckDB 行情数据目录与投影查询器"""

    def __init__(self, base_dir: Optional[str] = None, data_dir: Optional[str] = None):
        if base_dir:
            self.base_dir = os.path.abspath(os.fspath(base_dir))
        elif data_dir:
            self.base_dir = os.path.join(os.path.abspath(os.fspath(data_dir)), "parquet", "ohlcv")
        elif os.environ.get('XNLH_DATA_DIR'):
            self.base_dir = os.path.join(os.path.abspath(os.environ['XNLH_DATA_DIR']), "parquet", "ohlcv")
        else:
            self.base_dir = os.path.join(str(PROJECT_ROOT), "data", "parquet", "ohlcv")
        self._con: Optional[duckdb.DuckDBPyConnection] = None

    @property
    def con(self) -> duckdb.DuckDBPyConnection:
        if self._con is None:
            self._con = duckdb.connect(":memory:")
        return self._con

    def _resolve_clean_symbol(self, symbol: str) -> str:
        """规范化标的代码 (如 BTC-USDT -> BTC)"""
        s = symbol.upper().replace("-USDT", "").replace("USDT", "").strip()
        try:
            from quant.hl.symbols import get_symbol_resolver
            resolver = get_symbol_resolver()
            return resolver.from_hl_symbol(s)
        except Exception:
            return s

    def get_parquet_path(self, symbol: str, freq: str = "1h") -> str:
        """获取标的 Parquet 文件物理路径"""
        clean_sym = self._resolve_clean_symbol(symbol)
        freq_dir = os.path.join(self.base_dir, freq.lower())
        return os.path.join(freq_dir, f"{clean_sym}.parquet")

    def has_parquet(self, symbol: str, freq: str = "1h") -> bool:
        """检查标的 Parquet 文件是否存在且非空 (>1KB)"""
        p = self.get_parquet_path(symbol, freq)
        try:
            return os.path.exists(p) and os.path.getsize(p) > 1024
        except OSError:
            return False

    def export_df_to_parquet(self, df: pd.DataFrame, symbol: str, freq: str = "1h") -> str:
        """将标准行情 DataFrame 导出为 ZSTD 压缩的 Parquet 文件

        必须包含: ts (字符串或毫秒时间戳), open, high, low, close, volume。
        """
        # 卫语句: 防空与防缺失关键列
        if df.empty:
            raise ValueError(f"导出 Parquet 失败: 数据集为空 (标的={symbol}, 周期={freq})")

        required_cols = {'ts', 'open', 'high', 'low', 'close', 'volume'}
        missing = required_cols - set(df.columns)
        if missing:
            raise ValueError(
                f"导出 Parquet 失败 (标的={symbol}, 周期={freq}): 缺少必要列 {sorted(missing)}, "
                f"现有列: {list(df.columns)}"
            )

        target_path = self.get_parquet_path(symbol, freq)
        os.makedirs(os.path.dirname(target_path), exist_ok=True)

        # 统一转为标准强类型
        clean_df = pd.DataFrame()
        if pd.api.types.is_numeric_dtype(df['ts']):
            clean_df['timestamp_ms'] = df['ts'].astype('int64')
        else:
            clean_df['timestamp_ms'] = (
                pd.to_datetime(df['ts'], utc=True).values.astype('int64') // 10**6
            )

        for col in ['open', 'high', 'low', 'close', 'volume']:
            clean_df[col] = pd.to_numeric(df[col], errors='coerce').astype('float64')

        clean_sym = self._resolve_clean_symbol(symbol)
        clean_df['symbol'] = clean_sym

        # 按时间升序排序并去重
        clean_df = clean_df.sort_values('timestamp_ms').drop_duplicates(subset=['timestamp_ms']).reset_index(drop=True)

        # 统一使用 POSIX 路径分隔符，并转义单引号防 SQL 注入
        norm_target = target_path.replace('\\', '/')
        target_escaped = norm_target.replace("'", "''")

        # 直接引用局部 clean_df，避免注册全局临时表名的命名冲突与泄漏
        self.con.execute(
            f"COPY (SELECT * FROM clean_df) TO '{target_escaped}' (FORMAT PARQUET, COMPRESSION 'ZSTD')"
        )

        return target_path

    def close(self):
        """显式释放内存中的 DuckDB 连接与句柄资源"""
        if self._con is not None:
            try:
                self._con.close()
            except Exception:
                pass
            self._con = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()

    def query_ohlcv(
        self,
        symbol: str,
        freq: str = "1h",
        start_ms: Optional[int] = None,
        end_ms: Optional[int] = None,
    ) -> pd.DataFrame:
        """从 Parquet 文件中执行投影与参数化谓词下推查询

        返回格式与旧 SQLite 兼容: DataFrame(ts, open, high, low, close, volume)，其中 ts 为 int64 毫秒
        """
        target_path = self.get_parquet_path(symbol, freq)
        if not os.path.exists(target_path) or os.path.getsize(target_path) <= 1024:
            return pd.DataFrame()

        norm_path = target_path.replace('\\', '/')

        # 参数化构建谓词下推，杜绝 SQL 拼接
        params: List[Any] = [norm_path]
        where_clauses: List[str] = []
        if start_ms is not None:
            where_clauses.append("timestamp_ms >= ?")
            params.append(int(start_ms))
        if end_ms is not None:
            where_clauses.append("timestamp_ms <= ?")
            params.append(int(end_ms))

        where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""
        query = f"""
            SELECT timestamp_ms AS ts, open, high, low, close, volume
            FROM read_parquet(?)
            {where_sql}
            ORDER BY timestamp_ms ASC
        """

        df = self.con.execute(query, params).df()
        if df.empty:
            return pd.DataFrame()

        df['ts'] = df['ts'].astype('int64')
        for col in ['open', 'high', 'low', 'close', 'volume']:
            df[col] = df[col].astype('float64')

        return df
