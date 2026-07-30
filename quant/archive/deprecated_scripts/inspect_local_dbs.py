import sqlite3

def main():
    conn1 = sqlite3.connect('D:/XNLH/data/alpha_os.db')
    t1 = [t[0] for t in conn1.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
    print(f"alpha_os.db tables: {t1}")
    conn1.close()

    conn2 = sqlite3.connect('D:/XNLH/data/clean_data.db')
    t2 = [t[0] for t in conn2.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
    print(f"clean_data.db tables: {t2}")
    conn2.close()

if __name__ == '__main__':
    main()
