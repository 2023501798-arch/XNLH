# T-OPS-32 第三批：Rust 运维目录与日报失败边界

- 主审/取证：codex；基线153376513f29847b94e1b49f67aea5afa0235c9c。
- 本轮仅离线复现、消费者与写入职责核对、最小计划。没有修改Rust业务、重新构建workspace、跑全量门禁或连接生产。
- 已纳入上一批合入回写e06b91f的自身cherry-pick；旧状态分支不需单独再合。
- 计划待用户确认；“推进”本轮对应已报备的先复现及计划，不等同批准代码改造/生产动作。

## 两项已证实问题

### RP-01 / P1：显式目录失效被旧目录替代

main.rs:356 detect_data_dir 对 XNLH_DATA_DIR 使用exists过滤；不存在就继续寻找cwd/data及cwd/quant/data。heartbeat.rs:509有独立同类表达式，但未配置自动发现条件不同（只查目录存在，不要求有效db），不能简单合并两者的未配置分支。

实际命令：XNLH_DATA_DIR指向缺失A，cwd/data下B有可区分交易数据，report成功退出0，显示B的22收益及2222权益；A有有效数据则显示A的11收益及1111权益。环境变量空串/空白也会被回退。目录存在但账本缺失时已报错，这类不是跨目录回退。目录是普通文件时也已错误退出，不把所有非法情形都描述为静默回退。

heartbeat同样在A缺失时选择B，并在B写入real_heartbeat_state.json；命令因私有输入不完整退出1。它没有在本次误报OK，因此不能把路径错误提升为“心跳必然误报健康”。显式 --data-dir A 对照则在A写状态并退出1。所有状态写入仅限私有夹具，未触及任何在用状态文件。

### RP-02 / P1：日报数据库查询失败被显示成正常零值

main.rs:696 run_report：trades查询错误unwrap_or((0,0.0,0))、shadow_f64失败默认0、熔断缺失默认false、持仓查询错误if let忽略。

所选A/trading_log.db为0字节或损坏内容时，真实report都成功退出0，输出“成交0/权益0/风控正常/持仓空仓”。没有回退旧B，却仍将无可信证据显示为正常事实。该问题在同一main.rs消费端，建议本批同时修，不以只改路径字符串完成整个调用链。

这是离线私有输入的已证实观测缺陷，不代表已经发生生产资金损失或交易指令错误。现有Go/Python修复不会自动修正Rust日报。

## 实测矩阵

| 场景 | 源码函数选择 | 真实report结果 |
|---|---|---|
| A目录不存在，B有效 | B | 退出0，权益2222/收益22，确认读B |
| A空目录，B有效 | A | 退出1，不读B |
| A有效，B有效 | A | 退出0，权益1111/收益11 |
| A有0字节库，B有效 | A | 退出0，权益0/风控正常/空仓，RP-02 |
| A有损坏库，B有效 | A | 同上，RP-02 |
| 未配置目录 | B | 退出0，保留既有自动发现正例 |
| 环境变量为空或空白 | B | 退出0，误读B |
| 环境变量指向普通文件 | 该文件下拼账本 | 退出1，已失败但缺显式目录类型校验 |
| 缺失环境A + 显式 --db-trading C | C | 退出0，权益3333/收益33，保持角色覆盖 |

另有heartbeat两场景，详见[完整原始收据](T_OPS_32_RUST_PATH_EVIDENCE_CODEX_20261021.json)。12场景SQLite主文件前后SHA相同；report没有创建缺失库，heartbeat仅按本身职责生成私有状态。源码函数探针只观察路径，不承担数据库内容有效性证明。

## 调用闭包与副作用

