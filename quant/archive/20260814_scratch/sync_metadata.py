import sqlite3
import pandas as pd

c_s = sqlite3.connect('D:/XNLH/shabi/alpha_os.db')
c_d = sqlite3.connect('D:/XNLH/data/alpha_os.db')

# Sync funding_rate
df_fr = pd.read_sql('SELECT * FROM funding_rate', c_s)
df_fr.to_sql('funding_rate', c_d, if_exists='replace', index=False)
print(f"✓ 已成功同步 funding_rate: {len(df_fr)} 行")

# Sync data_log table if exists
try:
    df_dl = pd.read_sql('SELECT * FROM data_log', c_s)
    df_dl.to_sql('data_log', c_d, if_exists='replace', index=False)
    print(f"✓ 已创建并同步 data_log 表: {len(df_dl)} 行")
except Exception:
    pass

c_s.close()
c_d.close()
