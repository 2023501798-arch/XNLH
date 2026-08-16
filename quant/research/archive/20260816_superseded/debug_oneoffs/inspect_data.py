import sqlite3, os, glob

data_dir = r'd:\XNLH\data'
for f in sorted(glob.glob(os.path.join(data_dir, '*'))):
    if os.path.isfile(f):
        print(os.path.basename(f), os.path.getsize(f) // 1024, 'KB')

print('---alpha_os.db tables---')
conn = sqlite3.connect(os.path.join(data_dir, 'alpha_os.db'))
for (t,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
    try:
        n = conn.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0]
        cols = [c[1] for c in conn.execute(f'PRAGMA table_info({t})').fetchall()]
        print(t, n, cols[:10])
    except Exception as e:
        print(t, 'ERR', e)
conn.close()
