# T-OPS-32 第一阶段：三端符号契约必要性核查报告 (二次返工校准版)

- **任务标识**: `T-OPS-32-symbol-evidence`
- **执行 Agent**: `agy`
- **独立主审 Agent**: `codex`
- **源码基线**: `origin/main` @ `b3a8101e27a3c5136a0da2e1ab3069c9ac1e1574`
- **返工分支**: `agy/T-OPS-32-symbol-rework2`
- **主审审阅依据**: `origin/codex/T-OPS-32-symbol-review@98cb22f` (以及前序 `bc826b2`)
- **执行环境**: WSL (Ubuntu-24.04), Python 3.12 (`/home/man_shan_ji/xnlh-venv`), Go 1.22, Rust 1.99.0
- **执行日期**: 2026-10-15 (UTC)
- **核查目的**: 针对符号转换是否会造成行情漏读、持仓匹配失败或错误 wire 名进行必要性取证；区分本轮实测、历史自报、静态推导、未验证项与生产观察；遵循“有问题才做最小修复，没问题就结束这部分核查”原则，不为统一写法而做非必要重构。

---

## 一、环境现状、链接产物与证据可追溯性

### 1. 元数据基准
- **元数据文件**: `quant/data/hl_meta.json`
- **元数据文件 SHA256**: `e7208adf5d1bc740817063ee09d86aac5b53f3b1421ccf69fc759ce66b544e68` (大小 274,680 字节)
- **内容摘要**: 收录 215 个标的元数据，涵盖 `main`, `xyz`, `flx`, `io`, `cash`, `vntl`, `para`, `mkts`, `km`, `hyna`, `abcd` 等 DEX 命名空间。

### 2. 三端执行入口、产物来源与验证级别分界
- **Python 端**:
  - 核心入口: `quant/hl/symbols.py` (`SymbolResolver`)、`quant/hl/feed_watch.py` (`FeedWatcher`)
  - 辅助预处理: `quant/hl/broker.py` (`_from_api_name`)
  - 运行时: `/home/man_shan_ji/xnlh-venv/bin/python` (`PYTHONPATH=.`)
  - **证据等级:【本轮实测】**。在当前工作区环境下真实执行完整 54 组对照输入及私有库 `NO_DATA` 条件复现，结果完整归档于附录。
- **Go 端**:
  - 核心入口: `quant-go/pkg/hyperliquid/symbols.go` (`NormalizeSymbol`, `ToAPICoin`)
  - 执行方式: 在 `quant-go/` 目录下通过 scratch 内源码文件运行 `go run ../scratch/reproduce_go.go`，避免不支持 stdin 的 `go run -` 命令。
  - **证据等级:【本轮实测】**。在当前工作区下真实执行并验证 5 标的及主流币的 wire 转换与归一化逻辑。
- **Rust 端**:
  - 核心入口: `quant-rs/crates/hl-client/src/client.rs` (`resolve_hl_api_coin`, `from_hl_api_coin`)
  - 链接产物状态: 历史构建缓存中存在 `libhl_client-dff9dafde6125121.rlib`，但缺少与当前 commit SHA 及工作区源码的物理绑定证据。按规则要求本单不进行耗时的全量重新构建，因此 Rust 侧结果严格归类为**【历史离线运行记录 / 静态源码核对推导】**，保留未在当前 commit 干净构建验证的证据缺口。
  - 命令状态: 归档命令调整为基于独立 scratch 源码文件的编译运行模板，并明确标注为“复现模板，未执行”。
- **生产观察状态界定**:
  - **本单未连接、未读取、未写入生产环境**。
  - 报告中涉及生产状态之处，仅保留已有历史工单明确记录的事实，严禁在未查生产的情况下生成新的生产结论。

---

## 二、四个入口与职责边界明确定义

在对账与交易体系中，符号流转存在四个独立入口，职责各不相同，不能互相代替：

1. **入口 1: Python `SymbolResolver` 直接转换 (`quant/hl/symbols.py`)**:
   - `to_hl_symbol(s)`: 内部名称 -> 数据库表/列代码 (如 `CRWV` -> `XYZ-CRWV`, `SAMSUNG` -> `XYZ-SMSN`, `BTC` -> `BTC`)；
   - `from_hl_symbol(hl_s)`: 接收代码 -> 内部规范名 (仅处理 `XYZ-` 前缀与已知别名，未设计处理 `xyz:` 冒号前缀)；
   - `to_api_name(s)`: 内部代码 -> 交易所 Wire Coin (如 `CRWV` -> `xyz:CRWV`, `SAMSUNG` -> `xyz:SMSN`, `BTC` -> `BTC`)。

