import sqlite3, os

def main():
    db_path = '/opt/xnlh/data/alpha_os.db' if os.path.exists('/opt/xnlh/data/alpha_os.db') else 'data/alpha_os.db'
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cols = cursor.execute("PRAGMA table_info(open_interest)").fetchall()
    print("Columns in open_interest:", [c[1] for c in cols])
    conn.close()

if __name__ == '__main__':
    main()
