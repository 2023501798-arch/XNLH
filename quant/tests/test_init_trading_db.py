"""
Unit tests for quant/scripts/init_trading_db.py (T-08)
"""
import os
import sqlite3
import tempfile
import pytest
from quant.scripts.init_trading_db import init_trading_db


def test_init_trading_db_clean():
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "trading_log.db")

        # 1. 首次初始化 (指定具体 symbols)
        custom_pool = ['ARM', 'MRVL', 'NBIS']
        init_trading_db(db_path=db_path, capital=500.0, clean=False, provision_hl=True, symbols=custom_pool)
        assert os.path.exists(db_path)

        conn = sqlite3.connect(db_path)
        trades_cnt = conn.execute("SELECT COUNT(*) FROM trades").fetchone()[0]
        eq_row = conn.execute("SELECT equity, capital, positions FROM equity").fetchone()
        pool_rows = conn.execute("SELECT symbol, config FROM pool_symbols").fetchall()
        conn.close()

        assert trades_cnt == 0
        assert eq_row[0] == 500.0
        assert eq_row[1] == 500.0
        assert eq_row[2] == 0
        assert len(pool_rows) == 3
        assert {r[0] for r in pool_rows} == {'ARM', 'MRVL', 'NBIS'}

        # 2. 二次 clean 初始化 (带历史备份)
        init_trading_db(db_path=db_path, capital=600.0, clean=True, preserve_pool=True)
        # 验证备份文件存在
        bak_files = [f for f in os.listdir(tmpdir) if f.startswith("trading_log.db.bak.")]
        assert len(bak_files) == 1

        conn2 = sqlite3.connect(db_path)
        eq_row2 = conn2.execute("SELECT equity, capital FROM equity").fetchone()
        pool_cnt2 = conn2.execute("SELECT COUNT(*) FROM pool_symbols").fetchone()[0]
        conn2.close()

        assert eq_row2[0] == 600.0
        assert pool_cnt2 == 3  # pool 成功保留


def test_init_trading_db_symbols_required():
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "trading_log.db")
        # provision_hl=True 但未指定 symbols，必须抛出 ValueError
        with pytest.raises(ValueError, match="必须显式指定 --symbols"):
            init_trading_db(db_path=db_path, capital=500.0, clean=False, provision_hl=True, symbols=None)

        with pytest.raises(ValueError, match="必须显式指定 --symbols"):
            init_trading_db(db_path=db_path, capital=500.0, clean=False, provision_hl=True, symbols=[])


