#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
XNLH 高频市场数据增量同步与 SQLite 聚合入库工具 (sync_market_data)
============================================================
功能:
  1. 增量同步: 通过 rsync 从云端服务器拉取 /opt/xnlh/data/market_data/ 到本地 quant/data/market_data/
  2. 降采样聚合: 自动解析下载的 .jsonl.gz 分片文件, 按 1 分钟窗口聚合落库 (quant/data/market_summary.db)
  3. 状态幂等: 记录已入库文件与修改时间, 避免重复解析未变动分片
  4. 盘中/休市对比: 自动标注 in_sess (1=正常交易时段, 0=休市/周末), 方便统计不同时段的点差与深度分布

用法:
  python quant/scripts/sync_market_data.py              # 同步拉取并增量聚合入库
  python quant/scripts/sync_market_data.py --pull-only  # 仅拉取压缩包, 不解析入库
  python quant/scripts/sync_market_data.py --ingest-only # 仅解析本地已有文件
  python quant/scripts/sync_market_data.py --summary    # 显示当前已入库数据的统计分布看板
"""
import argparse
import gzip
import json
import logging
import os
import sqlite3
import statistics
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

# 路径自适应
_FILE_DIR = Path(__file__).resolve().parent
_QUANT_DIR = _FILE_DIR.parent
_PROJECT_DIR = _QUANT_DIR.parent

DEFAULT_REMOTE_HOST = "8.219.7.110"
DEFAULT_REMOTE_PORT = 2222
DEFAULT_REMOTE_USER = "admin"
DEFAULT_REMOTE_PATH = "/opt/xnlh/data/market_data/"
DEFAULT_SSH_KEY = os.path.expanduser("~/.ssh/xnlh-new")

DEFAULT_LOCAL_DATA_DIR = _QUANT_DIR / "data" / "market_data"
DEFAULT_LOCAL_DB_PATH = _QUANT_DIR / "data" / "market_summary.db"

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger('sync_market_data')


def get_db_connection(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    
    conn.execute("""
    CREATE TABLE IF NOT EXISTS minute_summary (
        symbol TEXT NOT NULL,
        ts_min INTEGER NOT NULL,
        dt_utc TEXT NOT NULL,
        market TEXT NOT NULL,
        in_sess INTEGER NOT NULL,
        samples INTEGER NOT NULL,
        mid_open REAL NOT NULL,
        mid_high REAL NOT NULL,
        mid_low REAL NOT NULL,
        mid_close REAL NOT NULL,
        spread_mean_bps REAL NOT NULL,
        spread_p50_bps REAL NOT NULL,
        spread_min_bps REAL NOT NULL,
        spread_max_bps REAL NOT NULL,
        bid_depth_usd REAL NOT NULL,
        ask_depth_usd REAL NOT NULL,
        PRIMARY KEY (symbol, ts_min)
    );
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_min_sym_ts ON minute_summary(symbol, ts_min);")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_min_sess ON minute_summary(in_sess);")

    conn.execute("""
    CREATE TABLE IF NOT EXISTS _meta_ingested_files (
        file_path TEXT PRIMARY KEY,
        file_size INTEGER NOT NULL,
        file_mtime REAL NOT NULL,
        records_parsed INTEGER NOT NULL,
        ingested_at TEXT NOT NULL
    );
    """)
    conn.execute('''CREATE TABLE IF NOT EXISTS _minute_parts (
        file_path TEXT, symbol TEXT, ts_min INTEGER, payload TEXT NOT NULL,
        PRIMARY KEY(file_path, symbol, ts_min))''')
    conn.execute('CREATE INDEX IF NOT EXISTS idx_parts_min ON _minute_parts(symbol, ts_min)')
    columns = {r[1] for r in conn.execute('PRAGMA table_info(_meta_ingested_files)')}
    if 'sha256' not in columns:
        conn.execute('ALTER TABLE _meta_ingested_files ADD COLUMN sha256 TEXT')
    conn.execute('''CREATE TABLE IF NOT EXISTS _ingest_failures (
        file_path TEXT PRIMARY KEY, error TEXT, rejected_at TEXT)''')
    conn.commit()
    return conn


