# 前沿量化因子与模型研究路线图

> 更新: 2026-07-03

---

## 一、因子挖掘方法演进

### 第1代: 手工因子 (我们在做的)
```
人定义特征 → IC 测试 → Protocol 验证
优点: 可解释, 容易调试
缺点: 慢, 覆盖面窄, 依赖人的直觉
```

### 第2代: 遗传编程 (Genetic Programming)
```
随机组合数学运算 → 适应度函数筛选 → 迭代进化
代表: gplearn, AutoAlpha, WorldQuant Alpha101
优点: 自动发现非线性组合
缺点: 过拟合风险高, 可解释性差
我们的位置: 遗传挖掘器已有, 但效果一般
```

### 第3代: 表示学习 (Representation Learning)
```
原始数据 → 神经网络 → 潜在因子表示 → 预测
代表方法:
  - AutoEncoder: 压缩 OHLCV → 潜在因子
  - Transformer: 序列建模, 捕捉长距离依赖
  - VAE: 生成式因子发现
优点: 自动特征工程, 能发现人想不到的模式
缺点: 黑箱, 需要大量数据, 过拟合风险
```

### 第4代: 基础模型 (Foundation Models)
```
大规模预训练 → 金融时间序列基础模型 → 微调
代表: TimeGPT, Lag-Llama, Chronos
优点: 迁移学习, 小样本也能用
缺点: 金融数据分布漂移严重, 预训练效果存疑
我们的位置: 未开始
```

---

## 二、深度学习在量化中的实证结果

### LSTM/GRU
```
优点: 捕捉时序依赖
缺点: 长序列梯度消失, 训练慢
实证: BTC 预测 Sharpe 0.3-0.8 (不高)
我们的测试: 未专门测试
```

### Transformer
```
优点: 并行计算, 捕捉长距离依赖
缺点: 需要大量数据, 金融数据噪声大
实证: 在股票因子组合上比 LSTM 好 10-20%
我们的测试: 在 BTC OHLCV 上失败 (准确率 53%)
```

### XGBoost / LightGBM
```
优点: 快速, 可解释, 处理缺失值
缺点: 不能捕捉非线性时序模式
实证: 因子组合场景表现好
我们的测试: 在 BTC OHLCV 上失败 (准确率 51%)
```

### 强化学习 (RL)
```
方法: PPO, A2C, SAC, DQN
环境: 市场状态 → 动作(买/卖/持有) → 奖励(收益)
优点: 自动学习交易策略, 不需要预定义规则
缺点: 过拟合严重, 样本效率低, 训练不稳定
实证:
  - BTC 上 Sharpe 0.8-2.5 (但过拟合风险高)
  - 超越 buy-and-hold 但在 trending market 中挣扎
  - 交易成本显著影响性能
关键框架: FinRL (Columbia University)
```

---

## 三、替代数据源清单

### 已接入 ✅
```
OHLCV (K线)          — BTC/ETH/AAVE/SPCX 多时间框架
盘口快照              — BTC/AAVE/SPCX 每 5 分钟
资金费率              — fr_8h (已有)
```

### 可接入 (免费/低成本)
```
链上数据:
  Glassnode API       — 交易所流入流出, 鲸鱼动向 (免费层)
  Dune Analytics      — 链上查询, DeFi 数据 (免费)
  CryptoQuant         — 交易所净流入, 矿工抛售 (免费层)

社交情绪:
  Twitter/X API       — 情绪分析 (需申请)
  LunarCrush          — 加密社交指标 (免费层)
  Fear & Greed Index  — 已接入 ✅

宏观数据:
  FRED API            — 美联储数据, GDP, CPI (免费)
  Yahoo Finance       — 股票/ETF 数据 (免费)
```

### 高成本/难获取
```
订单簿深度            — 需要 WebSocket, 高频存储
逐笔成交              — 数据量巨大, 需要专用存储
期权数据              — Deribit API, 复杂
链上大额转账          — Whale Alert API
```