2. **入口 2: Python Broker 预处理转换 (`quant/hl/broker.py`)**:
   - `_from_api_name(coin)`: 在调用 `resolver.from_hl_symbol` 之前，增加了预处理逻辑：
     `clean = coin.split(":")[-1] if ":" in coin else coin`
     此逻辑专用于 Broker 从交易所 WebSocket / REST 回报中提取 coin。
   - **重要边界**: **Python Broker 仅服务于 Python 侧回测/工具链，绝不代表当前 Rust 实盘引擎！**

3. **入口 3: Rust 实盘引擎出入站转换 (`quant-rs/crates/hl-client/src/client.rs`)**:
   - **出站 (下单/撤单/条件单/深度)**: `resolve_hl_api_coin(sym)` 将内部标的转换为 wire coin（如 `SAMSUNG` -> `xyz:SMSN`）；
   - **入站 (持仓/订单/成交)**: `from_hl_api_coin(api_coin)` 将交易所 wire coin 转换为引擎内部 `quant_core::Symbol` 规范名（如 `xyz:SMSN` -> `SAMSUNG`）。
   - **重要事实**: 实盘 `xnlh-real` 的订单出站与持仓接收**仅由此入口执行**，不经过任何 Python 代码。

4. **入口 4: Go 控制台与对账转换 (`quant-go/pkg/hyperliquid/symbols.go`)**:
   - `NormalizeSymbol(sym)`: 归一化任意来源的标的为内部规范名（用于 `reconcile.go` 对账与监控）；
   - `ToAPICoin(sym)`: 转换为交易所 wire coin（用于 `client.go` 查询）。

---

## 三、现役 5 标的与主流资产实测分列矩阵

当前生产实盘在役 5 标的 (`CRWV`, `GME`, `HIMS`, `SAMSUNG`, `SOXL`) 与主网主流资产 (`BTC`, `ETH`, `SOL`) 实测分列如下：

> **来源标注**:
> - 入口 1 及 Python 出站 Wire: **【Python实测】**；入口2为复制Broker预处理函数的等价逻辑执行，未实例化或调用真实Broker
> - 入口 4 及 Go 出站 Wire: **【本轮实测】**
> - 入口 3 及 Rust 出站 Wire: **【历史离线记录 / 静态源码核对推导（构建绑定缺口保留）】**

| 标的与输入形式 | 标的属性 | 入口 1: Python Resolver (`from_hl`) | 入口 2: Python Broker (`_from_api_name`) | 入口 3: Rust 入站 (`from_hl_api_coin`) | 入口 4: Go 归一 (`NormalizeSymbol`) | Python 出站 Wire (`to_api_name`) | Rust 出站 Wire (`resolve_hl`) | Go 出站 Wire (`ToAPICoin`) | 判定说明 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`CRWV`** | 在役规范名 | CRWV | CRWV | CRWV | CRWV | xyz:CRWV | xyz:CRWV | xyz:CRWV | ✅ 完全一致 |
| **`XYZ-CRWV`** | 在役库名 | CRWV | CRWV | CRWV | CRWV | xyz:CRWV | xyz:CRWV | xyz:CRWV | ✅ 完全一致 |
| **`xyz:CRWV`** | 在役Wire名 | **XYZ:CRWV** (1) | CRWV | CRWV | CRWV | xyz:CRWV | xyz:CRWV | xyz:CRWV | ⚠️ 入口 1 差异 |
| **`GME`** | 在役规范名 | GME | GME | GME | GME | xyz:GME | xyz:GME | xyz:GME | ✅ 完全一致 |
| **`XYZ-GME`** | 在役库名 | GME | GME | GME | GME | xyz:GME | xyz:GME | xyz:GME | ✅ 完全一致 |
| **`xyz:GME`** | 在役Wire名 | **XYZ:GME** (1) | GME | GME | GME | xyz:GME | xyz:GME | xyz:GME | ⚠️ 入口 1 差异 |
| **`HIMS`** | 在役规范名 | HIMS | HIMS | HIMS | HIMS | xyz:HIMS | xyz:HIMS | xyz:HIMS | ✅ 完全一致 |
| **`XYZ-HIMS`** | 在役库名 | HIMS | HIMS | HIMS | HIMS | xyz:HIMS | xyz:HIMS | xyz:HIMS | ✅ 完全一致 |
| **`xyz:HIMS`** | 在役Wire名 | **XYZ:HIMS** (1) | HIMS | HIMS | HIMS | xyz:HIMS | xyz:HIMS | xyz:HIMS | ⚠️ 入口 1 差异 |
| **`SAMSUNG`** | 在役规范名 | SAMSUNG | SAMSUNG | SAMSUNG | SAMSUNG | xyz:SMSN | xyz:SMSN | xyz:SMSN | ✅ 完全一致 |
| **`SMSN`** | 交易所短名 | SAMSUNG | SAMSUNG | SAMSUNG | SAMSUNG | xyz:SMSN | xyz:SMSN | xyz:SMSN | ✅ 完全一致 |
| **`XYZ-SMSN`** | 在役库名 | SAMSUNG | SAMSUNG | SAMSUNG | SAMSUNG | xyz:SMSN | xyz:SMSN | xyz:SMSN | ✅ 完全一致 |
| **`xyz:SMSN`** | 在役Wire名 | SAMSUNG (2) | SAMSUNG | SAMSUNG | SAMSUNG | xyz:SMSN | xyz:SMSN | xyz:SMSN | ✅ 完全一致 |
| **`SOXL`** | 在役规范名 | SOXL | SOXL | SOXL | SOXL | xyz:SOXL | xyz:SOXL | xyz:SOXL | ✅ 完全一致 |
| **`XYZ-SOXL`** | 在役库名 | SOXL | SOXL | SOXL | SOXL | xyz:SOXL | xyz:SOXL | xyz:SOXL | ✅ 完全一致 |
| **`xyz:SOXL`** | 在役Wire名 | **XYZ:SOXL** (1) | SOXL | SOXL | SOXL | xyz:SOXL | xyz:SOXL | xyz:SOXL | ⚠️ 入口 1 差异 |
| **`BTC`** | 原生加密 | BTC | BTC | BTC | BTC | BTC | BTC | BTC | ✅ 完全一致 |
| **`ETH`** | 原生加密 | ETH | ETH | ETH | ETH | ETH | ETH | ETH | ✅ 完全一致 |
| **`SOL`** | 原生加密 | SOL | SOL | SOL | SOL | SOL | SOL | SOL | ✅ 完全一致 |
| **`AAPL`** | 备选股票 | AAPL | AAPL | AAPL | AAPL | xyz:AAPL | xyz:AAPL | xyz:AAPL | ✅ 完全一致 |
| **`xyz:AAPL`** | 备选Wire名 | **XYZ:AAPL** (1) | AAPL | AAPL | AAPL | xyz:AAPL | xyz:AAPL | xyz:AAPL | ⚠️ 入口 1 差异 |

