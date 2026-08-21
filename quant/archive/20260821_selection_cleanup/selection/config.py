"""
Selection Rotation — Configuration
===================================
美股板块轮动选股子项目配置。

数据源: alpha_os.db (quant/data/alpha_os.db)
逻辑: 板块扫描 → 选强板块 → 板块内选个股 → 查币安可交易性 → 输出
"""

import os

# ===== 数据库路径 =====
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(PROJECT_ROOT, 'quant', 'data', 'alpha_os.db')

# ===== 板块分类映射 =====
# 将 alpha_os.db 中的 93 个美股标的映射到板块
# ETF 作为板块代理指标 (sector proxy)
SECTOR_MAP = {
    # 个股 → 所属板块
    'AAPL': 'Technology',
    'MSFT': 'Technology',
    'GOOGL': 'Technology',
    'META': 'Technology',
    'CRM': 'Technology',
    'ORCL': 'Technology',
    'NOW': 'Technology',
    'PANW': 'Technology',
    'CRWD': 'Technology',
    'DDOG': 'Technology',
    'MDB': 'Technology',
    'NET': 'Technology',
    'SNOW': 'Technology',
    'PLTR': 'Technology',
    'APP': 'Technology',

    # Semiconductor
    'NVDA': 'Semiconductor',
    'AMD': 'Semiconductor',
    'INTC': 'Semiconductor',
    'MU': 'Semiconductor',
    'AVGO': 'Semiconductor',
    'QCOM': 'Semiconductor',
    'MRVL': 'Semiconductor',
    'AMAT': 'Semiconductor',
    'KLAC': 'Semiconductor',
    'LRCX': 'Semiconductor',
    'TSM': 'Semiconductor',
    'ASML': 'Semiconductor',
    'SMCI': 'Semiconductor',
    'WDC': 'Semiconductor',
    'STX': 'Semiconductor',
    'COHR': 'Semiconductor',
    'LITE': 'Semiconductor',
    'CRDO': 'Semiconductor',
    'AAOI': 'Semiconductor',
    'ALAB': 'Semiconductor',
    'ANET': 'Semiconductor',
    'EXTR': 'Semiconductor',
    'GLW': 'Semiconductor',
    'ARM': 'Semiconductor',
    'AXTI': 'Semiconductor',

    # Crypto / Blockchain
    'COIN': 'Crypto',
    'MSTR': 'Crypto',
    'MARA': 'Crypto',
    'RIOT': 'Crypto',
    'HUT': 'Crypto',
    'CLSK': 'Crypto',
    'CORZ': 'Crypto',
    'BITO': 'Crypto',
    'IBIT': 'Crypto',
    'WULF': 'Crypto',

    # Energy
    'CVX': 'Energy',
    'XOM': 'Energy',
    'USO': 'Energy',
    'UNG': 'Energy',

    # Financial
    'GS': 'Financial',
    'JPM': 'Financial',

    # Materials
    'SLV': 'Materials',
    'GLD': 'Materials',

    # Consumer
    'AMZN': 'Consumer',
    'TSLA': 'Consumer',
    'PDD': 'Consumer',
    'BABA': 'Consumer',
    'BIDU': 'Consumer',
    'CAVA': 'Consumer',
    'CELH': 'Consumer',
    'HIMS': 'Consumer',

    # AI / Quantum Computing
    'IONQ': 'AI_Quantum',
    'RGTI': 'AI_Quantum',
    'RKLB': 'AI_Quantum',
    'RDDT': 'AI_Quantum',
    'ASTS': 'AI_Quantum',
    'NBIS': 'AI_Quantum',
    'DUOL': 'AI_Quantum',

    # Real Estate
    'CIEN': 'RealEstate',
}

