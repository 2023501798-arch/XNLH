"""
Asset Taxonomy — 经济因子分类映射
================================

每个标的压缩成一句"看到名字就知道它在押什么"，
并归类到经济驱动因子簇 (Cluster)。

用途:
  - Asset Factory 的 Cluster Exposure 约束
  - 防止"选了 4 个 AI 数据中心标的，以为有 4 个独立 Alpha"
  - Portfolio 层的风险分散

铁律:
  Asset Score 选"适合策略的标的"
  Cluster Exposure 控制"不重复押注同一个经济因子"

作者: 用户定义 (2026-08-21)
"""

# ===== 经济因子簇定义 =====
CLUSTERS = {
    'AI_SEMI': {
        'name': 'AI / 半导体',
        'description': 'GPU/CPU/网络芯片/半导体设备, AI 算力核心',
        'symbols': [
            'NVDAUSDT', 'AMDUSDT', 'AVGOUSDT', 'ARMUSDT', 'MRVLUSDT',
            'CRDOUSDT', 'ALABUSDT', 'SOXLUSDT', 'SMHUSDT', 'TSMUSDT',
            'MUUSDT', 'SNDKUSDT', 'INTCUSDT', 'TXNUSDT', 'QCOMUSDT',
            'KLACUSDT', 'AMATUSDT', 'LRCXUSDT', 'ASMLUSDT', 'TERUSDT',
        ],
    },
    'AI_DATACENTER': {
        'name': 'AI 数据中心基础设施',
        'description': 'GPU 云/电源/散热/服务器, AI 基建',
        'symbols': [
            'NBISUSDT', 'CRWVUSDT', 'VRTUSDT', 'GEVUSDT', 'DELLUSDT',
            'HPEUSDT', 'SMCIUSDT', 'ORCLUSDT',
        ],
    },
    'OPTICAL': {
        'name': '光通信',
        'description': '光模块/激光/光纤, AI 数据中心互联',
        'symbols': [
            'AAOIUSDT', 'LITEUSDT', 'COHRUSDT', 'CIENUSDT', 'GLWUSDT',
            'CRDOUSDT',  # CRDO 跨界 AI_SEMI + OPTICAL
        ],
    },
    'STORAGE': {
        'name': '存储芯片',
        'description': 'DRAM/NAND/SSD, 存储周期',
        'symbols': [
            'MUUSDT', 'SNDKUSDT', 'WDCUSDT', 'DRAMUSDT',
            'SKHYNIXUSDT', 'SKHYUSDT',  # 韩国存储
        ],
    },
    'FINANCE': {
        'name': '金融',
        'description': '银行/投行/支付/券商',
        'symbols': [
            'JPMUSDT', 'GSUSDT', 'VUSDT', 'PYPLUSDT', 'PAYPUSDT',
            'HOODUSDT', 'SOFIUSDT', 'BXUSDT', 'BRKBUSDT',
        ],
    },
    'CRYPTO': {
        'name': 'Crypto Beta',
        'description': 'BTC/ETH 价格暴露, 加密基础设施',
        'symbols': [
            'COINUSDT', 'MSTRUSDT', 'IRENUSDT', 'BMNRUSDT', 'BITOUSDT',
            'CRCLUSDT',
        ],
    },
    'CONSUMER': {
        'name': '消费',
        'description': '零售/电商/餐饮/娱乐',
        'symbols': [
            'AAPLUSDT', 'AMZNUSDT', 'WMTUSDT', 'HDUSDT', 'KOUSDT',
            'DISUSDT', 'SONYUSDT', 'EBAYUSDT', 'BABAUSDT', 'WENUSDT',
            'SHOPUSDT', 'NFLXUSDT', 'TTWOUSDT',
        ],
    },
    'SOFTWARE': {
        'name': '软件 / SaaS',
        'description': '企业软件/CRM/安全/数据分析',
        'symbols': [
            'MSFTUSDT', 'CRMUSDT', 'NOWUSDT', 'PLTRUSDT', 'NETUSDT',
            'PANWUSDT', 'CRWDUSDT', 'CBRSUSDT', 'SNOWUSDT', 'IBMUSDT',
            'ADBEUSDT', 'ZMUSDT', 'APPUSDT', 'RDDTUSDT',
        ],
    },
    'MACRO_ETF': {
        'name': '宏观 / ETF',
        'description': '指数ETF/国家ETF/行业ETF, 宽基暴露',
        'symbols': [
            'SPYUSDT', 'QQQUSDT', 'IWMUSDT', 'EWYUSDT', 'EWJUSDT',
            'EWTUSDT', 'EWZUSDT', 'GDXUSDT', 'XLEUSDT', 'XBIUSDT',
            'SMHUSDT',  # 也属于 AI_SEMI
            'KODEX200USDT', 'KORUUSDT',
        ],
    },
    'KOREA': {
        'name': '韩国资产',
        'description': '韩国个股/韩国半导体/汽车',
        'symbols': [
            'SAMSUNGUSDT', 'SAMSUNGEMUSDT', 'SKHYNIXUSDT', 'SKHYUSDT',
            'HANMIUSDT', 'HYUNDAIUSDT', 'LGELECTRONICSUSDT', 'NAVERUSDT',
            'EWYUSDT', 'KODEX200USDT', 'KORUUSDT', 'DRAMUSDT',
        ],
    },
    'AUTO_EV': {
        'name': '电动车 / 汽车',
        'description': 'EV/自动驾驶/汽车制造',
        'symbols': [
            'TSLAUSDT', 'RIVNUSDT', 'HYUNDAIUSDT',
        ],
    },
    'SPACE': {
        'name': '航天',
        'description': '火箭/卫星/太空基础设施',
        'symbols': [
            'SPCXUSDT', 'RKLBUSDT', 'ASTSUSDT',
        ],
    },
    'HEALTHCARE': {
        'name': '医疗 / 生物科技',
        'description': '制药/GLP-1/远程医疗/生物科技',
        'symbols': [
            'LLYUSDT', 'NVOUSDT', 'HIMSUSDT', 'XBIUSDT',
        ],
    },
    'ENERGY': {
        'name': '能源 / 大宗',
        'description': '石油/天然气/铀矿/电力',
        'symbols': [
            'XLEUSDT', 'URNMUSDT', 'USARUSDT', 'VSTUSDT', 'GDXUSDT',
        ],
    },
    'INDUSTRIAL': {
        'name': '工业 / 周期',
        'description': '工程机械/钢铁/制造周期',
        'symbols': [
            'CATUSDT', 'FLEXUSDT', 'BBXUSDT', 'BNCUSDT', 'BSPUSDT',
            'ONDSUSDT', 'QNTXUSDT',
        ],
    },
    'SOCIAL_MEDIA': {
        'name': '社交媒体',
        'description': '社交平台/社区/广告',
        'symbols': [
            'METAUSDT', 'RDDTUSDT', 'SNOWUSDT', 'ZMUSDT',
        ],
    },
    'INSURANCE_HOLDING': {
        'name': '保险 / 持股',
        'description': '保险/多元化持股',
        'symbols': [
            'BRKBUSDT',
        ],
    },
    'RATE_SENSITIVE': {
        'name': '利率敏感',
        'description': '做多/做空美债, 利率方向暴露',
        'symbols': [
            'TMFUSDT', 'TBTUSDT',
        ],
    },
    'BEAR_HEDGE': {
        'name': '反向 / 做空 / 对冲',
        'description': '做空ETF/波动率, 风险厌恶放大器',
        'symbols': [
            'SOXSUSDT', 'SQQQUSDT', 'TZAUSDT', 'UVXYUSDT',
        ],
    },
    'MISC': {
        'name': '其他 / 待确认',
        'description': 'Binance 特殊标的, 底层映射待核实',
        'symbols': [
            'BOTUSDT', 'FWDIUSDT', 'INTWUSDT', 'KSTRUSDT',
            'LYTEUSDT', 'MUUUSDT', 'MVLLUSDT', 'PENGUSDT',
            'SHAZUSDT', 'SNXXUSDT', 'STRCUSDT', 'STXXUSDT',
        ],
    },
}