def pull_from_remote(
    host: str = DEFAULT_REMOTE_HOST,
    port: int = DEFAULT_REMOTE_PORT,
    user: str = DEFAULT_REMOTE_USER,
    key_path: str = DEFAULT_SSH_KEY,
    remote_path: str = DEFAULT_REMOTE_PATH,
    local_dir: Path = DEFAULT_LOCAL_DATA_DIR
) -> bool:
    """使用 rsync 增量拉取远端数据文件"""
    local_dir.mkdir(parents=True, exist_ok=True)
    ssh_cmd = f"ssh -p {port} -o BatchMode=yes -o StrictHostKeyChecking=accept-new"
    if os.path.exists(key_path):
        ssh_cmd += f" -i {key_path}"

    cmd = [
        "rsync", "-avz", "--partial",
        "-e", ssh_cmd,
        f"{user}@{host}:{remote_path}",
        f"{str(local_dir)}/"
    ]
    logger.info(f"正在从云端 {user}@{host}:{port} 同步市场高频数据...")
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, check=True)
        logger.info("rsync 同步成功.")
        if res.stdout:
            lines = [l for l in res.stdout.splitlines() if l.strip() and not l.startswith('sending') and not l.startswith('total size')]
            if lines:
                logger.info(f"传输分片数: {len(lines)} 行变更")
        return True
    except subprocess.CalledProcessError as e:
        logger.error(f"rsync 同步失败 (code {e.returncode}): {e.stderr}")
        return False
    except FileNotFoundError:
        logger.error("系统未找到 rsync 命令，请确认在 WSL/Linux 环境下运行。")
        return False


def check_session(market: str, dt_utc: datetime) -> int:
    """精准判断是否处于真实市场开盘时段 (剔除周末与闭盘时段)"""
    if str(_PROJECT_DIR) not in sys.path:
        sys.path.insert(0, str(_PROJECT_DIR))
    from quant.config.market_calendar import is_regular_session
    return int(is_regular_session(market, dt_utc))