| 入口 | 默认路径来源 / override | 副作用核查与本轮执行 |
|---|---|---|
| breadth | get_db_path alpha/trading；--db-alpha/--db-trading | 可refresh联网、--write改Gate；未执行 |
| heartbeat | 独立目录逻辑；--data-dir优先 | 自身写状态/可通知；本轮私有坏输入、阈值99、禁网，仅验证写入落点 |
| report | get_db_path trading；--db-trading | 只读账本，--push才通知；本轮不push实测 |
| reconcile/doctor/fills | get_db_path trading | 会访问交易所/客户端；未执行，不把只读业务当作纯本地入口 |
| signals | get_db_path trading，额外detect目录解析pool | 可--push；--db-trading仅覆盖交易读取，不自动覆盖pool来源；未执行 |
| preflight | detect/get_db_path + resolve_pool_symbols | 含账户与系统核查、可push；未执行 |
| signal-parity/sltp-parity | detect历史库或--db | 只读行情但写--out；未执行模型或变更参数 |
| features/evaluate/score | detect历史库或--db | 默认universe为/opt/xnlh/quant/universe/universe.db；会写选池实体；未执行 |
| rotate | detect行情/交易库；选池project优先再dataDir | 不带--write也会写universe并执行收尾，非全局只读；处于冻结接管范围，本轮不执行/不改算法 |
| refresh | detect历史库或--db | 网络与行情写入；未执行 |
| universe-report | project选池库优先再dataDir；--db-universe | 会落daily_reports，非纯查询；未执行 |
| cancel-all/smoke-order | 不依赖本次detect链 | 交易动作/联网，不执行 |

heartbeat.resolve_pool_symbols另有交易池→universe候选→代码默认SNDK/SPCX回退；本轮不重定义成员来源、不用行情目录强行替换生产选池实体。上一旧报告中“sync/inspect/verify”等标签不代表本基线真实CLI命令，本表以Commands与dispatch核对结果为准。

## 拟修范围：两个业务文件及正式测试（待确认）

1. `quant-rs/bins/xnlh-ops/src/main.rs`：显式目录选择与未配置自动发现分开，返回可传播的Result，拒绝显式空白/NUL/非目录；缺失目录保持目标A，不回退B、不在解析阶段创建。get_db_path返回错误并逐一更新真实消费者接线，独立--db/--db-trading等覆盖优先级保持。针对各命令用到的其他默认角色，仍要解析对应目录，不能假装一个override能覆盖全部角色。
2. 同文件 `run_report`：关键表查询/资金风控字段读取失败或证据缺失时明确错误或未知，不折叠为0、正常或空仓；有真实有效的0值应可展示。缺少/过期持仓快照不能证明空仓，要与真实__FLAT__批次区分。避免修改全仓shadow_val/shadow_f64公共回退语义，限定日报消费者。日期、交易统计与模型参数不改。
3. `quant-rs/bins/xnlh-ops/src/heartbeat.rs`：复用显式选择/校验规则，修掉独立缺目录回退。保留CLI --data-dir优先及原未配置自动发现；解析函数无写入，实际heartbeat仍按已有职责只向选中A写状态并报告缺输入，不借此改阈值、冷却、pool回退或通知生命周期。
4. 正式回归允许增加测试文件，但不拆业务模块/重写import，不改Cargo依赖、共享crate、交易引擎或风控/策略/轮换算法。若实施发现必须改变universe实体/池回退/冻结接管职责，停下报明确差分，不自动扩范围。

这批从生产实盘引擎角度不改撮合/下单，只是ops路径及报告；ops本身包含写Gate/写库入口，测试必须用私有输入，不能因名称为运维而放松写入审查。

## 反向验收与结束条件

- 先用最终正式CLI/公共入口测试在旧实现复现RP-01/02，再最小修复；单纯复制路径表达式的测试不足以验收。
- A缺失/空目录/有效/0字节/坏库/非法路径，B始终放可区分有效数据。环境优先级、CLI覆盖、未配置兼容分别验证；子进程隔离环境避免Rust全局env测试竞态。
- 真正入口report：坏/缺关键证据不能退出0却说正常；有效0权益与真实平仓记录为正例；无快照/陈旧快照明确未知。坏库和旧B的SHA与连接落点留证，不为只读查询造库。
- 真正heartbeat：A缺失仍不写B状态；仅显式运行的状态保存允许创建A，未来时间、坏状态等已有MONITOR契约保持；不得触发真实通知。
- 更新所有detect/get_db_path调用，读写入口先完成所需路径解析再执行副作用；针对纯写入口只用隔离/失败前短路/受控sender证明，不执行真实refresh或rotate。
- universe实体、pool来源、未配置两种历史自动发现保持，不把“统一显式边界”偷换为全部目录合并。
- 定向cargo test -p xnlh-ops、fmt和该包clippy/契约审计，源码相符的私有新ops入口验证；最终含代码候选按AGENTS跑13/13全量。只重建必要ops，缓存后端身份明确，不宣称L3独立构建完成。
- 当前仅文档与证据，没有全仓构建/全量门禁；确认计划后才动业务。合入、生产取库、部署/回滚仍各自审批。

