# 交接计划（2026-11-08 起，Claude 额度用完期间）

> claude 写。Claude 不在时，其他模型按本页做，Claude 回来后逐项审，审过才合入。方向见 [结果市场蓝图](PM_BLUEPRINT.md) 和 [平台远景](PLATFORM_VISION.md)。

## 一、谁都不能做的事

不管你是哪个模型，以下一律不做，遇到需要就停下，写进第五节等 Claude：

1. 不碰生产服务器：不 ssh 写入，不部署，不改 crontab，不重启服务。只读查看也不需要做。
2. 不碰交易：不启动 `xnlh-real`，不下单，不撤单，不读写 `.env`、私钥、钱包。
3. 不改规则文件：`AGENTS.md`、`CLAUDE.md`、`GEMINI.md`、根目录 `README.md`、`quant/research/README.md`、`quant/research/REGISTRY.md`。
4. 不改已冻结的规格（`quant/research/*_20261108.md` 中不带 `_result` 的那些），也不改 `quant-rs/` 和 `quant/trading/` 下的任何代码。
5. 不合入 `main`，不 `git push`。每个任务在自己的分支上提交，分支名 `lm/<任务编号>`，从当时的 `main` 切出。
6. 不读封存数据：加密币 2026-09-29 12:00 UTC 至 2026-11-08 24:00 UTC 这段（Hyperliquid、币安、Polymarket 的加密合约都算），评估日 2026-11-28 之前不读。下载时就要把这段切掉。
7. 下载新的数据源（不在第二节列出的）之前，先问 user，说清来源、文件名和大概体积。

## 二、可以做的任务

T1 至 T3 已完成，其他模型从 T4 开始。

每个任务做完：跑通测试，提交到自己的分支，在第五节写三行汇报（做了什么、测试结果、哪里没把握）。做不完或不确定就停，写下卡在哪里。

### T1 定价函数（已由 Claude 完成，2026-11-08，`pm_pricing.py`）
- 新建 `quant/research/pm_pricing.py`，纯函数，只依赖 numpy 和 scipy：
  - `binary_above(S, K, sigma, tau)`：到期时价格高于 K 的概率，零利率、零漂移，`N(d2)`，`d2 = (ln(S/K) − σ²τ/2) / (σ√τ)`。`tau` 以年为单位。
  - `touch_up(S, H, sigma, tau)`：到期前**触及**上方 H（H > S）的概率，连续监控，对数价格漂移 ν = −σ²/2：`b = ln(H/S)`，`P = N((−b + ντ)/(σ√τ)) + exp(2νb/σ²) · N((−b − ντ)/(σ√τ))`。
  - `touch_down(S, H, sigma, tau)`：触及下方 H（H < S），由 `touch_up` 按对称关系推出，并在测试里验证。
  - 边界：`tau <= 0` 时按当前是否已在目标一侧返回 0 或 1；已经触及的返回 1。
- 新建 `quant/tests/test_pm_pricing.py`，至少检验：
  - ν 取 0 时，`touch_up` 等于 `2·(1 − N(b/(σ√τ)))`；
  - `touch_up ≥ binary_above`（同样的 S、H=K、σ、τ）；
  - σ 增大时，触及概率单调增大；τ 增大时也单调增大；
  - 拿蒙特卡洛模拟（固定随机种子，至少 2 万条路径）对照，误差小于 0.01。
- 算例供核对：S=76000，H=90000，σ=0.5，τ=23/365，零漂移公式约 0.177。

### T2 波动率估计函数（已由 Claude 完成，同上）
- 在 `quant/research/pm_pricing.py` 里加：
  - `realized_vol(close_1m, window_minutes)`：1 分钟对数收益的标准差，按 `√525600` 年化；
  - `ewma_vol(close_1m, halflife_minutes)`：指数加权版本。
- 加测试：常数价格返回 0；用已知波动率生成的随机序列，估计值误差在 10% 以内。

### T3 录制数据读取（已由 Claude 完成，`pm_data.py`）
- 新建 `quant/research/pm_data.py`：`load(kind, coin, start, end, root)`，读取 `<root>/<kind>/<coin 目录名>/<YYYYMMDD_HH>.jsonl.gz`，按 `ts` 排序，返回 DataFrame。
  - 目录名规则和 `quant/scripts/onchain_recorder.py` 里的 `dir_name` 一致：`:` 换成 `_`，`#` 换成 `o`。
  - `book` 类型额外给出 `best_bid`、`best_ask`、`mid`；`bids` 和 `asks` 的元素是 `[价格, 数量, 订单数]`，价格和数量可能是字符串，要转成浮点数。
  - 一个文件由多段 gzip 拼成，用 `gzip.open` 逐行读即可；最后一段可能不完整，读到损坏处就停，不要报错退出。
- 测试数据：本机 `scratch/onchain-test/` 下有一份 4 分钟的试录数据（不在 git 里），用它手动跑一次；单元测试自己造两三行假数据。

### T4 Polymarket 短周期合约的历史（只下封存线之前）
- 找出 Polymarket 上 BTC 的 15 分钟、5 分钟涨跌系列。可以参考 `scratch/pm-tools/poly_daily.py` 的写法（gamma 接口找 `series`，`clob` 接口的 `prices-history` 取分钟价格）。
- **只下载 2026-09-29 12:00 UTC 之前结束的合约**，数据放 `data/research/raw/polymarket/short/`，不进 git。
- 先只下最近 30 天的合约试一下体积和速度，写进汇报，等 Claude 决定要不要全量下载。

## 三、要 user 或 Claude 才能做的（只记下，不要做）

- 部署链上录制器（新增服务，架构改动，要 user 回“部署录制器”，由 Claude 部署）。
- 下载币安秒级成交数据（体积大，要 user 同意）。
- 注册 AWS、下载 Hyperliquid S3 归档（要 user 开户，有流量费）。
- 任何引擎、执行、记账的改动。
- 冻结新的研究规格：规格必须由 Claude 写并提交，之后才能看数据。

## 四、Claude 回来后的审查顺序

1. 逐个分支看 diff 和测试，T1、T2 对照公式和蒙特卡洛重算一遍。
2. 通过的合入 `main`；不通过的写明原因留在分支上。
3. 接着做：部署录制器（如已获批）→ 冻结定价校准的规格 → 用录到的数据验证。

## 五、汇报（做完一项写一项）

| 日期 | 任务 | 分支 | 结果 | 没把握的地方 |
|---|---|---|---|---|
| | | | | |