- **注 (1)**: Python `SymbolResolver.from_hl_symbol` 仅剥离 `XYZ-`，未剥离 `xyz:`。
- **注 (2)**: `xyz:SMSN` 在 Python Resolver 中能正确返回 `SAMSUNG`，是因为 `REVERSE_CROSS_ALIASES` 显式硬编码了 `'XYZ:SMSN': 'SAMSUNG'`，恰好命中了剥离后的残余字符串。

---

## 四、54 组典型用例全矩阵对照

除上述 5 标的与主流资产外，对照其余 33 组扩展输入（含非 xyz DEX、USDT 后缀、大小写、空白及未知资产）：

> **来源标注**:
> - Python 列 (`from_hl`, `to_api`): **【本轮实测】** (对应附录 1 脚本执行结果)
> - Go 扩展列 (`Normalize`, `ToAPICoin`): **【静态源码推导】**；附录3仅运行第三节21个输入，未覆盖本节全部扩展输入
> - Rust 列 (`from_hl`, `resolve_hl`): **【历史离线记录 / 静态源码核对推导（构建绑定缺口保留）】**

| 输入用例 | 测试类别 | Python `from_hl` | Go `Normalize` | Rust `from_hl` | Python `to_api` | Go `ToAPICoin` | Rust `resolve_hl` | 差异归类与说明 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`NVDA`** | 普通股票 | NVDA | NVDA | NVDA | xyz:NVDA | xyz:NVDA | xyz:NVDA | 一致 |
| **`XYZ-NVDA`** | 普通股票库名 | NVDA | NVDA | NVDA | xyz:NVDA | xyz:NVDA | xyz:NVDA | 一致 |
| **`xyz:NVDA`** | 普通股票Wire名 | XYZ:NVDA | NVDA | NVDA | xyz:NVDA | xyz:NVDA | xyz:NVDA | 差异 A (Python Resolver 未剥 `xyz:`) |
| **`XYZ:SMSN`** | 跨所别名变体 | SAMSUNG | SAMSUNG | XYZ:SMSN | xyz:SMSN | XYZ:SMSN | XYZ:SMSN | 差异 C (Rust 仅 trim 小写 `xyz:`) |
| **`SKHYNIX`** | 跨所别名长名 | SKHYNIX | SKHYNIX | SKHYNIX | xyz:SKHX | xyz:SKHX | xyz:SKHX | 一致 |
| **`SKHX`** | 跨所别名短名 | SKHYNIX | SKHYNIX | SKHYNIX | xyz:SKHX | xyz:SKHX | xyz:SKHX | 一致 |
| **`XYZ-SKHX`** | 跨所别名库名 | SKHYNIX | SKHYNIX | SKHYNIX | xyz:SKHX | xyz:SKHX | xyz:SKHX | 一致 |
| **`xyz:SKHX`** | 跨所别名Wire名 | SKHYNIX | SKHYNIX | SKHYNIX | xyz:SKHX | xyz:SKHX | xyz:SKHX | 一致 (命中别名硬编码) |
| **`XYZ:SKHX`** | 跨所别名变体 | SKHYNIX | SKHYNIX | XYZ:SKHX | xyz:SKHX | XYZ:SKHX | XYZ:SKHX | 差异 C (Rust 仅 trim 小写 `xyz:`) |
| **`FLX-TSLA`** | 非 xyz DEX 库名 | FLX-TSLA | FLX-TSLA | FLX-TSLA | flx:TSLA | xyz:FLX-TSLA | xyz:FLX-TSLA | 差异 B (非 xyz 命名空间推导) |
| **`flx:TSLA`** | 非 xyz DEX Wire名| FLX:TSLA | TSLA | FLX:TSLA | flx:TSLA | flx:TSLA | flx:TSLA | 差异 B (命名空间保留 vs 剥离) |
| **`io:CRCL`** | 非 xyz DEX Wire名| IO:CRCL | CRCL | IO:CRCL | XYZ-IO:CRCL | io:CRCL | io:CRCL | 差异 B (命名空间保留 vs 剥离) |
| **`vntl:PURR`**| 非 xyz DEX Wire名| VNTL:PURR | PURR | VNTL:PURR | XYZ-VNTL:PURR | vntl:PURR | vntl:PURR | 差异 B (命名空间保留 vs 剥离) |
| **`xyz:CUSTOM`**| 自定义标的 | XYZ:CUSTOM | CUSTOM | CUSTOM | XYZ-XYZ:CUSTOM | xyz:CUSTOM | xyz:CUSTOM | 差异 B/E (未知非标准输入) |
| **`BTCUSDT`** | USDT 后缀 | BTC | BTC | BTCUSDT | BTC | xyz:BTCUSDT | xyz:BTCUSDT | 差异 D (USDT 容错口径不同) |
| **`BTC:USDT`** | 冒号 USDT 后缀 | BTC: | BTC | BTC:USDT | XYZ-BTC: | BTC:USDT | BTC:USDT | 差异 D (USDT 容错口径不同) |
| **`AAPLUSDT`** | 股票 USDT 后缀 | AAPL | AAPL | AAPLUSDT | xyz:AAPL | xyz:AAPLUSDT | xyz:AAPLUSDT | 差异 D (USDT 容错口径不同) |
| **`XYZ-AAPLUSDT`**| 库名带 USDT | AAPL | AAPL | AAPLUSDT | XYZ-AAPLUSDT | xyz:AAPLUSDT | xyz:AAPLUSDT | 差异 D (USDT 容错口径不同) |
| **`SAMSUNGUSDT`**| 别名带 USDT | SAMSUNG | SAMSUNG | SAMSUNGUSDT| xyz:SMSN | xyz:SAMSUNGUSDT| xyz:SAMSUNGUSDT| 差异 D (USDT 容错口径不同) |
| **`SMSNUSDT`** | 别名带 USDT | SAMSUNG | SAMSUNG | SMSNUSDT | xyz:SMSN | xyz:SMSNUSDT | xyz:SMSNUSDT | 差异 D (USDT 容错口径不同) |
| **`SKHYNIXUSDT`**| 别名带 USDT | SKHYNIX | SKHYNIX | SKHYNIXUSDT| xyz:SKHX | xyz:SKHYNIXUSDT| xyz:SKHYNIXUSDT| 差异 D (USDT 容错口径不同) |
| **`SKHXUSDT`** | 别名带 USDT | SKHYNIX | SKHYNIX | SKHXUSDT | xyz:SKHX | xyz:SKHXUSDT | xyz:SKHXUSDT | 差异 D (USDT 容错口径不同) |
| **` btc `** | 首尾空白 | BTC | BTC | BTC | BTC | BTC | BTC | 一致 |
| **`btc`** | 全小写 | BTC | BTC | BTC | BTC | BTC | BTC | 一致 |
| **` aApL `** | 混合大小写+空白 | AAPL | AAPL | AAPL | xyz:AAPL | xyz:AAPL | xyz:AAPL | 一致 |
| **`xyz:smsn`** | 小写 Wire 名 | SAMSUNG | SAMSUNG | SAMSUNG | xyz:SMSN | xyz:smsn | xyz:smsn | 差异 C (冒号原样返回保留大小写) |
| **` xyz:aapl `** | 带空格 Wire 名 | XYZ:AAPL | AAPL | AAPL | xyz:AAPL | xyz:aapl |  xyz:aapl | 差异 A/C (未 strip 冒号与空白) |
| **`  XYZ-SMSN  `**| 带空格库名 | SAMSUNG | SAMSUNG | SAMSUNG | xyz:SMSN | xyz:SMSN | xyz:SMSN | 一致 |
| **`UNKNOWN`** | 未收录标的 | UNKNOWN | UNKNOWN | UNKNOWN | XYZ-UNKNOWN | xyz:UNKNOWN | xyz:UNKNOWN | 外部协议命名规范不同 |
| **`XYZ-UNKNOWN`**| 未收录库名 | UNKNOWN | UNKNOWN | UNKNOWN | XYZ-UNKNOWN | xyz:UNKNOWN | xyz:UNKNOWN | 外部协议命名规范不同 |
| **`xyz:UNKNOWN`**| 未收录 Wire 名 | XYZ:UNKNOWN | UNKNOWN | UNKNOWN | XYZ-XYZ:UNKNOWN| xyz:UNKNOWN | xyz:UNKNOWN | 差异 A (未剥 `xyz:`) |
| **`NONEXISTENT`**| 未收录标的 | NONEXISTENT| NONEXISTENT| NONEXISTENT| XYZ-NONEXISTENT| xyz:NONEXISTENT| xyz:NONEXISTENT| 外部协议命名规范不同 |
| **`""`** | 空字符串 | "" | "" | "" | XYZ- | xyz: | xyz: | 防御性边界，无实际业务含义 |

