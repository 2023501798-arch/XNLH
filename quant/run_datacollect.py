import sys, os, time

# ---------------------------------------------------------
# 进程锁（Process Lock）：确保数据采集器单例运行
# ---------------------------------------------------------
lock_file_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'datacollect.lock')
try:
    lock_fd = open(lock_file_path, 'w')
    if os.name == 'posix':
        import fcntl
        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    else:
        import msvcrt
        msvcrt.locking(lock_fd.fileno(), msvcrt.LK_NBLCK, 1)
except Exception as e:
    print(f"CRITICAL: 另一个数据采集器进程正在运行中！获取进程锁失败: {e}")
    sys.exit(1)

sys.path.insert(0, '/opt/xnlh')
os.environ['XNLH_DATA_DIR'] = '/opt/xnlh/data'

from alpha_os.live_data import init_db, create_exchange, fetch_all

print('Data collector starting...')

# 初始化连接 (循环外创建, 断线后在循环内重建)
conn = init_db()
exchange = create_exchange()
consecutive_errors = 0

while True:
    try:
        total = fetch_all(conn, exchange)
        print(f'[{time.strftime("%H:%M:%S")}] Fetched: OHLCV={total["ohlcv"]} OI={total["oi"]} Funding={total["funding"]}')
        
        # Check total rows
        cur = conn.cursor()
        cur.execute('SELECT symbol, COUNT(*) FROM open_interest GROUP BY symbol')
        for r in cur.fetchall():
            print(f'  {r[0]}: {r[1]} rows')
        
        consecutive_errors = 0  # 重置错误计数
        time.sleep(300)  # 5 minutes
    except Exception as e:
        consecutive_errors += 1
        print(f'Error ({consecutive_errors} consecutive): {e}')
        
        # 连续失败 3 次以上, 重建连接
        if consecutive_errors >= 3:
            print('  Reconnecting to database and exchange...')
            try:
                conn = init_db()
                exchange = create_exchange()
                print('  Reconnection successful.')
                consecutive_errors = 0
            except Exception as re_err:
                print(f'  Reconnection failed: {re_err}')
        
        time.sleep(60)
