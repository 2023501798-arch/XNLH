# M1供应商目录与上新差分：实施记录（2026-10-29，codex）

状态：已本地实施，定向/公开接口核验通过，固定业务1855b03完整门禁13/13通过，直接退出0。未合入/部署。
用户在[三批计划](MULTI_DEX_NEW_LISTINGS_PLAN_CODEX_20261029.md)后明确“开始”，批准本轮M1；
批准人user，日期2026-10-29，原消息无可核实精确秒数。不代表M2/M3或生产操作授权。
源码起点origin/main=02defae，先在独立分支重放自己的计划提交；不合入b32c1c0部署记录分支。

## 1. 本批交付与文件闭包

- 新增quant/hl/instruments.py：公共元数据目录、严格结构校验、持续差分、读目录/解析、单写者锁、
  同目录临时文件fsync/原子替换、只读check/diff。仅Python标准库；WSL fcntl锁。
- quant/hl/client.py：通过原_info客户端增加完整meta/context读取，原拆分getter保持原返回；
  新增catalog-discover/check/diff显式命令，不能误入原_demo账户/元数据落盘路径。
- 新增contracts/instrument-universe.rules.json及cases：四个优先DEX、请求/时效预算、
  discovery_only模式、空的已审核品类映射。未来DEX可发现；没有任何selection/execution启用能力。