## 证据身份与限制

源码基线1533765的Rust树与历史69b66a1字节一致（git diff -- quant-rs为空）。实际CLI使用已绑定历史构建收据的ops SHA38756e4a，8241624字节；本轮未重新cargo构建，不能升格独立干净构建证明。同时把当前源码has_valid_db/detect_data_dir/get_db_path原文截取，用rustc编译成独立scratch探针，函数体未改写；这证明当前目录分支，不能代替完整CLI或依赖模块运行。

每次新子进程只保留PATH、私有HOME、LANG、指定目录与空TELEGRAM_BOT_TOKEN；源码load_dotenv在token变量存在时直接返回，因此未读取宿主.env。user/mount/network namespace禁网。没有传--push/--write/--refresh/--execute，没有凭据，没有SSH或生产库。全部私有数据库/状态/临时源码/二进制在TemporaryDirectory退出清理，原始stdout/stderr/数字退出码与源码/产物SHA留完整JSON。

## 可复现驱动（实际执行版本）

```python
from pathlib import Path
import subprocess,os,json,sqlite3,tempfile,hashlib,datetime
ROOT=Path('/mnt/d/XNLH');OUT=ROOT/'scratch/rust-path-plan-20261021';OUT.mkdir(exist_ok=True)
SOURCE=ROOT/'quant-rs/bins/xnlh-ops/src/main.rs';HEART=ROOT/'quant-rs/bins/xnlh-ops/src/heartbeat.rs'
source=SOURCE.read_text();span=source[source.index('fn has_valid_db('):source.index('// ==========================================',source.index('fn get_db_path('))]
BINARY=ROOT/'scratch/alert-delivery-20261020/xnlh-ops'
h=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
manifest=json.loads((ROOT/'scratch/alert-delivery-20261020/release-manifest.json').read_text());assert h(BINARY)==manifest['sha256']
assert subprocess.check_output(['git','-C',str(ROOT),'diff','69b66a1','1533765','--','quant-rs'],text=True)==''
def seed(path,capital,pnl,symbol):
 path.parent.mkdir(parents=True,exist_ok=True)
 with sqlite3.connect(path) as c:
  c.executescript('CREATE TABLE trades(ts TEXT,pnl REAL); CREATE TABLE shadow_state(key TEXT PRIMARY KEY,value TEXT); CREATE TABLE position_snapshots(ts TEXT,symbol TEXT,size REAL,entry_price REAL,mark_price REAL); CREATE TABLE pool_symbols(symbol TEXT,config TEXT);')
  c.execute('INSERT INTO trades VALUES (?,?)',('2026-10-20 00:00:00',pnl))
  c.executemany('INSERT INTO shadow_state VALUES (?,?)',[(k,str(v)) for k,v in {'capital':capital,'day_start_equity':capital,'peak_equity':capital,'kill_switch_stopped':0}.items()])
  c.execute('INSERT INTO pool_symbols VALUES (?,?)',(symbol,'{}'))
results=[]
with tempfile.TemporaryDirectory(dir=OUT,prefix='private-') as tmp:
 parent=Path(tmp);rs=parent/'actual_paths.rs';helper=parent/'path-helper'
 rs.write_text('use std::path::PathBuf;\n'+span+'\nfn main(){let a:Vec<_>=std::env::args_os().collect();let p=a.get(1).map(PathBuf::from);println!("{}",get_db_path("trading_log.db",p).display());}\n')
 p=subprocess.run(['rustc','--edition=2021',str(rs),'-o',str(helper)],capture_output=True,text=True);assert p.returncode==0,p.stderr
 def run(cmd,cwd,env):
  # Empty bot token disables dotenv loading without providing any credential;
  # a private network namespace forbids even accidental external requests.
  start=datetime.datetime.now(datetime.timezone.utc).isoformat()
  p=subprocess.run(['unshare','-Urnm','--',*map(str,cmd)],cwd=cwd,env=env,capture_output=True,text=True,timeout=30)
  return {'command':list(map(str,cmd)),'started_utc':start,'returncode':p.returncode,'stdout':p.stdout,'stderr':p.stderr}
 for case in ['selected_missing','selected_empty_dir','selected_valid','selected_zero_db','selected_corrupt_db','unset','env_empty','env_spaces','env_file','cli_override']:
  base=parent/case;base.mkdir();selected=base/'selected';old=base/'data/trading_log.db';seed(old,2222,22,'LEGACY_B')
  if case in ['selected_empty_dir','selected_valid','selected_zero_db','selected_corrupt_db']:selected.mkdir()
  if case=='selected_valid':seed(selected/'trading_log.db',1111,11,'SELECTED_A')
  if case=='selected_zero_db':(selected/'trading_log.db').touch()
  if case=='selected_corrupt_db':(selected/'trading_log.db').write_bytes(b'not sqlite')
  if case=='env_file':selected.write_bytes(b'not directory')
  override=base/'override/trading_log.db'
  if case=='cli_override':seed(override,3333,33,'CLI_OVERRIDE')
  env={'PATH':os.environ['PATH'],'HOME':str(base),'TELEGRAM_BOT_TOKEN':'','LANG':'C.UTF-8'}
  if case!='unset':env['XNLH_DATA_DIR']='' if case=='env_empty' else '   ' if case=='env_spaces' else str(selected)
  watched=list(base.rglob('*.db'));before={str(p.relative_to(base)):h(p) for p in watched}
  helper_out=run([helper,*([override] if case=='cli_override' else [])],base,env)
  cli_out=run([BINARY,'report','--date','2026-10-20',*(['--db-trading',override] if case=='cli_override' else [])],base,env)
  after={str(p.relative_to(base)):h(p) for p in base.rglob('*.db')};assert before==after,(case,before,after)
  results.append({'case':case,'source_function':helper_out,'real_cli_report':cli_out,'database_mainfile_hashes_unchanged':True,'selected_exists_after':selected.exists()})
  print(case,helper_out['stdout'].strip(),'cli=',cli_out['returncode'],cli_out['stdout'].strip().replace('\n',' | ')[:175],flush=True)
 for case in ['heartbeat_env_missing','heartbeat_cli_override']:
  base=parent/case;base.mkdir();selected=base/'selected';old=base/'data/trading_log.db';seed(old,2222,22,'LEGACY_B')
  env={'PATH':os.environ['PATH'],'HOME':str(base),'TELEGRAM_BOT_TOKEN':'','LANG':'C.UTF-8','XNLH_DATA_DIR':str(selected)}
  before=h(old);args=[BINARY,'heartbeat','--fail-threshold','99']
  if case=='heartbeat_cli_override':args+=['--data-dir',selected]
  cli=run(args,base,env);assert h(old)==before
  files=sorted(str(p.relative_to(base)) for p in base.rglob('real_heartbeat_state.json'))
  results.append({'case':case,'real_cli_heartbeat':cli,'created_state_files':files,'database_mainfile_hashes_unchanged':True,'selected_exists_after':selected.exists()})
  print(case,'cli=',cli['returncode'],'state=',files,flush=True)
receipt={'source_sha':'153376513f29847b94e1b49f67aea5afa0235c9c','source_sha256':{str(p.relative_to(ROOT)):h(p) for p in (SOURCE,HEART)},'helper_extracted_source_sha256':hashlib.sha256(span.encode()).hexdigest(),'rustc_version':subprocess.check_output(['rustc','--version'],text=True).strip(),'binary_sha256':h(BINARY),'binary_historical_business_sha':manifest['business_sha'],'rust_sources_identical_to_historical_business_sha':True,'new_workspace_build':False,'cases':results,'isolation':'private fixture/source/helper only; fresh child env and HOME; empty bot token suppresses dotenv; user/mount/network namespace; no production connection; no push/write/refresh flags; heartbeat writes private state only'}
(OUT/'receipt.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+'\n')

```
