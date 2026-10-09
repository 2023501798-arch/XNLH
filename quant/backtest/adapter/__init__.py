"""
回测底层数据与内存适配器
========================
提供 DuckDB 列存目录、Parquet 时序存储及跨语言内存总线适配器。
"""
from quant.backtest.adapter.duckdb_catalog import DuckDBCatalog

__all__ = ["DuckDBCatalog"]