---

## 五、差异分类、性质界定与调用链取证

### 1. `feed_watch` 在输入 Wire 标的时返回 `NO_DATA` 的行为复现与证据取证

- **行为复现**:
  在隔离私有 SQLite 数据库（写入当前 UTC 时间的新鲜 `CRWV` 记录）中真实运行：
  - 输入规范名 `["CRWV"]`: 返回 `status: FRESH, lag_hours: 0.0`；
  - 输入 wire 名 `["xyz:CRWV"]`: 返回 `status: NO_DATA, lag_hours: 9999.0`。
  （完整自包含复现脚本见附录 2）

- **原因剖析**:
  - `feed_watch.py:231` 调用了 `self.resolver.from_hl_symbol(sym)`；
  - 输入 `xyz:CRWV` 时，`from_hl_symbol` 仅剥离 `XYZ-`，未剥离 `xyz:`，导致 `clean_sym` 变成 `XYZ:CRWV`；
  - 后续生成的 SQL 查询条件为：
    `SELECT MAX(ts) FROM ohlcv_1h WHERE symbol = 'XYZ:CRWV' OR symbol = 'XYZ-XYZ:CRWV' OR symbol = 'XYZ:CRWVUSDT'`
  - 数据库中存储的记录符号为规范代码 `CRWV`，SQL 查询未命中返回 `None`，因此判定为 `NO_DATA`。