# ===== 标的 -> 簇 反向映射 (一个标的可能属于多个簇) =====
def _build_reverse_map():
    rev = {}
    for cluster_id, info in CLUSTERS.items():
        for sym in info['symbols']:
            if sym not in rev:
                rev[sym] = []
            rev[sym].append(cluster_id)
    return rev

SYMBOL_TO_CLUSTERS = _build_reverse_map()

# ===== 标的描述 (一句话理解) =====
SYMBOL_DESCRIPTIONS = {
    'AAOIUSDT': '光通信器件/光模块, 核心押注 AI 数据中心互联',
    'AAPLUSDT': '苹果, 消费电子 + 软件生态 + 服务',
    'ADBEUSDT': 'Adobe, 创意软件/文档软件/数字内容生产',
    'ALABUSDT': 'Astera Labs, AI 数据中心高速连接/PCIe 芯片',
    'AMATUSDT': '应用材料, 半导体制造设备',
    'AMDUSDT': 'CPU/GPU/数据中心芯片, AI 算力竞争者',
    'AMZNUSDT': 'Amazon, 电商 + AWS 云计算 + 广告',
    'APPUSDT': 'AppLovin, 移动互联网广告与应用变现',
    'ARMUSDT': 'ARM 芯片架构/IP 授权, AI/手机/数据中心底层设计',
    'ASMLUSDT': '全球核心光刻设备商, 半导体资本开支风向标',
    'ASTSUSDT': '卫星通信, 直接卫星手机通信概念',
    'AVGOUSDT': 'Broadcom, AI 网络芯片 + 半导体 + 软件',
    'AXTIUSDT': '半导体材料, 砷化镓/磷化铟等化合物半导体',
    'BABAUSDT': '阿里巴巴, 电商 + 云计算 + 中国互联网',
    'BBXUSDT': '投资/房地产资产, 对金融地产风险较敏感',
    'BEUSDT': 'Bloom Energy, 燃料电池/分布式能源',
    'BITOUSDT': '比特币期货 ETF, 直接押注 BTC 价格',
    'BMNRUSDT': 'BitMine Immersion, 数字资产/ETH 财库型公司',
    'BNCUSDT': '钢铁/工业周期暴露, 偏商品周期',
    'BOTUSDT': '自动驾驶/机器人相关高 Beta 资产 (待核实)',
    'BRKBUSDT': '伯克希尔 B, 保险 + 工业 + 股票投资的综合资产',
    'BSPUSDT': '钢铁/工业周期标的 (待核实)',
    'BXUSDT': 'Blackstone, 另类资产/私募股权/房地产',
    'CATUSDT': 'Caterpillar, 工程机械, 典型全球经济周期股',
    'CBRSUSDT': '网络安全方向, 高成长 SaaS/安全资产',
    'CIENUSDT': 'Ciena, 光网络/通信基础设施',
    'COHRUSDT': 'Coherent, 激光/光电子/AI 光通信',
    'COINUSDT': 'Coinbase, 加密交易基础设施, BTC/ETH 高 Beta',
    'CRCLUSDT': 'Circle, 稳定币/USDC 金融基础设施',
    'CRDOUSDT': 'Credo, 高速连接/SerDes, AI 数据中心互联',
    'CRMUSDT': 'Salesforce, 企业 SaaS/CRM',
    'CRWDUSDT': 'CrowdStrike, 云端网络安全',
    'CRWVUSDT': 'CoreWeave, AI 云/GPU 云基础设施',
    'CSCOUSDT': 'Cisco, 网络设备/企业网络基础设施',
    'DELLUSDT': 'Dell, 服务器 + AI 数据中心硬件',
    'DISUSDT': 'Disney, 影视 + 流媒体 + 乐园',
    'DKNGUSDT': 'DraftKings, 在线博彩/体育博彩高 Beta',
    'DRAMUSDT': 'DRAM/半导体相关 ETF, 押注存储芯片周期',
    'EBAYUSDT': 'eBay, 成熟电商平台',
    'EWJUSDT': '日本股票 ETF, 押注日本股市整体',
    'EWTUSDT': '台湾股票 ETF, 核心押注台股/半导体',
    'EWYUSDT': '韩国股票 ETF, 押注韩国股市/半导体/出口周期',
    'EWZUSDT': '巴西股票 ETF, 押注巴西股市 + 大宗商品周期',
    'FLEXUSDT': '全球电子制造服务, 科技硬件供应链',
    'FLNCUSDT': 'Fluence, 储能系统/电网储能',
    'FWDIUSDT': 'Binance 特殊标的, 产业映射待确认',
    'GDXUSDT': '黄金矿业 ETF, 押注金价 + 黄金矿企杠杆',
    'GEVUSDT': 'GE Vernova, 电网/电力设备/燃气能源基础设施',
    'GLWUSDT': 'Corning, 玻璃/光纤/数据通信基础设施',
    'GMEUSDT': 'GameStop, 典型 Meme/高波动交易资产',
    'GOOGLUSDT': 'Google, 搜索 + YouTube + 云 + AI',
    'GSUSDT': 'Goldman Sachs, 投行/资本市场/金融周期',
    'HANMIUSDT': 'Hanmi Semiconductor, 韩国半导体设备',
    'HDUSDT': 'Home Depot, 美国家居零售/地产周期',
    'HIMSUSDT': 'Hims & Hers, 数字医疗/远程医疗',
    'HOODUSDT': 'Robinhood, 零售交易平台, 高 Beta 金融资产',
    'HPEUSDT': '企业服务器/IT 基础设施',
    'HYUNDAIUSDT': '现代汽车, 韩国汽车/制造业周期',
    'IBMUSDT': '企业 IT/软件/咨询/AI',
    'INTCUSDT': 'Intel, CPU/晶圆制造/半导体周期',
    'INTWUSDT': 'Binance 特殊代码 (待核实)',
    'IRENUSDT': '比特币矿业 + 数据中心/AI 基础设施',
    'IWMUSDT': 'Russell 2000 ETF, 美国小盘股风险偏好',
    'JPMUSDT': 'JPMorgan, 美国大型银行, 金融周期代表',
    'KLACUSDT': '半导体检测/量测设备',
    'KODEX200USDT': '韩国 KOSPI 200 ETF, 韩国大盘整体',
    'KORUUSDT': '韩国高 Beta/杠杆 ETF 暴露, 偏风险偏好',
    'KOUSDT': 'Coca-Cola, 消费防御股',
    'KSTRUSDT': 'Binance 特殊标的 (待核实)',
    'LGELECTRONICSUSDT': 'LG Electronics, 韩国消费电子/家电',
    'LITEUSDT': 'Lumentum, 光通信/激光器件',
    'LLYUSDT': 'Eli Lilly, 制药/GLP-1/生物医药',
    'LRCXUSDT': 'Lam Research, 半导体刻蚀/沉积设备',
    'LYTEUSDT': 'Binance 特殊标的 (待核实)',
    'METAUSDT': 'Facebook/Instagram/广告 + AI + VR',
    'MRVLUSDT': 'Marvell, 数据中心网络/定制芯片',
    'MSFTUSDT': 'Microsoft, 云计算 + SaaS + AI',
    'MSTRUSDT': '比特币财库公司, 本质是高 Beta BTC 暴露',
    'MUUSDT': 'Micron, DRAM/NAND 存储芯片周期',
    'MUUUSDT': 'Binance 特殊代码 (待核实)',
    'MVLLUSDT': 'Binance 特殊代码/可能是 Marvell 变体 (待核实)',
    'NAVERUSDT': '韩国互联网/搜索/平台经济',
    'NBISUSDT': 'Nebius, AI 云/GPU 基础设施',
    'NETUSDT': 'Cloudflare, 互联网网络/CDN/云安全',
    'NFLXUSDT': 'Netflix, 流媒体',
    'NOKUSDT': 'Nokia, 电信网络设备',
    'NOWUSDT': 'ServiceNow, 企业 SaaS/IT 管理',
    'NVDAUSDT': 'NVIDIA, GPU/AI 算力核心资产',
    'NVOUSDT': 'Novo Nordisk, 制药/减重药',
    'ONDSUSDT': '无人机/自动化/工业通信, 高成长高波动',
    'ORCLUSDT': 'Oracle, 数据库 + 云计算 + AI 数据中心',
    'PANWUSDT': 'Palo Alto Networks, 网络安全',
    'PAYPUSDT': 'PayPal, 数字支付',
    'PENGUSDT': 'Binance 特殊标的 (待核实)',
    'PLTRUSDT': 'Palantir, 企业/政府数据分析 + AI',
    'PYPLUSDT': 'PayPal, 支付/数字钱包',
    'QCOMUSDT': 'Qualcomm, 手机芯片 + 无线通信 + IoT',
    'QNTXUSDT': '工程/基础设施方向 (待核实)',
    'QQQUSDT': '纳斯达克100 ETF, 科技成长风格总开关',
    'RDDTUSDT': 'Reddit, 社交媒体/社区广告',
    'RIVNUSDT': 'Rivian, 电动车, 高 Beta 成长股',
    'RKLBUSDT': 'Rocket Lab, 商业航天/火箭/卫星',
    'SAMSUNGEMUSDT': 'Samsung Electronics 特殊产品, 韩国科技',
    'SAMSUNGUSDT': '三星电子, 存储 + 手机 + 消费电子 + 半导体',
    'SHAZUSDT': 'Binance 特殊标的 (待核实)',
    'SHOPUSDT': 'Shopify, 电商 SaaS',
    'SKHYNIXUSDT': 'SK 海力士, DRAM/HBM/AI 存储',
    'SKHYUSDT': 'SK 海力士相关 ADR/特殊映射 (待核实)',
    'SMCIUSDT': 'Super Micro, AI 服务器/数据中心',
    'SMHUSDT': '半导体 ETF, 整个半导体行业 Beta',
    'SNDKUSDT': 'SanDisk, NAND/SSD/存储周期',
    'SNOWUSDT': 'Snowflake, 云数据平台',
    'SNXXUSDT': 'SNDK 相关杠杆/特殊映射 (待核实)',
    'SOFIUSDT': 'SoFi, 互联网金融/数字银行',
    'SONYUSDT': 'Sony, 游戏 + 娱乐 + 消费电子',
    'SOXLUSDT': '3x 半导体做多 ETF, 半导体 Beta 放大器',
    'SOXSUSDT': '3x 半导体做空 ETF, 半导体下跌时放大收益',
    'SPCXUSDT': 'SpaceX, 航天 + Starlink + 太空基础设施',
    'SPYUSDT': 'S&P 500 ETF, 美国大盘 Beta 基准',
    'SQQQUSDT': '3x 做空 Nasdaq-100, 高科技风险厌恶放大器',
    'STRCUSDT': 'Binance 特殊资产/策略型标的 (待核实)',
    'STXXUSDT': '欧洲/指数类特殊标的 (待核实)',
    'TBTUSDT': '2x 做空长期美债, 押注长期利率上升',
    'TERUSDT': 'Teradyne, 半导体测试设备 + 自动化',
    'TMFUSDT': '3x 做多长期美债, 押注利率下降',
    'TQQQUSDT': '3x 做多 Nasdaq-100, 高科技风险偏好放大器',
    'TSLAUSDT': 'Tesla, 电动车 + AI/机器人, 高 Beta',
    'TSMUSDT': '台积电, 全球先进制程晶圆代工',
    'TTWOUSDT': 'Take-Two, 游戏发行商',
    'TXNUSDT': 'Texas Instruments, 模拟/嵌入式芯片',
    'TZAUSDT': '3x 做空 Russell 2000, 小盘股风险厌恶放大器',
    'UBERUSDT': 'Uber, 出行 + 外卖平台',
    'URNMUSDT': '铀矿 ETF, 押注核电/铀周期',
    'USARUSDT': '能源/管道基础设施类资产, 偏能源周期',
    'UVXYUSDT': '2x VIX 短期期货 ETF, 市场恐慌/波动率爆发工具',
    'VRTUSDT': 'Vertiv, AI 数据中心电源/散热',
    'VSTUSDT': '电力/能源资产 (待核实)',
    'VUSDT': 'Visa, 支付网络',
    'WDCUSDT': 'Western Digital, 存储/硬盘/数据中心存储',
    'WENUSDT': "Wendy's, 餐饮消费",
    'WMTUSDT': 'Walmart, 防御型零售/消费',
    'XBIUSDT': '生物科技 ETF, 高 Beta 医药创新',
    'XLEUSDT': '能源板块 ETF, 石油/天然气/能源股整体',
    'ZMUSDT': 'Zoom, 视频会议/企业通信 SaaS',
}


