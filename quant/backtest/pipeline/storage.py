"""
回测实验持久化台账 (Experiment Store)
======================================
将管道回测产出的 BacktestResult 结构化持久化至 experiments.db，
提供实验版本化管理、收益曲线提取、交易回溯及多策略对比分析能力。
"""
import os
import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Dict, List, Optional, Any

import pandas as pd
from quant.config.paths import get_db_path
from quant.backtest.pipeline.types import BacktestResult, BacktestTrade


def _json_timestamp(value):
    if isinstance(value, (datetime, pd.Timestamp)):
        return pd.to_datetime(value, utc=True).strftime('%Y-%m-%d %H:%M:%S')
    raise TypeError(f'实验元数据无法序列化: {type(value).__name__}')


class ExperimentStore:
    """实验台账持久化服务

    read_only=True 用于只读消费方 (看板/审计页): 跳过 _init_db 的建目录、
    建表与 ALTER 迁移副作用, 且连接一律走 `mode=ro`, 库不存在时直接判定
    不可用而不是新建空库。绝不由请求路径触发表结构变更。
    """

    def __init__(self, db_path: Optional[str] = None, read_only: bool = False):
        self.db_path = db_path or get_db_path('experiments.db')
        self.read_only = bool(read_only)
        if self.read_only:
            # 只读模式不建库、不建目录、不迁移; 文件不存在即标记不可用。
            self.available = os.path.isfile(self.db_path)
            return
        self.available = True
        self._init_db()

    def _reject_if_read_only(self, operation: str):
        """只读实例一律拒绝写入。

        只看连接的 `mode=ro` 不够: SQLite 的只读连接只拦 SQL 写入, 拦不住
        `sqlite3.connect(path)` 本身 —— 库不存在时它会**新建空库**。看板这类
        只读消费方一旦误调写入方法, 既可能改库也可能造库, 故在方法入口就挡死。
        """
        if self.read_only:
            raise PermissionError(
                f'ExperimentStore 处于只读模式, 拒绝执行 {operation}; '
                f'db_path={self.db_path}'
            )

    def _connect(self):
        """统一连接入口: 只读模式强制 `mode=ro`, 写路径维持原行为。"""
        if self.read_only:
            return sqlite3.connect(f'file:{self.db_path}?mode=ro', uri=True)
        return sqlite3.connect(self.db_path)

    @contextmanager
    def _open(self):
        """Manage transaction and close the SQLite handle deterministically (required on Windows)."""
        conn = self._connect()
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_db(self):
        """初始化实验数据表"""
        self._reject_if_read_only('_init_db()')
        os.makedirs(os.path.dirname(os.path.abspath(self.db_path)), exist_ok=True)
        with self._open() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS experiments (
                    id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    name TEXT NOT NULL,
                    description TEXT,
                    universe_op TEXT NOT NULL,
                    gate_op TEXT NOT NULL,
                    signal_op TEXT NOT NULL,
                    exit_op TEXT NOT NULL,
                    initial_capital REAL NOT NULL,
                    final_equity REAL NOT NULL,
                    total_ret_pct REAL NOT NULL,
                    mdd_pct REAL NOT NULL,
                    total_trades INTEGER NOT NULL,
                    win_rate_pct REAL NOT NULL,
                    profit_factor REAL NOT NULL,
                    payoff_ratio REAL NOT NULL,
                    avg_win_pct REAL NOT NULL,
                    avg_loss_pct REAL NOT NULL,
                    config_fingerprint TEXT,
                    config_json TEXT,
                    tags TEXT DEFAULT ''
                )
            """)

            # 兼容性无损平滑迁移: 确保旧库包含 tags 列
            col_names = [r[1] for r in conn.execute("PRAGMA table_info(experiments)").fetchall()]
            if 'tags' not in col_names and 'id' in col_names:
                conn.execute("ALTER TABLE experiments ADD COLUMN tags TEXT DEFAULT ''")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS experiment_curves (
                    experiment_id TEXT NOT NULL,
                    ts TEXT NOT NULL,
                    equity REAL NOT NULL,
                    drawdown_pct REAL NOT NULL,
                    PRIMARY KEY (experiment_id, ts)
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS experiment_trades (
                    experiment_id TEXT NOT NULL,
                    trade_idx INTEGER NOT NULL,
                    symbol TEXT NOT NULL,
                    entry_time TEXT,
                    exit_time TEXT,
                    pos INTEGER NOT NULL,
                    entry_price REAL NOT NULL,
                    exit_price REAL NOT NULL,
                    exit_type TEXT NOT NULL,
                    bars_held INTEGER NOT NULL,
                    pnl_pct REAL NOT NULL,
                    capital_return REAL NOT NULL,
                    mae REAL,
                    mfe REAL,
                    PRIMARY KEY (experiment_id, trade_idx)
                )
            """)
            trade_columns = {row[1] for row in conn.execute('PRAGMA table_info(experiment_trades)')}
            for column in ('initial_stop', 'funding_paid'):
                if column not in trade_columns:
                    conn.execute(f'ALTER TABLE experiment_trades ADD COLUMN {column} REAL DEFAULT 0')
            conn.commit()

    def save(
        self,
        result: BacktestResult,
        name: str,
        description: str = "",
        tags: Optional[List[str]] = None,
    ) -> str:
        """持久化回测实验并返回唯一实验编号"""
        self._reject_if_read_only('save()')
        now_utc = datetime.now(timezone.utc)
        exp_id = f"EXP-{now_utc.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex}"

        tags_str = ",".join([t.strip().lower() for t in tags if t.strip()]) if tags else ""

        ops = result.operator_names
        config_payload = {
            'operators': ops,
            'run_config': result.run_config,
            'data_manifest': result.data_manifest,
            'periods': [p.to_dict() for p in result.periods],
            'tags': [t.strip().lower() for t in tags if t.strip()] if tags else [],
            'summary': {
                'initial_capital': result.initial_capital,
                'final_equity': result.final_equity,
                'total_ret_pct': result.total_ret_pct,
                'mdd_pct': result.mdd_pct,
                'total_trades': result.total_trades,
            }
        }

        with self._open() as conn:
            conn.execute("""
                INSERT INTO experiments (
                    id, created_at, name, description,
                    universe_op, gate_op, signal_op, exit_op,
                    initial_capital, final_equity, total_ret_pct, mdd_pct,
                    total_trades, win_rate_pct, profit_factor, payoff_ratio,
                    avg_win_pct, avg_loss_pct, config_fingerprint, config_json, tags
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                exp_id,
                now_utc.strftime('%Y-%m-%d %H:%M:%S'),
                name,
                description,
                ops.get('universe', 'Unknown'),
                ops.get('gate', 'Unknown'),
                ops.get('signal', 'Unknown'),
                ops.get('exit', 'Unknown'),
                result.initial_capital,
                result.final_equity,
                result.total_ret_pct,
                result.mdd_pct,
                result.total_trades,
                result.win_rate_pct,
                result.profit_factor,
                result.payoff_ratio,
                result.avg_win_pct,
                result.avg_loss_pct,
                result.config_fingerprint,
                json.dumps(config_payload, ensure_ascii=False, default=_json_timestamp, allow_nan=False),
                tags_str,
            ))

            # 保存净值曲线 (严格防主键覆盖)
            if not result.equity_curve.empty:
                curve_rows = []
                for idx, row in result.equity_curve.iterrows():
                    raw_ts = row.get('timestamp') if hasattr(row, 'get') else None
                    ts_val = str(raw_ts).strip() if raw_ts is not None else ""
                    if not ts_val:
                        ts_val = f"bar_{idx}"
                    eq_val = float(row.get('equity', 0.0) if hasattr(row, 'get') else 0.0)
                    dd_val = float(row.get('drawdown_pct', 0.0) if hasattr(row, 'get') else 0.0)
                    curve_rows.append((exp_id, ts_val, eq_val, dd_val))
                conn.executemany("""
                    INSERT OR REPLACE INTO experiment_curves (experiment_id, ts, equity, drawdown_pct)
                    VALUES (?, ?, ?, ?)
                """, curve_rows)

            # 保存成交交易
            if result.trades:
                trade_rows = []
                for idx, t in enumerate(result.trades):
                    trade_rows.append((
                        exp_id,
                        idx,
                        t.symbol,
                        _json_timestamp(t.entry_time) if t.entry_time is not None else None,
                        _json_timestamp(t.exit_time) if t.exit_time is not None else None,
                        t.pos,
                        t.entry_price,
                        t.exit_price,
                        t.exit_type,
                        t.bars_held,
                        t.pnl_pct,
                        t.capital_return,
                        t.mae,
                        t.mfe,
                        t.initial_stop,
                        t.funding_paid,
                    ))
                conn.executemany("""
                    INSERT OR REPLACE INTO experiment_trades (
                        experiment_id, trade_idx, symbol, entry_time, exit_time,
                        pos, entry_price, exit_price, exit_type, bars_held,
                        pnl_pct, capital_return, mae, mfe, initial_stop, funding_paid
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, trade_rows)

            conn.commit()

        return exp_id

    def list_experiments(self, tag: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
        """获取实验列表概览，支持按标签过滤"""
        with self._open() as conn:
            conn.row_factory = sqlite3.Row
            if tag:
                # 过滤并清洗标签输入
                tag_clean = tag.strip().lower().replace('%', '').replace('_', '')
                tag_norm = f"%{tag_clean}%"
                rows = conn.execute("""
                    SELECT id, created_at, name, universe_op, gate_op, signal_op, exit_op,
                           initial_capital, final_equity, total_ret_pct, mdd_pct,
                           total_trades, win_rate_pct, profit_factor, tags, config_json
                    FROM experiments
                    WHERE LOWER(tags) LIKE ?
                    ORDER BY created_at DESC
                    LIMIT ?
                """, (tag_norm, limit)).fetchall()
            else:
                rows = conn.execute("""
                    SELECT id, created_at, name, universe_op, gate_op, signal_op, exit_op,
                           initial_capital, final_equity, total_ret_pct, mdd_pct,
                           total_trades, win_rate_pct, profit_factor, tags, config_json
                    FROM experiments
                    ORDER BY created_at DESC
                    LIMIT ?
                """, (limit,)).fetchall()
            return [dict(r) for r in rows]

    def get(self, experiment_id: str) -> Optional[Dict[str, Any]]:
        """获取单个实验完整详情"""
        with self._open() as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute("SELECT * FROM experiments WHERE id=?", (experiment_id,)).fetchone()
            if not row:
                return None
            res = dict(row)

            # 获取净值曲线
            curve_rows = conn.execute(
                "SELECT ts, equity, drawdown_pct FROM experiment_curves WHERE experiment_id=? ORDER BY ts",
                (experiment_id,)
            ).fetchall()
            res['equity_curve'] = [dict(c) for c in curve_rows]

            # 获取交易列表
            trade_rows = conn.execute(
                "SELECT * FROM experiment_trades WHERE experiment_id=? ORDER BY trade_idx",
                (experiment_id,)
            ).fetchall()
            res['trades'] = [dict(t) for t in trade_rows]

            return res

    def compare(self, exp_id_1: str, exp_id_2: str) -> Dict[str, Any]:
        """两组实验的指标差分对比"""
        e1 = self.get(exp_id_1)
        e2 = self.get(exp_id_2)
        if not e1 or not e2:
            raise ValueError(f"实验对比失败: {exp_id_1} 或 {exp_id_2} 不存在")

        def identity(experiment):
            payload = json.loads(experiment.get('config_json') or '{}')
            manifest = payload.get('data_manifest')
            config = payload.get('run_config')
            if not manifest or not config or not isinstance(manifest, dict) or not isinstance(config, dict):
                return None, ['缺少 run_config 或 data_manifest 审计记录']

            missing = []

            # 1. 评估日历摘要
            evaluation = manifest.get('evaluation')
            eval_sha = evaluation.get('sha256') if isinstance(evaluation, dict) else None
            if not eval_sha:
                missing.append('缺少评估日历摘要')

            # 2. 代码版本签名 (核对实际 Python 源码文件摘要，允许纯 Python 环境下 installed_quant_rs 为 None)
            code = manifest.get('code')
            if not code or not isinstance(code, dict):
                missing.append('缺少代码签名摘要')
            else:
                source_files = {k: v for k, v in code.items() if k != 'installed_quant_rs'}
                if not source_files:
                    missing.append('代码签名缺少 Python 源码文件摘要')
                elif not all(isinstance(v, str) and len(v) == 64 for v in source_files.values()):
                    missing.append('源码文件摘要存在缺失或格式无效')

                rs_info = code.get('installed_quant_rs')
                if rs_info is not None:
                    if not isinstance(rs_info, dict) or not rs_info.get('sha256'):
                        missing.append('已记录的 Rust 扩展缺少 sha256 摘要')

            # 3. 基础物理数据源 (SQLite 等)
            raw_sources = manifest.get('sources')
            if raw_sources is None or not isinstance(raw_sources, dict):
                missing.append('缺少数据源记录')
                raw_sources = {}

            sources = {}
            for name in sorted(raw_sources.keys()):
                item = raw_sources[name]
                if not isinstance(item, dict):
                    missing.append(f'数据源 {name} 格式无效')
                    continue
                if item.get('type') == 'duckdb_catalog':
                    # 列存目录由实际消费的 ohlcv 帧摘要校验，不比较物理路径
                    continue
                file_sha = item.get('sha256')
                if not file_sha:
                    missing.append(f'物理数据源 {name} 缺少文件 sha256 摘要')
                    continue
                wal_info = item.get('wal')
                wal_sha = None
                if wal_info is not None:
                    if not isinstance(wal_info, dict) or not wal_info.get('sha256'):
                        missing.append(f'物理数据源 {name} 的 WAL 记录缺少 sha256 摘要')
                    else:
                        wal_sha = wal_info.get('sha256')
                sources[name] = (file_sha, wal_sha)

            # 4. K 线行情数据摘要 (统一核对标的 DataFrame 内容指纹，涵盖内存、Parquet 与 SQLite 实际消费帧)
            raw_ohlcv = manifest.get('ohlcv')
            if raw_ohlcv is None or not isinstance(raw_ohlcv, dict):
                missing.append('缺少标的行情记录')
                raw_ohlcv = {}

            ohlcv = {}
            for sym in sorted(raw_ohlcv.keys()):
                item = raw_ohlcv[sym]
                if not isinstance(item, dict):
                    missing.append(f'标的 {sym} 行情记录格式无效')
                    continue
                frame_sha = item.get('sha256')
                if not frame_sha:
                    missing.append(f'标的 {sym} 缺少 K 线帧摘要')
                    continue
                ohlcv[sym] = frame_sha

            # 若配置了 catalog 列存，实际行情内容必须由 ohlcv 帧摘要提供证据，SQLite 签名不能替代
            has_catalog = any(isinstance(item, dict) and item.get('type') == 'duckdb_catalog'
                              for item in raw_sources.values()) or 'catalog' in raw_sources
            if has_catalog and not ohlcv:
                missing.append('列存行情缺少标的帧摘要')
            elif 'ohlcv' not in sources and not ohlcv:
                missing.append('缺少行情数据摘要')

            # 5. 调度口径
            schedule = config.get('schedule')
            if not schedule or not isinstance(schedule, dict):
                missing.append('缺少回测调度配置')

            if missing:
                return None, missing

            ident = {
                'sources': sources,
                'evaluation': eval_sha,
                'ohlcv': ohlcv,
                'code': code,
                'schedule': schedule,
                'gate_schedule': config.get('gate_schedule'),
                'gate_refresh_hours': config.get('gate_refresh_hours'),
                'gate_refresh_offset_hours': config.get('gate_refresh_offset_hours'),
                'gate_source_policy': config.get('gate_source_policy'),
                'aggregation': config.get('aggregation'),
            }
            return ident, []

        left, missing_1 = identity(e1)
        right, missing_2 = identity(e2)

        if left is not None and right is not None and left == right:
            comparable = True
            comparison_note = '输入快照、代码与回放时间口径一致；策略参数差异见配置。'
        else:
            comparable = False
            all_missing = list(dict.fromkeys(missing_1 + missing_2))
            if all_missing:
                comparison_note = f'输入、代码或时间口径不同/缺少签名（缺口: {", ".join(all_missing)}）；差值仅供查看，不能直接归因于策略改进。'
            elif left is not None and right is not None:
                diffs = []
                if left['sources'] != right['sources']:
                    diffs.append('基础数据源(SQLite/WAL)不一致')
                if left['ohlcv'] != right['ohlcv']:
                    diffs.append('标的行情数据(OHLCV)不一致')
                if left['evaluation'] != right['evaluation']:
                    diffs.append('评估日历不一致')
                if left['code'] != right['code']:
                    diffs.append('回测代码版本不一致')
                if left['schedule'] != right['schedule']:
                    diffs.append('回测调度口径不一致')
                for k in ('gate_schedule', 'gate_refresh_hours', 'gate_refresh_offset_hours', 'gate_source_policy', 'aggregation'):
                    if left.get(k) != right.get(k):
                        diffs.append(f'{k} 不一致')
                reason = f"差异: {', '.join(diffs)}" if diffs else ""
                comparison_note = f'输入、代码或时间口径不同/缺少签名（{reason}）；差值仅供查看，不能直接归因于策略改进。' if reason else '输入、代码或时间口径不同/缺少签名；差值仅供查看，不能直接归因于策略改进。'
            else:
                comparison_note = '输入、代码或时间口径不同/缺少签名；差值仅供查看，不能直接归因于策略改进。'

        return {
            'comparable': comparable,
            'comparison_note': comparison_note,
            'experiment_1': {
                'id': e1['id'],
                'name': e1['name'],
                'ret': e1['total_ret_pct'],
                'mdd': e1['mdd_pct'],
                'trades': e1['total_trades'],
                'win_rate': e1['win_rate_pct'],
                'pf': e1['profit_factor'],
            },
            'experiment_2': {
                'id': e2['id'],
                'name': e2['name'],
                'ret': e2['total_ret_pct'],
                'mdd': e2['mdd_pct'],
                'trades': e2['total_trades'],
                'win_rate': e2['win_rate_pct'],
                'pf': e2['profit_factor'],
            },
            'diff': {
                'ret_diff': e2['total_ret_pct'] - e1['total_ret_pct'],
                'mdd_diff': e2['mdd_pct'] - e1['mdd_pct'],
                'trades_diff': e2['total_trades'] - e1['total_trades'],
                'win_rate_diff': e2['win_rate_pct'] - e1['win_rate_pct'],
                'pf_diff': e2['profit_factor'] - e1['profit_factor'],
            }
        }

    def compare_to_baseline(self, exp_id: str) -> Dict[str, Any]:
        """将指定实验与官方 Plan C 基线对比差分"""
        e = self.get(exp_id)
        if not e:
            raise ValueError(f"实验对比失败: {exp_id} 不存在")

        baseline = {
            'id': 'OFFICIAL_BASELINE',
            'name': 'Plan C Official Baseline',
            'ret': 28.58,
            'mdd': -4.12,
            'trades': 76,
            'win_rate': 63.2,
            'pf': 2.38,
        }
        exp_summary = {
            'id': e['id'],
            'name': e['name'],
            'ret': e['total_ret_pct'],
            'mdd': e['mdd_pct'],
            'trades': e['total_trades'],
            'win_rate': e['win_rate_pct'],
            'pf': e['profit_factor'],
        }
        diff = {
            'ret_diff': exp_summary['ret'] - baseline['ret'],
            'mdd_diff': exp_summary['mdd'] - baseline['mdd'],
            'trades_diff': exp_summary['trades'] - baseline['trades'],
            'win_rate_diff': exp_summary['win_rate'] - baseline['win_rate'],
            'pf_diff': exp_summary['pf'] - baseline['pf'],
        }
        return {
            'baseline': baseline,
            'comparable': False,
            'comparison_note': '历史基线使用旧回测时序；仅供追溯，不能据差值判断策略改进。',
            'experiment': exp_summary,
            'diff': diff,
        }