---

## 四、前沿量化方法

### 1. 因子动物园管理 (Factor Zoo Management)
```
问题: 发现太多因子, 多数是噪声
方法: 正交化 → 去冗余 → 因子组合
代表: Barra USE4, AQR Factor Model
我们的位置: 已有因子质量检查器, 已有相关性聚类
```

### 2. 动态因子权重 (Dynamic Factor Allocation)
```
方法: 根据市场状态调整因子权重
  - 牛市: 动量因子权重高
  - 熊市: 均值回归因子权重高
  - 震荡: 波动率因子权重高
实现: HMM Regime Detection + 因子权重切换
我们的位置: Regime Layer 失败过, 可以用新数据重试
```

### 3. 因子时序建模 (Factor Timing)
```
方法: 预测因子本身的未来表现
  - 因子动量: 过去表现好的因子未来也好
  - 因子均值回归: 过热的因子会反转
  - 因子周期: 某些因子在特定市场环境下有效
代表: Factor Timing via ML (AQR 2024)
```

### 4. 多空组合 (Long-Short Portfolio)
```
方法: 做多强因子, 做空弱因子
  - Long: SPCX vol_short (IC=-0.28)
  - Short: SPCX mfi_long (IC=+0.22)
  - 组合: 降低风险, 提高夏普
我们的位置: 已有 MultiFactorCombiner, 未实盘测试
```

### 5. 元学习 (Meta-Learning)
```
方法: 训练一个"学会学习"的模型
  - 输入: 历史因子表现
  - 输出: 最优因子组合权重
  - 自动适应市场变化
代表: AlphaForge (2024), FactorVAE
```

---

## 五、可复现实验框架

### 实验 1: 因子表示学习
```
输入: OHLCV + 技术指标
模型: LSTM / Transformer / XGBoost
目标: 预测 24h 收益方向
评估: Accuracy, AUC, Sharpe
对比: 因子 IC 方法 vs ML 方法
```

### 实验 2: 因子组合优化
```
输入: 已验证因子 (ret_6h, vol_12, mfi, etc.)
方法: 等权 vs IC加权 vs ML组合
评估: 组合后 Sharpe, MDD
对比: 单因子 vs 多因子组合
```

### 实验 3: 市场状态检测
```
输入: BTC/ETH 波动率, 资金费率, 持仓量
方法: HMM / K-Means / DBSCAN
输出: 市场状态 (牛市/熊市/震荡)
应用: 根据状态切换因子权重
```

---

## 六、短期可执行路线图

### 本周 (7/3 - 7/9)
```
1. ✅ Alpha Factory v2 部署完成
2. 盘口数据继续积累 (每天自动采集)
3. 资金费率/OI 数据接入
4. 已有因子组合策略设计
```

### 下周 (7/10 - 7/16)
```
1. 盘口特征工程 (买卖压力, 撤单速度)
2. 跨资产特征 (BTC→ETH→AAVE 领先关系)
3. 多因子组合回测 (vol_short + mfi_long + ret_6h)
4. SPCX 数据积累到 45 天
```

### 月底 (7/31)
```
1. 盘口数据 30 天 → 跑 Protocol
2. 因子组合策略 → Shadow
3. 新数据源评估 (链上/社交)
4. Alpha Registry 更新
```

### 季度目标 (9月底)
```
1. 5+ 个 Production 因子
2. 1 个多因子组合策略上线
3. 盘口 Alpha 研究完成
4. 月化收益 5-10%
```

---

## 七、核心认知

```
1. 因子挖掘不是比算力, 是比数据独特性
2. OHLCV 已被充分定价, 需要新数据源
3. 小市场的 alpha 比大市场多 (SPCX vs BTC)
4. 因子弱是正常的, 组合后变强
5. Protocol 比策略更有价值 (长期资产)
6. 学一个知识点, 写一个验证器
```