- **接口源码注释准确核查**:
  - `feed_watch.py:70` (`fetch_candles`):
    `:param symbol: 内部符号 (如 AAPL, TSLA, BTC)` —— **源码此处明确注明了“内部符号”**；
  - `feed_watch.py:159` (`sync_candles_to_db`):
    `:param symbols: 标的列表` —— **源码仅写“标的列表”，未写“内部”，亦未明确禁止 wire 名**；
  - `feed_watch.py:210` (`check_candles_freshness`):
    `:param symbols: 待检查标的列表` —— **源码仅写“待检查标的列表”，未写“内部”，亦未明确禁止 wire 名**。

- **契约界定与客观评估**:
  - 由于 `sync_candles_to_db` 与 `check_candles_freshness` 的 docstring 未显式注明“内部符号”或禁止 wire 名，**不能据此断言所有外部传入 wire 名的行为都属于使用者违约**；
  - 真实技术事实是：函数入参为泛型 `List[str]`，内部逻辑依赖了仅能处理 `XYZ-` 的 `from_hl_symbol`，导致在特定输入 `xyz:CRWV` 下产生未预期的 `NO_DATA`；
  - **静态调用链核查**:
    1. `quant/universe/data_refresh.py:208`: 传入 `symbols` 来自 `hl_meta.json` 键名（如 `XYZ-CRWV`），能被 `from_hl_symbol` 正常解析；
    2. `quant/scripts/backfill_hl_history.py:92`: 传入前先经过 `resolver.from_hl_symbol` 净化；
    3. 自动化单测 `quant/tests/test_hl_signal_auditor.py`: 传入规范名 `NVDA`, `AAPL`。
  - **未知性保留**: 全仓既有静态代码中未见直接传入 `xyz:CRWV` 的调用；但交互式排查、CLI 或历史调用是否存在此类输入，**尚无日志证据能够证明或排除**。故本报告严格保留此项为“特定输入条件下的复现事实”，不扩大定性为系统故障，亦不宣称对线上绝对零影响。