def get_cluster(symbol: str) -> list:
    """返回标的所属的经济因子簇列表"""
    return SYMBOL_TO_CLUSTERS.get(symbol, ['MISC'])


def get_description(symbol: str) -> str:
    """返回标的一句话描述"""
    return SYMBOL_DESCRIPTIONS.get(symbol, '未分类标的')


def get_cluster_symbols(cluster_id: str) -> list:
    """返回某个簇的所有标的"""
    return CLUSTERS.get(cluster_id, {}).get('symbols', [])


def count_cluster_exposure(symbols: list) -> dict:
    """计算一组标的的簇暴露度

    Returns:
        {cluster_id: count, ...} — 每个簇有几个标的
    """
    exposure = {}
    for sym in symbols:
        clusters = get_cluster(sym)
        for c in clusters:
            exposure[c] = exposure.get(c, 0) + 1
    return dict(sorted(exposure.items(), key=lambda x: -x[1]))


def check_diversity(symbols: list, max_per_cluster: int = 3) -> dict:
    """检查组合的多样性

    Args:
        symbols: 候选标的列表
        max_per_cluster: 每个簇最多允许几个标的

    Returns:
        {
            'passed': bool,        — 是否通过多样性检查
            'exposure': dict,      — 簇暴露度
            'violations': list,    — 超限的簇 [(cluster, count), ...]
        }
    """
    exposure = count_cluster_exposure(symbols)
    violations = [(c, n) for c, n in exposure.items() if n > max_per_cluster]
    return {
        'passed': len(violations) == 0,
        'exposure': exposure,
        'violations': violations,
    }


if __name__ == '__main__':
    # 测试
    test_portfolio = ['NBISUSDT', 'CRWVUSDT', 'VRTUSDT', 'SMCIUSDT', 'SNDKUSDT']
    print("Test portfolio:", test_portfolio)
    print()
    for sym in test_portfolio:
        print(f"  {sym:14s} -> {get_cluster(sym)} | {get_description(sym)}")
    print()
    result = check_diversity(test_portfolio, max_per_cluster=2)
    print(f"Diversity check (max 2 per cluster): {'PASS' if result['passed'] else 'FAIL'}")
    print(f"Exposure: {result['exposure']}")
    if result['violations']:
        print(f"Violations: {result['violations']}")
