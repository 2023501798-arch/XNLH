# Hyperliquid (HL) 生产级无缝迁移工程待办清单 (Task Backlog)

> **创建时间**: 2026-09-08  
> **核心宗旨**: 资产绝对自托管 (Self-Custody) + 手续费优势 (万分之 0.9~4.5) + 历史包袱归零 (全新 Trade #1 起打)  
> **当前状态**: 待办已建档，实时实盘在币安（Plan C 保本损版本）正常值守，HL 迁移各阶段按顺序离线推进。

---

## 一、任务全景看板 (Priority Matrix)

| 编号 | 优先级 | 任务模块 | 核心工作 | 交付物 / 验证方式 | 状态 |
|:---|:---:|:---|:---|:---|:---:|
| **T-01** | **P0** | 云端环境补包 | 新加坡服务器 `.venv` 安装 `hyperliquid-python-sdk` / `eth-account` | 服务器执行导入冒烟 `SMOKE OK` | `[TODO]` |
| **T-02** | **P0** | 部署清单纳管 | `quant/scripts/deploy.py` 收编 `quant/hl/*.py` 与 MD5 强一致性校验 | `deploy.py --dry-run` 见 HL 模块 | `[TODO]` |
| **T-03** | **P0** | 标的流动性压测 | 抓取 HL 主网 L2 盘口深度与买卖价差，清洗产出流动性白名单 | 价差 $\le 0.05\%$, 滑点 $\le 0.03\%$ | `[TODO]` |
| **T-04** | **P0** | $10 硬门禁强化 | 适配 HL 协议层 $10 USD 最小名义与 `szDecimals` 向下截断防废单 | `order_manager.py` 单元测试拦截 | `[TODO]` |
| **T-05** | **P1** | 实时行情源适配 | 改造 `quant/run_real.py` 支持按 `EXCHANGE_TYPE` 切换 HL K 线源 | `alpha_os.db` 增量写入 UTC 1H K 线 | `[TODO]` |
| **T-06** | **P1** | 哨兵流水线改造 | 为 HL 标的实现 `BarWatch` 闭合 bar 纳秒级唤醒机制 | `engine.bar_gate` 延迟 $\le 100\text{ms}$ | `[TODO]` |
| **T-07** | **P1** | 选股精度桥接 | 改造 `pool_bridge.py` 支持从 `SymbolResolver` 解析 HL 精度四件套 | 选股池自动落盘正确精度与 10U 门禁 | `[TODO]` |
| **T-08** | **P0** | 独立账本隔离 | 支持 `XNLH_TRADING_DB=trading_log_hl.db`，币安 39 笔历史封存归档 | HL 开启全新 **Trade #1**，净值独立计算 | `[TODO]` |
| **T-09** | **P1** | 面板双账本支持 | `quant/dashboard/app.py` 支持前端一键切换币安归档 / HL 实盘 | Web 面板无缝查看两套独立净值与交易 | `[TODO]` |
| **T-10** | **P0** | 条件单与保本损 | 验证 `HyperliquidBroker` 调整 Plan C 保本损时 Trigger 单撤挂原子性 | 杜绝撤单后挂单失败的裸奔敞口 | `[TODO]` |
| **T-11** | **P0** | 测试网真机演练 | 生成 Agent 钱包，在 Testnet 完成 10U 开仓、止损、保本、平仓全闭环 | `verify_hl_testnet.py --trade` 全绿 | `[TODO]` |
| **T-12** | **P0** | 主网点火与割接 | Master 钱包授权 Agent，入金，解开 `LIVE_TRADING_ENABLED` 物理锁 | 实盘正式由 HL 主管线接管 | `[TODO]` |
| **T-13** | **P2** | 面板 Toast 还原 | `panel.css` 补回缺失的 `#toast-container` 与 `.toast` 毛玻璃卡片定位与入场动画 | 消除开平仓顶端原生大白字，恢复右上角微光悬浮提示 | `[TODO]` |

---

## 二、详细技术拆解与执行标准

### Phase 1: 基础设施与云端环境就绪 (Infrastructure & Deployment)
1. **[T-01] 新加坡生产机 `.venv` 依赖补齐**
   - 目标机: `admin@8.219.7.110:2222` (`/opt/xnlh/.venv/`)
   - 命令: `/opt/xnlh/.venv/bin/pip install hyperliquid-python-sdk eth-account`
   - 验证: `/opt/xnlh/.venv/bin/python -c "import hyperliquid, eth_account; print('SMOKE OK')"` 必须输出 `SMOKE OK`。

2. **[T-02] `deploy.py` 与 `healthcheck.py` 同步纳管**
   - 涉及文件: `quant/scripts/deploy.py`, `quant/scripts/healthcheck.py`
   - 动作:
     - 增加 `_HL_GLOB = sorted(glob.glob(os.path.join('quant', 'hl', '*.py')))`，收编入 `FILES` 清单。
     - 将 `quant/hl/broker.py`, `quant/hl/symbols.py`, `quant/hl/signer.py` 纳入 `healthcheck.py` 的 `PARITY_FILES`。
   - 验证: 本地运行 `python quant/scripts/deploy.py --dry-run` 确认 10 个 HL 相关文件进入部署计划。

---

### Phase 2: 标的池流动性深度与风控硬门禁 (Universe & Liquidity Gates)
3. **[T-03] HL 主网 L2 订单簿盘口深度与价差审核**
   - 工具脚本: `quant/scripts/audit_hl_liquidity.py` (待建)
   - 检查维度:
     - 当前候选标的在 `xyz:` DEX (美股) 及 `main` DEX (加密) 的 24H 交易额。
     - Bid-Ask Spread（买一卖一价差占中间价比率），必须 $\le 0.05\%$。
     - 深度压测: 模拟 $200~$1000 订单规模吃单时的市价滑点，必须 $\le 0.03\%$。
   - 交付物: 产出符合 Plan C 保本损（+0.2% buffer）执行标准的 HL 合格标的白名单。

4. **[T-04] $10 USD 协议层硬门禁与精度截断**
   - 涉及文件: `quant/trading/order_manager.py`, `quant/hl/symbols.py`
   - 规则差异: 币安 $5 minNotional $\to$ Hyperliquid $10 min_cost。
   - 检查点:
     - 在标的分配资金后，单笔金额若 $< \$10$，必须在 `order_manager.py` 本地直接拒绝并报警，严禁发给交易所。
     - 严格遵循 `szDecimals` 向下取整（`math.floor(sz / step) * step`），防止向上舍入导致超额保证金或浮点杂音废单。

---

### Phase 3: 实时行情流与流水线哨兵改造 (Data Feed & BarWatch)
5. **[T-05] `run_real.py` 实时 K 线抓取抽象**
   - 涉及文件: `quant/run_real.py`, `quant/hl/feed_watch.py`
   - 改造点:
     - 抽离写死的 `FAPI_KLINES = 'https://fapi.binance.com/fapi/v1/klines'`。
     - 当 `EXCHANGE_TYPE=hyperliquid` 时，路由至 `FeedWatcher.sync_candles_to_db`，直连 `https://api.hyperliquid.xyz/info` 的 `candleSnapshot` 端点。
     - 保证存入 `alpha_os.db` 的 K 线时间戳统一使用 UTC 格式（`YYYY-MM-DD HH:MM:SS`）。

6. **[T-06] `BarWatch` 哨兵的 HL 亚秒级唤醒机制**
   - 涉及文件: `quant/trading/bar_watch.py`
   - 改造点:
     - 实现 HL 版本的轻量持续在途查询（轻量 snapshot），在整点 00 分 00 秒后几百毫秒内检测到新闭合 bar 时，瞬间置位 `threading.Event` 唤醒引擎主循环。
     - 维持单次网络往返（$\le 100\text{ms}$）的极速入场开盘优势。

---

### Phase 4: 选股管线与精度桥接适配 (Universe Pipeline & Pool Bridge)
7. **[T-07] `pool_bridge.py` 精度查找接入 `SymbolResolver`**
   - 涉及文件: `quant/trading/pool_bridge.py`
   - 改造点:
     - 目前 `_cfg_from_universe_table` 只读 `universe.db` 的 `symbols` 表（币安字段）。
     - 增加 HL 分支: 优先从 `SymbolResolver.get_info(symbol)` 获取 `szDecimals`, `price_decimals`, `step_size`, `min_cost=10.0`。
     - 确保每周二全自动轮换时，落盘到 `trading_log_hl.db` 的 `pool_symbols` 精度 100% 正确。

---

### Phase 5: 账本极简归档与零侵入初始化 (Clean Ledger & Zero Dashboard Modification)
8. **[T-08] 币安历史账本本地拉取归档 (Archive Binance DB)**
   - 涉及文件: 运维命令 / SCP
   - 动作:
     - 在云端停止 `xnlh-real` 后，执行 `cp /opt/xnlh/data/trading_log.db /opt/xnlh/data/backup/trading_log_binance_final.db`。
     - 本地执行 SCP 将 `trading_log_binance_final.db` 拉取回物理机保存，永久封存 39 笔历史交易与科研对账单。

9. **[T-09] 极简新账本就地初始化 (Zero-Change Dashboard)**
   - 涉及文件: `quant/scripts/init_trading_db.py` (现有原生工具)
   - 动作:
     - 践行“简洁优先”工程准则，彻底否决“多账本切换/前端路由 `?db=`”的过度设计（不再回币安，拒绝冗余代码）。
     - 云端直接就地初始化一份全新的空 `trading_log.db`，写入实际入金（500 USDC）。
     - **面板代码 (`app.py`, `panel.js`, `terminal_v6.html`) 保持 100% 零修改**：面板继续读取 `trading_log.db`，自然从第 1 笔交易、500U 起步，画出全新的实盘曲线。

---

### Phase 6: 链上条件单与保本损生命周期验证 (Execution Lifecycle)
10. **[T-10] Plan C 保本损的 L1 Trigger 订单撤挂原子性防线**
    - 涉及文件: `quant/hl/broker.py`, `quant/trading/engine.py`
    - 验证重点:
      - 价格突破 1.5% 触发保本损时，需取消旧 -3% 止损并挂入 +0.2% 新止损。
      - 必须保证：挂新单成功才确认，或挂单失败时立即告警并重试，**严禁出现旧单已撤但新单因网络超时未挂上的无止损裸奔窗口**。

---

### Phase 7: 测试网端到端演练与主网点火 (Testnet & Go-Live Gates)
11. **[T-11] Hyperliquid 测试网全生命周期闭环验收**
    - 运行: `python quant/scripts/hl_setup_agent.py --new` 生成专属 Agent 钱包。
    - 网页授权: MetaMask 连接 `https://app.hyperliquid-testnet.xyz`，领测试 USDC，添加 API Agent 授权公钥。
    - 真机测试: `python quant/scripts/verify_hl_testnet.py --trade`
      - 验证开仓市价 IOC 挂单与成交均价
      - 验证 Trigger 止损单挂入
      - 验证保本损动态修改
      - 验证平仓后手续费扣减与 PnL 记账。

12. **[T-12] 主网点火上线门禁 (Production Switchover)**
    - 充值自托管钱包 USDC 并存入 Hyperliquid L1。
    - 网页端 `https://app.hyperliquid.xyz` 授权正式 Agent 钱包公钥。
    - 云端服务器 `.env` 配置 `HL_AGENT_PRIVATE_KEY` 与 `HL_MASTER_ADDRESS`。
    - 解锁 `LIVE_TRADING_ENABLED = True`。
    - 正式启动 `xnlh-real`，开启去中心化自托管时代的 **Trade #1**。

---

### Phase 8: Web 终端视觉细节修缮 (UI Polish & Toast Restore)
13. **[T-13] Web 面板开平仓 Toast 样式还原 (Panel Toast CSS Fix)**
    - 涉及文件: `quant/dashboard/static/panel.css`, `quant/dashboard/templates/terminal_v6.html`
    - 诊断结论与证据链:
      - 容器与触发逻辑完好：`terminal_v6.html` L26 容器 `<div id="toast-container">` 正常存在，`panel.js` L1224 `showToast()` 正常构建 `.toast` 元素并挂载；
      - 样式缺失：UI 2.5K 重装修后 `panel.css` 里 `rg "toast"` 零命中（`#toast-container`、`.toast`、`.toast-icon/-body/-title/-detail` 定位与动画样式缺失）；
      - 结果：JS 塞入的开平仓提示缺少 CSS 包装，直接在页面最顶端裸奔呈现为原生大白字（▲ 开仓 / ▼ 平仓）。
    - 修复动作 (待割接后择机修缮，当前不动生产文件):
      - 在 `panel.css` 补回 `#toast-container` 固定定位（右上角 `top: 20px; right: 20px;`）、`.toast` 毛玻璃半透卡片、圆角、入场/退场滑入滑动动画，并按 `.open` / `.close` 分辨状态色；
      - 历史提交 `9bf6138`（完整 UI 重装前）保留有原版 toast 样式，可作为参考无损复刻。

---

## 三、周六集中割接上线标准化 SOP (Saturday Go-Live Runbook)

> **割接时间窗口**: 2026-09-12 (周六) 美股休市期间  
> **现场耗时预计**: 约 20~30 分钟  
> **核心原则**: 资产绝对自托管（Master 钱包仅签名一次，私钥永不离手）；服务无持仓冲突。

### 第一步：云端币安服务安全关停与账本归档 (5 分钟)
```bash
# 1. 登录云端，停掉币安交易进程 (此时美股休市，100% 空仓)
ssh -i ~/.ssh/xnlh-new -p 2222 admin@8.219.7.110
sudo systemctl stop xnlh-real

# 2. 归档币安历史账本
cp /opt/xnlh/data/trading_log.db /opt/xnlh/data/backup/trading_log_binance_final_20260912.db

# 3. 本地拉取归档备份 (在本地终端执行)
scp -i ~/.ssh/xnlh-new -P 2222 admin@8.219.7.110:/opt/xnlh/data/backup/trading_log_binance_final_20260912.db ./quant/data/
```

### 第二步：Agent 钱包生成与用户网页授权 (5 分钟)
1. **生成无提币权专用 Agent 钱包**：
   ```bash
   python quant/scripts/hl_setup_agent.py --new
   ```
   控制台输出 `Agent Address: 0x...` 和 `Agent Private Key`。
2. **用户在 Hyperliquid 网页端授权（1 次点击）**：
   - 用户打开 `https://app.hyperliquid.xyz/trade`
   - 连接持有资金的 MetaMask / Rabby 钱包（Master Wallet）
   - 点击右上角设置或 API Agent，输入刚生成的 Agent Address
   - 钱包弹出签名请求，点击 `Approve Agent`（不消耗 Gas，链上仅记录授权映射）。
3. **资金确认**：
   - 确认 Master Wallet 已在 Hyperliquid L1 存入起始资金（如 $500 USDC）。

### 第三步：云端配置注入与空账本初始化 (5 分钟)
```bash
# 1. 在云端 /opt/xnlh/.env 中更新配置:
# EXCHANGE_TYPE=hyperliquid
# HL_MASTER_ADDRESS=0x...
# HL_AGENT_PRIVATE_KEY=0x...
# LIVE_TRADING_ENABLED=True

# 2. 就地初始化全新的干净账本 (500U 起步)
/opt/xnlh/.venv/bin/python quant/scripts/init_trading_db.py --capital 500.0 --db /opt/xnlh/data/trading_log.db --force
```

### 第四步：端到端体检与服务点火 (5 分钟)
```bash
# 1. 运行全系统体检门禁
python quant/scripts/healthcheck.py

# 2. 启动全新的 Hyperliquid 实盘服务
sudo systemctl start xnlh-real

# 3. 验证服务状态与日志
sudo systemctl status xnlh-real
tail -f /opt/xnlh/data/logs/real.log
```

### 第五步：验证收官
- 打开 Web Dashboard 检查：
  - 权益显示为 $500.00；
  - 交易记录为 0 笔；
  - 引擎活性正常刷新；
  - 静态股票池与行情源全部锁定 Hyperliquid。
- 正式宣告：**自托管、万分之0.9极低费率、Plan C 保本损时代的全新 Trade #1 启航！**

---

## 四、周末休市期轮换机制设计 (Weekend Rotation Shift: Tuesday -> Saturday)

> **决策背景**: 2026-09-08 首次轮换实证反思。原周二 12:00 UTC 处于实盘交易日，距离 14:00 UTC (22:00 北京时间) 美股开战仅 1.5 小时，容错窗口过窄，存在交易日运维风险。  
> **定案机制**: 自 2026-09-12 (周六) 割接起，**股票池轮换全面迁移至每周六 12:00 UTC (北京时间周六 20:00)**。

### 核心收益与机制保障
1. **天然零持仓与零交易风险**: 美股与韩股周末全天休市，全系统 100% 处于 FLAT 空仓状态，无持仓冲突、无强平风险。
2. **整周数据 100% 封闭敲定**: 周六 00:00 UTC 起，前一周周一至周五的全市场 1H K 线全部闭合，打分与评估杜绝任何未决数据或前视干扰。
3. **长达 48 小时复核缓冲**: 选股管线周六 20:00 跑完，周日全天可从容复核榜单与打分细节，周一早盘 08:00 (韩股) / 晚盘 22:00 (美股) 从容应战。
4. **Crontab 调整规范**:
   ```bash
   # 原周二 Cron (退役):
   # 0 12 * * 2 ... run_daily ...
   # 30 12 * * 2 ... _server_rotation_guard.py ...

   # 新周六 Cron (周六上线生效):
   0 12 * * 6 cd /opt/xnlh && XNLH_DATA_DIR=/opt/xnlh/data /opt/xnlh/.venv/bin/python -m quant.universe.run_daily >> /opt/xnlh/data/logs/universe.log 2>&1
   30 12 * * 6 cd /opt/xnlh && XNLH_DATA_DIR=/opt/xnlh/data /opt/xnlh/.venv/bin/python quant/scripts/_server_rotation_guard.py >> /opt/xnlh/data/logs/engine_restart.log 2>&1
   ```

---

## 五、二代后备因子研发路线图 (Next-Gen Alpha Factor Roadmap)

> **设计宗旨**: 任何单一 Alpha 因子的衰退不可避免，但底层量化基础设施永恒。基于已交付的 `FactorRegistry` 与 `BaseFactor` 可插拔协议，提前规划与研发后备因子矩阵，对抗单因子周期性磨损。

### 1. 现有主力因子瓶颈诊断
* **当前因子**: `dual_mode_1h` (开盘动量突破，Breakout Momentum)。
* **优势市况**: 单边牛市、强动量爆发期（盈亏比放大，胜率高）。
* **天然死穴**: 宽幅震荡市、窄幅锯齿市（假突破频繁割肉，产生慢刀磨损）。

### 2. 后备因子研发储备原则 (用户主导构思与定义)
* **用户主导设计**: 因子具体构想、市场微观逻辑、特征工程与触发条件由**用户全权主导构思与定义**，系统层不预设或猜测具体因子形态。
* **架构解耦就绪**: 交易系统底层已全面就绪可插拔的标准因子协议（`quant/trading/factor_base.py` 中的 `BaseFactor` 与 `@FactorRegistry.register`），用户敲定具体因子逻辑后，可零成本即插即用接入回测与实盘引擎。
* **演进目标**: 当单一大周期动量突破因子遭遇周期性磨损或失效时，能够迅速承载用户设计的后备新因子，平滑组合权益波动。

### 3. 新因子上线“四步铁律”准入流程
1. **OOS 滚动盲测**: 必须在 3 个月以上滚动回测窗口跑出 Sharpe $\ge 1.5$、Max Drawdown $\le 12\%$；
2. **低相关性审查**: 与现有 `dual_mode_1h` 收益相关性必须 $< 0.30$（杜绝换皮重复暴露）；
3. **影子纸面实盘 (Shadow Run)**: 云端挂载 2 周虚拟信号追踪，验证实盘滑点与成交率；
4. **灰度注资**: 验证达标后分配 20%~30% 仓位并行实盘。

---

## 六、后备工作排程管理总表 (Master Task Scheduling)

| 阶段 / 时间 | 核心目标 | 包含任务 | 负责人 / 动作 |
|:---|:---|:---|:---|
| **Phase 1~7 (本周六前)** | **Hyperliquid 生产割接** | T-01 ~ T-12: 云端 SDK 安装、部署清单、Testnet 10U 演练、周六点火 | 资深工程师静默推进，用户周六授权一次 |
| **Phase 8 (周六割接同步)** | **切换周末轮换** | 修改服务器 Crontab 周期为每周六 12:00 UTC，确立休市期换股制度 | 割接 SOP 内一并完成 |
| **UI 修缮 (割接后离线)** | **Web 面板 Toast 还原** | T-13: 补齐 `panel.css` 缺失的 `#toast-container` 与 `.toast` 毛玻璃滑入样式 | 静态文件修缮，无停机风险 |
| **Phase 9 (9月中旬)** | **二代后备因子研发** | 用户敲定因子构想与量化逻辑，编写因子模块并注册入 `FactorRegistry`，跑通 14D 滚动盲测 | 用户主导逻辑，工程师协同回测 |
| **Phase 10 (9月下旬)** | **多因子并行与资金配比** | 支持 `PortfolioManager` 多因子权重分配与多策略仓位管理 | 架构升级 |


