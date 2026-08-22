"""pytest 全局引导。

验收复核 note (2026-08-22): 单文件运行 (pytest quant/tests/xxx.py, 从仓库根)
时 sys.path 没有 quant/, import trading 报 ModuleNotFoundError。
此处统一把 quant/ 插入 path, 所有测试单文件可跑。
"""
import os
import sys

QUANT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if QUANT_DIR not in sys.path:
    sys.path.insert(0, QUANT_DIR)