def ingest_file(gz_file: Path, conn: sqlite3.Connection) -> int:
    """解析单小时 .jsonl.gz 分片文件并按分钟聚合写入 SQLite"""
    buckets = {} # (symbol, ts_min) -> dict of aggregations
    record_count = 0

    try:
        with gzip.open(gz_file, 'rt', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                rec = json.loads(line)
                ts_ms = rec.get('ts', 0)
                sym = rec.get('sym')
                if not isinstance(ts_ms, int) or ts_ms <= 0 or not sym:
                    raise ValueError('missing/invalid timestamp or symbol')

                record_count += 1
                ts_min = (ts_ms // 60000) * 60
                key = (sym, ts_min)

                import math
                mid = float(rec['mid'])
                sp_bps = float(rec['sp_bps'])
                market = rec['mkt']
                if not math.isfinite(mid) or mid <= 0 or not math.isfinite(sp_bps) or sp_bps < 0:
                    raise ValueError('invalid mid/spread')

                dt_rec = datetime.fromtimestamp(ts_min, timezone.utc)
                in_sess = check_session(market, dt_rec)

                # 计算盘口深度 USD (Top 5)
                # 2026-09-21: 采集切 20 档后, 本聚合保持 Top5 口径 (时间序列连续性);
                # 深档数据在原始分片中, 研究侧直接读分片/Parquet。
                b_depth = sum(p * s for p, s in rec.get('bids', [])[:5])
                a_depth = sum(p * s for p, s in rec.get('asks', [])[:5])

                if key not in buckets:
                    buckets[key] = {
                        'sym': sym,
                        'ts_min': ts_min,
                        'market': market,
                        'in_sess': in_sess,
                        'times': [ts_ms],
                        'mids': [mid],
                        'spreads': [sp_bps],
                        'b_depths': [b_depth],
                        'a_depths': [a_depth]
                    }
                else:
                    b = buckets[key]
                    b['times'].append(ts_ms)
                    b['mids'].append(mid)
                    b['spreads'].append(sp_bps)
                    b['b_depths'].append(b_depth)
                    b['a_depths'].append(a_depth)

    except Exception as e:
        raise ValueError(f'Invalid shard {gz_file.name}: {e}') from e

    source = str(gz_file.resolve())
    affected = set(buckets)
    affected.update(conn.execute('SELECT symbol, ts_min FROM _minute_parts WHERE file_path=?', (source,)))
    conn.execute('DELETE FROM _minute_parts WHERE file_path=?', (source,))
    for (sym, minute), bucket in buckets.items():
        conn.execute('INSERT INTO _minute_parts VALUES (?, ?, ?, ?)',
                     (source, sym, minute, json.dumps(bucket, allow_nan=False)))
    merged = {}
    for sym, minute in affected:
        parts = [json.loads(row[0]) for row in conn.execute(
            'SELECT payload FROM _minute_parts WHERE symbol=? AND ts_min=?', (sym, minute))]
        if not parts:
            conn.execute('DELETE FROM minute_summary WHERE symbol=? AND ts_min=?', (sym, minute))
            continue
        samples = []
        for part in parts:
            if part['market'] != parts[0]['market']:
                raise ValueError('conflicting market metadata across shards')
            samples.extend(zip(part['times'], part['mids'], part['spreads'], part['b_depths'], part['a_depths']))
        samples = sorted(set(samples))
        bucket = dict(parts[0])
        for index, name in enumerate(('times', 'mids', 'spreads', 'b_depths', 'a_depths')):
            bucket[name] = [sample[index] for sample in samples]
        merged[(sym, minute)] = bucket

    rows = []
    for (sym, ts_min), b in merged.items():
        mids = b['mids']
        spreads = b['spreads']
        dt_utc = datetime.fromtimestamp(ts_min, timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
        samples = len(mids)

        row = (
            sym,
            ts_min,
            dt_utc,
            b['market'],
            b['in_sess'],
            samples,
            round(mids[0], 4),
            round(max(mids), 4),
            round(min(mids), 4),
            round(mids[-1], 4),
            round(sum(spreads) / samples, 2),
            round(statistics.median(spreads), 2),
            round(min(spreads), 2),
            round(max(spreads), 2),
            round(sum(b['b_depths']) / samples, 2),
            round(sum(b['a_depths']) / samples, 2)
        )
        rows.append(row)

    conn.executemany("""
    INSERT OR REPLACE INTO minute_summary (
        symbol, ts_min, dt_utc, market, in_sess, samples,
        mid_open, mid_high, mid_low, mid_close,
        spread_mean_bps, spread_p50_bps, spread_min_bps, spread_max_bps,
        bid_depth_usd, ask_depth_usd
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
    """, rows)

    return record_count


def ingest_all(
    local_dir: Path = DEFAULT_LOCAL_DATA_DIR,
    db_path: Path = DEFAULT_LOCAL_DB_PATH,
    force_rebuild: bool = False,
    target_symbols: list = None
) -> int:
    """批量扫描本地分片文件并入库"""
    if not local_dir.exists():
        logger.warning(f"本地目录 {local_dir} 不存在，无数据可入库。")
        return 0

    conn = get_db_connection(db_path)
    if (conn.execute('SELECT count(*) FROM minute_summary').fetchone()[0]
            and not conn.execute('SELECT 1 FROM _minute_parts LIMIT 1').fetchone()):
        conn.close()
        raise ValueError('Legacy summary lacks shard contributions; rebuild into a new empty database and compare before switching')

    # 读取已处理元数据
    ingested_meta = {}
    if not force_rebuild:
        for row in conn.execute('SELECT file_path, sha256 FROM _meta_ingested_files').fetchall():
            ingested_meta[row[0]] = row[1]
    # Rebuild replays available shards; it never deletes unrelated symbols or
    # the last good dataset before validation. Each source replaces its contribution.
    gz_files = sorted(local_dir.glob("*/*.jsonl.gz"))
    if target_symbols:
        target_set = set(s.upper() for s in target_symbols)
        gz_files = [f for f in gz_files if f.parent.name.upper() in target_set]

    total_files = len(gz_files)
    processed_count = 0
    total_records = 0
    now_str = datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')

    for idx, f in enumerate(gz_files, 1):
        rel_path = str(f.relative_to(local_dir))
        stat = f.stat()
        cached = ingested_meta.get(rel_path)

        import hashlib
        digest = hashlib.sha256(f.read_bytes()).hexdigest()
        if cached == digest:
            continue
        try:
            with conn:
                records = ingest_file(f, conn)
                after = f.stat()
                if (after.st_size, after.st_mtime_ns) != (stat.st_size, stat.st_mtime_ns):
                    raise ValueError('shard changed while reading; retry after it is stable')
                if hashlib.sha256(f.read_bytes()).hexdigest() != digest:
                    raise ValueError('shard checksum changed while reading')
                conn.execute('''INSERT OR REPLACE INTO _meta_ingested_files
                    (file_path,file_size,file_mtime,records_parsed,ingested_at,sha256)
                    VALUES (?,?,?,?,?,?)''', (rel_path, stat.st_size, stat.st_mtime, records, now_str, digest))
                conn.execute('DELETE FROM _ingest_failures WHERE file_path=?', (rel_path,))
            processed_count += 1
            total_records += records
        except Exception as exc:
            with conn:
                conn.execute('INSERT OR REPLACE INTO _ingest_failures VALUES (?,?,?)',
                             (rel_path, str(exc), now_str))
            conn.close()
            raise

    conn.commit()
    logger.info(f"入库完成: 共扫描 {total_files} 个分片, 新增/更新 {processed_count} 个分片 ({total_records:,} 条原始点位)")
    conn.close()
    return processed_count


def show_summary(db_path: Path = DEFAULT_LOCAL_DB_PATH, symbol: str = None):
    """打印当前 SQLite 聚合库的统计看板"""
    if not db_path.exists():
        print(f"数据库不存在: {db_path}")
        return

    conn = sqlite3.connect(str(db_path))
    query = """
    SELECT 
        symbol,
        market,
        COUNT(*) as total_mins,
        SUM(CASE WHEN in_sess = 1 THEN 1 ELSE 0 END) as sess_mins,
        SUM(CASE WHEN in_sess = 0 THEN 1 ELSE 0 END) as off_mins,
        AVG(CASE WHEN in_sess = 1 THEN spread_mean_bps END) as in_sess_sp,
        AVG(CASE WHEN in_sess = 0 THEN spread_mean_bps END) as off_sp,
        AVG(bid_depth_usd + ask_depth_usd) as avg_depth_usd,
        MIN(dt_utc) as start_time,
        MAX(dt_utc) as end_time
    FROM minute_summary
    """
    params = []
    if symbol:
        query += " WHERE symbol = ?"
        params.append(symbol.upper())

    query += " GROUP BY symbol, market ORDER BY total_mins DESC"

    rows = conn.execute(query, params).fetchall()
    conn.close()

    if not rows:
        print("当前数据库尚无聚合数据。")
        return

    print("\n" + "=" * 115)
    print(f"{'标的':<8} {'市场':<5} {'总分钟数':<10} {'盘中分钟':<10} {'休市分钟':<10} {'盘中点差':<12} {'休市点差':<12} {'深度($)':<12} {'时间跨度'}")
    print("-" * 115)
    for r in rows:
        sym, mkt, total_m, sess_m, off_m, in_sp, off_sp, depth, t_start, t_end = r
        in_sp_str = f"{in_sp:.2f} bps" if in_sp is not None else "N/A"
        off_sp_str = f"{off_sp:.2f} bps" if off_sp is not None else "N/A"
        depth_str = f"${depth:,.0f}" if depth is not None else "N/A"
        span_str = f"{t_start[5:16]} -> {t_end[5:16]}"
        print(f"{sym:<8} {mkt:<5} {total_m:<10} {sess_m:<10} {off_m:<10} {in_sp_str:<12} {off_sp_str:<12} {depth_str:<12} {span_str}")
    print("=" * 115 + "\n")


def main():
    parser = argparse.ArgumentParser(description="XNLH 高频市场数据增量同步与 SQLite 聚合入库工具")
    parser.add_argument('--pull-only', action='store_true', help="仅从云端 rsync 同步分片文件, 不执行入库")
    parser.add_argument('--ingest-only', action='store_true', help="仅解析本地已拉取文件入库, 不发起远程同步")
    parser.add_argument('--summary', action='store_true', help="显示当前本地 SQLite 数据库中的统计看板")
    parser.add_argument('--rebuild', action='store_true', help="强制全量重构 SQLite 聚合库")
    parser.add_argument('--symbol', type=str, default=None, help="限定处理或查看指定标的代码")
    parser.add_argument('--host', type=str, default=DEFAULT_REMOTE_HOST, help="云端服务器 IP")
    parser.add_argument('--port', type=int, default=DEFAULT_REMOTE_PORT, help="云端 SSH 端口")
    parser.add_argument('--user', type=str, default=DEFAULT_REMOTE_USER, help="云端 SSH 用户")
    parser.add_argument('--key', type=str, default=DEFAULT_SSH_KEY, help="SSH 私钥路径")
    parser.add_argument('--local-dir', type=str, default=str(DEFAULT_LOCAL_DATA_DIR), help="本地数据存储目录")
    parser.add_argument('--db-path', type=str, default=str(DEFAULT_LOCAL_DB_PATH), help="本地 SQLite 目标库路径")
    args = parser.parse_args()

    local_dir = Path(args.local_dir)
    db_path = Path(args.db_path)
    target_syms = [s.strip().upper() for s in args.symbol.split(',')] if args.symbol else None

    if args.summary:
        show_summary(db_path, args.symbol)
        return

    # 1. 执行增量拉取
    if not args.ingest_only:
        success = pull_from_remote(
            host=args.host,
            port=args.port,
            user=args.user,
            key_path=args.key,
            remote_path=DEFAULT_REMOTE_PATH,
            local_dir=local_dir
        )
        if not success and not args.pull_only:
            logger.warning("远端同步遇到异常，将尝试基于本地现有数据继续解析入库...")

    if args.pull_only:
        return

    # 2. 执行聚合入库
    ingest_all(
        local_dir=local_dir,
        db_path=db_path,
        force_rebuild=args.rebuild,
        target_symbols=target_syms
    )

    # 3. 打印入库结果看板
    show_summary(db_path, args.symbol)


if __name__ == '__main__':
    main()