- contracts/manifest.json登记第四类契约，既有三类未删；对应日历索引测试更新精确集合，不删除原断言。
- 两套deploy清单补两件JSON；原hl/*.py自动收编已覆盖新模块。Go发布测试补模块和JSON必备断言。
  只准备载荷闭包，没有运行部署命令、写服务器或新建服务。
- 新增test_instrument_catalog.py真实入口套件；原symbols.py、universe/model/engine/pool代码未改。
  文档只更新本记录、TASK_BOARD和DECISIONS；未改AGENTS/CLAUDE/GEMINI/README。

## 2. 数据与失败语义

- 只调用公共perpDexs、metaAndAssetCtxs；从原注册表保留null位置得到dex_index，
  builder asset_id按100000+index*10000+index_in_meta计算。优先请求main/xyz/para/mkts/io，
  请求排序不重新编号。前后复查注册表，查询期间索引变化则该轮不发布混合寻址。
- 主键hyperliquid/DEX/native_coin，保留原生名字大小写和命名空间；四家同名不会覆盖或相互借数据。
- 元数据保留原asset字段、抵押币报告状态、保证金表来源、数量精度/杠杆/退市标志及spec摘要。
  行情context配对/数值被核验，但报价/资金费变化不产生交易规则变更。
- 事件discovered是“本目录首次观察”，不是“当天上市”或“现实IPO”证明；
  first_seen_utc与generation_first_seen_utc独立，未编造listing_date。
  初次存量建档与后续差分分开，CLI显示累计events和changes_this_run，不能把551个存量写成551只新股。
- 明确isDelisted才记delisted；完整返回中缺失或DEX不在注册表记unobserved，不冒称退市。
  超时/429/坏记录保留该DEX上次确认的合约事实及last_success，状态标error；
  registry失败/变化保留上轮身份，不把失败归零成空仓或空目录。
- 显式退市后恢复、缺失后重新出现增加generation并留before/after事件链。
  M1不借此复用任何历史K线或恢复交易；M2/M3仍需确认合约连续性。
- 全部selection_enabled/execution_enabled严格为false；未审核品类为unreviewed。
  显式审核品类只改classification，不能开启股票候选或交易。
- 读文件复核digest、schema/类型、全身份/索引、源字段与归一化、规则来源、事件链/时间、
  DEX成功时点、品类来源和禁用开关；损坏不能自动重置白板。
- 同路径flock竞争在网络前失败；同目录原子发布，replace前验证差分链；
  损坏输入、替换失败、符号链目标等有反例。持久.lock是单写者状态，不当作临时脚本删除。
- 只接受独立.json目录输出，拒绝hl_meta.json；旧快照不会被新目录覆盖，
  原SymbolResolver/股票候选筛选/广度宇宙/生产池均保持。
- M1是可由Agent/现有任务显式调用的发现入口；**本批未配置定时调度，也未令新目录成为现役选股输入**。

## 3. 定向与公共接口验证

- 旧实现没有目录入口，先落测试得到1个ModuleNotFoundError设置失败（-x停首项）；
  before.json/before.log.gz保留，不声称旧实现已经执行38项反例。
- 初轮新目录38项通过；补深层损坏/来源/时钟/载荷等后，最终相关组合131通过，
  含真实客户端HTTP层注入、四DEX同名/null索引/未来DEX、坏记录/单DEX失败、缺失/退市/恢复、
  原子替换、同路径竞争、只读CLI、首次失败后首次存量与旧链兼容。
- Go TestCollectManifest/TestPackManifestTarGz实际通过，gofmt无输出；
  Python manifest通过真实runpy装配确认新模块与两件JSON各恰好一次。
- 公开接口首轮返回registry正常但11家元数据均拒绝：把缺省保证金表误判为缺失引用。
  对照[官方margin tiers](https://hyperliquid.gitbook.io/hyperliquid-docs/trading/margin-tiers)，
  IDs 1..49是协议内置单层表，可省略在marginTables之外。修复为明确protocol_single_tier来源，
  >=50仍须有真实表数据，0非法；该协议例外有正反测试，未笼统忽略缺失表。
  原失败public-v1快照/收据保留，后续成功未覆盖它。
- 09:28:48 UTC公共成功快照：11个DEX、551个现存合约（包括非股票和退市合约），四家均正常。
  09:30:53 UTC再次同目录扫描：551项、changes_this_run=0，未重复报上新；
  最终读取器再次从保存快照验证差分为空。未查询账户、未签名或下单，未连接生产服务器。
- 这次公开快照中的活跃合约数：xyz119/para33/mkts5/io12；
  目录总数分别140/39/24/16。**这些是带时间的合约目录数，不是股票准入名单**；
  全部品类仍未审核，不能按这些数字扩生产池。
- 公共目录与所有采集命令/原始摘要归档于[instrument-catalog-m1-20261029](instrument-catalog-m1-20261029/)。
  实现CLI本身已入库，原始归档可离线check/diff复核；没有用scratch回测数字支持策略决策。
- 真实quant/data/hl_meta.json与origin/main Git blob逐字节一致；该核对见scope-check.json。
  原静态别名与模型/选股代码未修改。

## 4. 使用入口与运行边界

以下是本地用法；不作为生产定时任务配置或部署指令：

```bash
PYTHON_DOTENV_DISABLED=1 python -m quant.hl.client catalog-discover --output scratch/catalog.json --timeout 3
python -m quant.hl.client catalog-check --catalog scratch/catalog.json
python -m quant.hl.client catalog-diff --previous scratch/previous.json --current scratch/catalog.json
```

- discover写调用者明确指定的新目录；失败诊断写入同一目录但保留last-good合约事实，退出1；
  check/diff不构造HTTP客户端、不开数据库、不修改目录，拒绝过期/损坏/跨网络或跨谱系比较。
- 当前每请求间隔至少0.25s；默认全目录最多64个注册DEX、单次CLI网络请求不重试；
  复用现有客户端出站校验。改这些只是目录发现预算，不修改交易引擎HTTP或风控参数。
- 未验证所有未来交易所形态或元数据版本；未知形态明确失败/保留既有事实，不自动取得交易能力。
- 本批不接历史行情/M2、不改Rust执行/M3，不解决市场时钟B、抵押币账户扩展或资金费最终性。
- 尚未合入、采用新Go工具、部署、配置cron或触碰生产数据库/凭据。

## 5. 自查与交付

本轮按用户要求不启用子代理，采用同一实现者的定向反例与源码复核，不冒称独立审阅。
已补的复核项：Reader深层结构、事件身份/UTC、失效与恢复、registry索引竞态、
显式坏时钟不回退、快照锁与原子性、来源切网、首次存量标记及发布闭包。
最终业务SHA已按以下原命令完成一次完整门禁；未修改门禁或降低断言迁就。

## 6. 最终完整验证

- 固定业务1855b03cd1a824a10f8006ea7a1679798541a0e1、干净工作树，
  XNLH_DATA_DIR=/mnt/d/XNLH/data，原命令python quant/scripts/code_check.py --full。
- 2026-10-29 09:42:02–09:43:47 UTC，完整13/13 PASS，子进程直接退出0；
  外部单调101.15秒，TESTS 831 passed/5 skipped。5项跳过按原门禁口径保留，不宣称无环境缺口。
- 参数审计52项、双引擎/运维对账、集成、Go完整测试/vet/build和文档/语法均通过。
  门禁打印的池与行情是本地离线输入，不用于更新生产池或账户事实。
- 原日志SHA256 a4fd08b7b619bce7d16698a2c15888ef294a2f915a712a73c69809bf2a8830c0；
  [直接收据](instrument-catalog-m1-20261029/full-gate-v1/receipt.json)及gzip原日志/源码指纹已保存。
- 验证期间全部业务文件指纹保持；Go门禁构建c5383f1c…，
  结束恢复本地已采用的023a2338…，不是本轮自动采用候选工具。
- 完整门禁包装器文本归档、临时脚本及临时Go备份已清理；scratch保留显式目录样本与持久锁，
  它们是本次命令产物而不是临时排查脚本，未接任何生产读者。
- [汇总](instrument-catalog-m1-20261029/verification.json)；候选待用户合入，未部署/排程/扩池。
