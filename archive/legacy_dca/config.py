"""
DCA 定投配置

规则:
  - 每天定投 30 RMB
  - 当天跌了就买 40 RMB (替代 30)
  - 长期持有

状态: 等待添加标的 (等OKX上线xSPY现货)
"""

from pathlib import Path

# 基础路径
BASE_DIR = Path(__file__).parent

# 标的配置 (暂时为空，等OKX上线xSPY后添加)
ASSETS = {}

# DCA 策略参数
DAILY_AMOUNT_RMB = 30          # 每天定投金额 (人民币)
DIP_AMOUNT_RMB = 40            # 跌了当天的买入金额
RMB_USDT_RATE = 6.81           # 汇率
LEVERAGE = 1                   # 1x (现货不需要杠杆)

# 新增: 固定数量买入
DAILY_QTY = 0.01               # 每日定投数量
DIP_QTY = 0.02                 # 跌时买入数量

# 计算 USDT 金额 (旧格式保留，向后兼容)
DAILY_NOTIONAL_USDT = DAILY_AMOUNT_RMB / RMB_USDT_RATE * LEVERAGE
DIP_NOTIONAL_USDT = DIP_AMOUNT_RMB / RMB_USDT_RATE * LEVERAGE

# 扫描间隔
SCAN_INTERVAL = 300            # 5 分钟

# 状态文件
STATE_DIR = BASE_DIR / 'state'
STATE_FILE = STATE_DIR / 'dca_state.json'
EQUITY_LOG_FILE = STATE_DIR / 'equity_log.json'

# 日志
LOG_DIR = BASE_DIR / 'logs'

# Dashboard
DASHBOARD_PORT = 5001

# 资金曲线记录间隔
EQUITY_LOG_INTERVAL = 900      # 15 分钟
EQUITY_LOG_MAX_POINTS = 2000   # 最多保留 2000 个点 (~20天)