### 2. 差异分类与性质界定（严格区分执行、推导、未验证与生产观察）

#### 差异 A: Python `SymbolResolver.from_hl_symbol` 缺少 `xyz:` 前缀剥离
- **结果（证据等级按第一节及矩阵标注）**: 输入 `"xyz:AAPL"` 时，`from_hl_symbol` 返回 `"XYZ:AAPL"`。
- **静态推导**: `quant/hl/broker.py:190` 在调用前增加了 `split(":")[-1]`，故经由 Broker 接收的 `pos["coin"]` 能正确归一为 `AAPL`。但 Broker 逻辑独立于 `SymbolResolver`。
- **未验证项**: 除 `broker.py` 外，若其他 Python 业务组件未做切分直接将 wire 名传入 `from_hl_symbol`，解析将不符合内部代码预期。
- **生产观察**: 本阶段未连接或访问生产环境，无本轮直接运行日志证据。依据历史代码静态核查，当前在役 Python 调度层均传递规范名。

#### 差异 B: 非 xyz Builder DEX 标的跨端命名空间差异
- **结果（证据等级按第一节及矩阵标注）**:
  - 对于 `flx:TSLA`: Go 剥离前缀返回 `TSLA`；Rust 保留为 `FLX:TSLA`；Python Resolver 返回 `FLX:TSLA`（Broker 返回 `TSLA`）。
  - 对于 `FLX-TSLA`: Python 查元数据输出 `flx:TSLA`；Rust 与 Go 输出 `xyz:FLX-TSLA`。
- **静态推导与约束**:
  **禁止建议无条件剥离冒号前缀**！Hyperliquid 存在多个 Builder DEX，不同 DEX 命名空间下可能存在同名基础资产（例如 `flx:TSLA` 与 `xyz:TSLA` 代表不同市场的合约）。盲目剥离命名空间会导致不同资产被错误混淆。
- **未验证项**: 多 DEX 同时持仓时的跨端对账与撮合未做真实环境验证。
- **生产观察**: 本阶段未访问生产环境。本报告未核对生产实时配置或持仓，不能判定当前第三方DEX资产是否存在；以上仅为指定输入的转换对照，不证明多DEX完整调用链正确。

#### 差异 C: Rust / Go Wire 转换中的大小写与空格穿透
- **结果（证据等级按第一节及矩阵标注）**: Rust `resolve_hl_api_coin` 对带冒号输入返回原字符串；Go `ToAPICoin` 会先TrimSpace，但保留大小写（两者对 `"xyz:smsn"` 均返回 `"xyz:smsn"`）。
- **静态推导**: `quant_core::Symbol` 仅做 `s.into().trim().to_uppercase()`，并不负责剥离命名空间或矫正 wire 格式。但实盘中 `Symbol` 存入的均是规范大写资产名（如 `SAMSUNG`），传入 `resolve_hl_api_coin` 时走入别名分支输出 `xyz:SMSN`。
- **未验证项**: 外部若向 Rust 下单接口注入畸形非规范 wire 字符串时的交易所拒绝行为。
- **生产观察**: 本阶段未访问生产，无本次运行日志证据；此前仅见历史离线/只读审查记录出现过规范 wire 名，本轮不更新生产结论。

#### 差异 D: USDT 伪后缀与外部协议差异
- **结果（证据等级按第一节及矩阵标注）**: Python 显式兼容 `BTCUSDT`；Go 在 `Normalize` 兼容而在 `ToAPICoin` 不兼容；Rust 完全不识别。
- **静态推导**: 属于币安时代遗留格式，外部协议表达不同不属于当前系统缺陷。
- **生产观察**: 静态配置核对已完全淘汰 `USDT` 描述，本阶段未访问生产。

---

## 六、可复现脚本、准确命令与归档

为保证证据真实、命令有效、限制明确，相关复现代码与执行方式归档如下：