# ETF → 板块代理 (用于计算板块整体表现)
ETF_SECTOR_MAP = {
    'SMH': 'Semiconductor',
    'SOXX': 'Semiconductor',
    'SOXL': 'Semiconductor',   # 3x bullish
    'SOXS': 'Semiconductor',   # 3x bearish
    'QQQ': 'Technology',
    'TQQQ': 'Technology',       # 3x bullish
    'SPY': 'Market',
    'IWM': 'Market',
    'XLE': 'Energy',
    'XLF': 'Financial',
    'OIH': 'Energy',
    'TNA': 'Market',           # 3x small cap bullish
    'TBT': 'Bonds',            # 3x short treasury
    'TLT': 'Bonds',            # long treasury
    'EEM': 'Emerging',
    'INDA': 'Emerging',
    'EWY': 'Emerging',         # South Korea
    'FXI': 'Emerging',         # China
    'YINN': 'Emerging',        # 3x China
    'KORU': 'Emerging',        # 3x South Korea
}

# 反向映射: 板块 → [symbols]
SECTOR_TO_SYMBOLS = {}
for sym, sec in {**SECTOR_MAP, **ETF_SECTOR_MAP}.items():
    SECTOR_TO_SYMBOLS.setdefault(sec, []).append(sym)

# ===== 币安 Stock Token 已知标的 =====
# 币安 USDT 永续合约中可交易的美股 token (截至 2026-08)
# 来源: 交易所实测 (与 quant/trading/strategy_config.py 对齐)
BINANCE_STOCK_TOKENS = {
    'SNDK', 'SPCX', 'MU', 'NVDA', 'TSLA', 'AAPL', 'AMZN', 'GOOGL',
    'MSFT', 'META', 'COIN', 'MSTR', 'MARA', 'RIOT', 'AMD', 'INTC',
    'MRVL', 'AVGO', 'QQQ', 'EWY', 'KORU', 'AAOI', 'AXTI', 'DRAM',
    'SKHY', 'SKHYNIX', 'SAMSUNG', 'SOXL', 'SOXS',
}

# ===== 币安上市日期 =====
# 回测必须尊重: 标的在币安上市之前不可选入组合。
# 首批美股 token: 2025-12 上线 (实证), 本地 ohlcv_1h 自 2026-04 才采集,
#   故首批统一保守取 2025-12-15。
# 后续批次: 采集期间陆续新上市, 以首根 K 线日期为实证。
# 铁律: 无实证的标的 (如 AAPL/MSFT 在静态列表但无本地K线) 一律不得进回测。
BINANCE_LISTING_DATES = {
    # 首批 2025-12 (美股 token)
    'EWY': '2025-12-15', 'INTC': '2025-12-15', 'MSTR': '2025-12-15',
    'MU': '2025-12-15', 'NVDA': '2025-12-15', 'QQQ': '2025-12-15',
    'SNDK': '2025-12-15', 'TSLA': '2025-12-15',
    # 后续批次 (K线首根实证; CL 为商品 token 非美股, 仅记录)
    'CL': '2026-04-01',
    'LITE': '2026-05-15',
    'MRVL': '2026-05-15', 'SOXL': '2026-05-15',
    'DRAM': '2026-05-18',
    'SPCX': '2026-05-21',
    'NBIS': '2026-05-26',
    'SAMSUNG': '2026-06-02', 'SKHYNIX': '2026-06-02',
    'AAOI': '2026-06-08', 'AXTI': '2026-06-08',
    'KORU': '2026-06-22',
    'SKHY': '2026-07-10',
    'SOXS': '2026-07-16',
}

# ===== 轮动参数 =====
ROTATION_PARAMS = {
    'lookback_days': 20,          # 动量计算回看窗口
    'top_sectors': 2,              # 选最强板块数
    'top_stocks_per_sector': 3,   # 每板块选个股数
    'min_volume': 1_000_000,      # 最低日均成交量
    'momentum_method': 'rate_of_change',  # rate_of_change / relative_strength
    'rebalance_freq': 'weekly',   # weekly / daily
    'fee_roundtrip': 0.001,       # 每次轮动往返交易成本 (taker 0.05% x 2, 保守加滑点)
    'listing_grace_days': 45,     # 新上市标的隔离期 (项目铁律: 上市初期流动性噪声)
    'stop_loss_pct': 0.05,        # 硬止损 (日线口径; 引擎 1H 策略的 3% 不适用于周级持仓)
    'take_profit_pct': 0.15,      # 硬止盈 (对齐引擎冻结值)
    'trail_stop_pct': 0.035,      # 移动止损 (峰值回撤式, 用户指定候选值; 未冻结)
}
