"""打印 regime_gate.py 的前 100 行"""
with open('/opt/xnlh/trading/regime_gate.py', 'r', encoding='utf-8') as f:
    lines = f.readlines()
for i, line in enumerate(lines[:100], 1):
    # 显示不可见字符
    display = line.rstrip('\n')
    print(f"{i:>3}|{display}")