### 1. Python 完整 54 用例及 5 标的实测脚本
在工作区根目录下执行：
```bash
PYTHONPATH=. /home/man_shan_ji/xnlh-venv/bin/python scratch/reproduce_python_54.py
```
源码文件 `scratch/reproduce_python_54.py` 内容归档：
```python
from quant.hl.symbols import SymbolResolver

resolver = SymbolResolver()

def broker_from_api_name(coin: str) -> str:
    clean = coin.split(":")[-1] if ":" in coin else coin
    return resolver.from_hl_symbol(clean)

cases = [
    # 在役 5 标的 + 主流币
    "CRWV", "XYZ-CRWV", "xyz:CRWV",
    "GME", "XYZ-GME", "xyz:GME",
    "HIMS", "XYZ-HIMS", "xyz:HIMS",
    "SAMSUNG", "SMSN", "XYZ-SMSN", "xyz:SMSN",
    "SOXL", "XYZ-SOXL", "xyz:SOXL",
    "BTC", "ETH", "SOL",
    "AAPL", "xyz:AAPL",
    # 其余33个扩展输入；连同上面21个输入共54个
    "NVDA", "XYZ-NVDA", "xyz:NVDA",
    "XYZ:SMSN", "SKHYNIX", "SKHX", "XYZ-SKHX", "xyz:SKHX", "XYZ:SKHX",
    "FLX-TSLA", "flx:TSLA", "io:CRCL", "vntl:PURR", "xyz:CUSTOM",
    "BTCUSDT", "BTC:USDT", "AAPLUSDT", "XYZ-AAPLUSDT",
    "SAMSUNGUSDT", "SMSNUSDT", "SKHYNIXUSDT", "SKHXUSDT",
    " btc ", "btc", " aApL ", "xyz:smsn", " xyz:aapl ", "  XYZ-SMSN  ",
    "UNKNOWN", "XYZ-UNKNOWN", "xyz:UNKNOWN", "NONEXISTENT", ""
]

print(f"{'Input':<16} | {'from_hl':<16} | {'to_api':<16} | {'broker':<16}")
print("-" * 70)
for sym in cases:
    f_res = resolver.from_hl_symbol(sym)
    t_res = resolver.to_api_name(sym)
    b_res = broker_from_api_name(sym)
    print(f"{sym:<16} | {f_res:<16} | {t_res:<16} | {b_res:<16}")
```

### 2. Python 私有 SQLite 库 `NO_DATA` 条件复现脚本
在工作区根目录下执行：
```bash
PYTHONPATH=. /home/man_shan_ji/xnlh-venv/bin/python scratch/reproduce_feed_no_data.py
```
源码文件 `scratch/reproduce_feed_no_data.py` 内容归档：
```python
import os
import sqlite3
from datetime import datetime, timezone
from quant.hl.feed_watch import FeedWatcher

db_path = "scratch/temp_feed_test.db"
if os.path.exists(db_path):
    os.remove(db_path)

with sqlite3.connect(db_path) as conn:
    conn.execute("""
        CREATE TABLE ohlcv_1h (
            ts TEXT,
            symbol TEXT,
            open REAL,
            high REAL,
            low REAL,
            close REAL,
            volume REAL,
            PRIMARY KEY (ts, symbol)
        )
    """)
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    conn.execute(
        "INSERT INTO ohlcv_1h VALUES (?, ?, 100.0, 105.0, 99.0, 102.0, 1000.0)",
        (now_str, "CRWV")
    )
    conn.commit()

watcher = FeedWatcher(db_path=db_path)

# 1. 传入规范内部标的 "CRWV" -> 返回 FRESH
res_internal = watcher.check_candles_freshness(["CRWV"])
print("Input 'CRWV' status:", res_internal["details"].get("CRWV", {}).get("status"))

# 2. 传入 wire 标的 "xyz:CRWV" -> 返回 NO_DATA
res_wire = watcher.check_candles_freshness(["xyz:CRWV"])
print("Input 'xyz:CRWV' status:", res_wire["details"].get("XYZ:CRWV", {}).get("status"))

if os.path.exists(db_path):
    os.remove(db_path)
```

### 3. Go 符号与对账入口实测脚本
在 `quant-go/` 目录下执行：
```bash
go run ../scratch/reproduce_go.go
```
源码文件 `scratch/reproduce_go.go` 内容归档：
```go
package main

import (
	"fmt"
	"xnlh/ops/pkg/hyperliquid"
)

func main() {
	cases := []string{
		"CRWV", "XYZ-CRWV", "xyz:CRWV",
		"GME", "XYZ-GME", "xyz:GME",
		"HIMS", "XYZ-HIMS", "xyz:HIMS",
		"SAMSUNG", "SMSN", "XYZ-SMSN", "xyz:SMSN",
		"SOXL", "XYZ-SOXL", "xyz:SOXL",
		"BTC", "ETH", "SOL",
		"AAPL", "xyz:AAPL",
	}
	fmt.Printf("%-16s | %-16s | %-16s\n", "Input", "NormalizeSymbol", "ToAPICoin")
	fmt.Println("---------------------------------------------------------")
	for _, sym := range cases {
		fmt.Printf("%-16s | %-16s | %-16s\n", sym, hyperliquid.NormalizeSymbol(sym), hyperliquid.ToAPICoin(sym))
	}
}
```

### 4. Rust 符号转换复现模板（【复现模板，未执行】）
> **重要限制说明**:
> 当前新 worktree 无 `quant-rs/target` 编译产物；历史编译缓存存在 `libhl_client-dff9dafde6125121.rlib`，但缺少与当前 commit SHA 的物理绑定哈希。本单按规程不重新运行耗时的 `cargo build`，故本脚本仅作为离线编译模板保留，**未在当前 commit 重新编译执行**。

源码模板文件 `scratch/reproduce_rust.rs` 内容归档：
```rust
// 复现模板源码，供独立验证环境参考
fn main() {
    let cases = [
        "CRWV", "XYZ-CRWV", "xyz:CRWV",
        "GME", "XYZ-GME", "xyz:GME",
        "HIMS", "XYZ-HIMS", "xyz:HIMS",
        "SAMSUNG", "SMSN", "XYZ-SMSN", "xyz:SMSN",
        "SOXL", "XYZ-SOXL", "xyz:SOXL",
        "BTC", "ETH", "SOL",
        "AAPL", "xyz:AAPL",
    ];
    for sym in &cases {
        println!("{:<16} | resolve: {:<16} | from: {:<16}",
                 sym,
                 hl_client::client::resolve_hl_api_coin(sym),
                 hl_client::client::from_hl_api_coin(sym));
    }
}
```
复现编译运行模板命令：
```bash
# 【复现模板，未执行】
# 从工作区根目录执行，先确认对应rlib存在并绑定待验证源码；否则停止
rustc --edition=2021 --extern hl_client=quant-rs/target/debug/deps/libhl_client-dff9dafde6125121.rlib \
      -L dependency=quant-rs/target/debug/deps \
      scratch/reproduce_rust.rs -o scratch/reproduce_rust && ./scratch/reproduce_rust
```

---

## 七、核查结论与停止条件

1. **第一阶段核查结论**:
   - 现役生产 5 标的（`CRWV`, `GME`, `HIMS`, `SAMSUNG`, `SOXL`）与原生主流币（`BTC`, `ETH`, `SOL`）的规范名、交易所 Wire Coin（`xyz:SMSN`, `xyz:CRWV`, `BTC`）与持仓归一化往返在各端实际执行或静态逻辑中**完全对齐**；
   - `feed_watch` 对 `xyz:CRWV` 返回 `NO_DATA` 的行为已通过私有库实测复现；源码注释显示 `sync` 与 `check` 未禁止 wire 输入，属于未强类型约束导致的特定输入未命中，静态调用链未见直接传入 wire 名，保留未知性；
   - **本单停止于证据核查与材料校准，不修改任何业务代码**，符合“有问题才做最小修复，没问题就结束这部分核查”原则。

2. **保留项与审批边界**:
   - Rust 端未在当前源码干净重建绑定的缺口继续保留；
   - 原 T-OPS-32 物理历史库路径整理（拔软链、区分角色配置）与潜在调用闭包计划**继续保留**；
   - 本阶段证据待 codex 验收，未经单独批准**不推进业务代码修复、不拔链、不改路径、不合入 main、不操作生产**。


## 八、codex 独立验收（2026-10-15 05:34:05 UTC）

- 来源agy二次返工0291cf4418bb2ee516b747f9fb634aa7a5f9ec55，业务基线main@b3a8101。直接提取本报告原附录源码执行，非仅接受自报结果。
- Python实际输入54个而非原称46个；第三节21行、扩展节33行，与54个Python from/to输出逐行核对一致。Broker列仅执行归档的预处理等价函数，不声称实例化实际Broker或覆盖其调用链。
- Go直接编译执行归档文件，退出0，21个输入的Normalize/ToAPICoin与表格一致；GOPROXY=off、GOSUMDB=off、GOTOOLCHAIN=local。扩展节Go其余输入仅静态推导，不混为本次完整实测。
- Python私有SQLite脚本退出0，CRWV为FRESH、xyz:CRWV为NO_DATA。源码原样提取至scratch私有临时目录，原脚本固定相对库名只在该私有目录生效；结束后删除私有目录及库，不读写原库，不请求网络。
- 元数据SHA与报告e7208adf…逐字匹配；输入、输出及退出码收据为本地scratch/ops32-review/review-0291.json。临时辅助脚本清理，保留收据。Rust只核对既有源码逻辑和模板语法，不构建、不链接或执行；当前源码产物绑定及完整订单/持仓链路验证缺口保留。
- 本轮限定证据整理验收通过；T-OPS-32总项仍未完成，路径计划保持待确认。没有本次生产观察或生产操作，不扩大为系统无缺陷证明。最终候选codex/T-OPS-32-symbol-acceptance，仅本报告与TASK_BOARD；旧agy候选与codex审阅分支保留追溯，不重复合入。
