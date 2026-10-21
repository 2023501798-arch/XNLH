# T-OPS-32 路径尾项核查与下一批最小修复计划

- codex；基线 main1635bf98e626a7fcc704685bd7bc326e5b5e3c1f；本轮用户“开始吧”对应剩余入口核查，不将其扩大为本计划的业务修改批准。
- 当前Rust第三批已合main，合入回写fee082a已以自身cherry-pick纳入本分支。本轮业务源码零修改；无生产连接、库内容读取、通知、实际同步/换池或部署。
- [原始证据及静态调用导航](T_OPS_32_PATH_TAIL_EVIDENCE_CODEX_20261021.json)。执行记录包含10个Python基线、4个写入依赖对照和9个真实RustCLI，不称为23个通过的正式单测。

## 确认问题与影响

| 编号 | 结论 | 代码/触发与影响 |
|---|---|---|
| PT-01 / P1 | 监控池来源不可靠仍可报健康 | heartbeat.rs resolve_pool_symbols：执行池表缺失、结构坏或全部禁用时，继续读cwd旧Universe或代码默认池；非法JSON/非布尔active按true。真实新ops82b92561在私有环境选择LEGACY_ONLY或SNDK/SPCX，输出OK、退出0，尽管交易池来源不可确认。 |
| PT-02 / P2 | 导入/纯路径查询创建目录 | config/paths.py模块顶层makedirs；导入或trading.db.get_db_path即可创建所选缺目录，未打开数据库。已有文件路径触发FileExistsError。 |
| PT-03 / P2 | 精度查询意外创建空库 | pool_bridge._cfg_from_universe_table以可写sqlite连接读缺失Universe，真实生成0字节库，再吞异常返回None；只读查询产生文件污染，并会影响其他依赖exists的发现逻辑。 |

PT-01是观测正确性缺陷；本轮未证明生产发生过异常，也未运行交易引擎，不推断自动下单或资损。pool解析由heartbeat、run_preflight、run_signals共用；只真实执行heartbeat，其余两条影响是静态消费者追踪，尚未动态验证。
已有测试只覆盖交易池有效与Universe三级回退的顺利场景；未同时断言权威池缺证据不得OK，也未拦截坏JSON默认启用。Python现有池桥接测试主要mock精度查询，未检查缺库查询后文件集合。

正反对照：有效执行池REAL_NO_BAR缺bar时真实CLI退出1，证明检查并非全部失效；移除执行池证据后旧候选池的新鲜bar可使同一实际CLI退出0。没有改Rust源码或构建后端。
Python writer依赖另做私有诊断：仅从导出副本删除顶层makedirs，真实trading.db.get_connection与data_refresh.refresh_alpha_os均由原先首建成功转为unable to open database file。它是模拟补丁回归，不是已提交修复；不能仅删一行后交付。

## Universe职责与本地物理映射结论

- Python run_daily/Universe DB/Pool Bridge使用quant/universe/universe.db；行情目录XNLH_DATA_DIR不等同选池状态库迁移指令。私有A与项目B各有不同精度时桥接读取项目B；这是现有角色契约，不单凭该现象定为偷读库。
- Go Config使用项目Universe优先、缺失才用dataDir；Rust人工Universe命令有独立默认/覆盖口径；heartbeat还有Universe及代码池降级。需要明确“候选来源”与“执行池证据”，不以统一所有文件名解决。
- 本地仅lstat/readlink/stat取证：data/hyperliquid_1h.db -> alpha_os.db；quant/data/alpha_os.db和hyperliquid_1h.db最终均同设备/同inode到data/alpha_os.db。主账本data/trading_log.db与选池quant/universe/universe.db为其他文件；data/universe.db、quant/data/stock_perp.db、quant/data/trading_log.db不存在。
- 此映射已可追溯，当前不拔链、不搬库、不创建替代别名。生产不同实体的判断沿用历史文档，本轮没有新的云端事实。
- Python空字符串按未配置、空白字符串按实际目录，与本轮Rust严格目录校验不同；作为已有兼容语义差异登记，不夹带修改全仓环境变量政策。

## 建议下一批：6个业务文件 + 正式回归（待用户确认）

| 文件 | 允许的最小修改 |
|---|---|
| quant-rs/bins/xnlh-ops/src/heartbeat.rs | 执行池解析区分有效、无证据、损坏/停用；只读打开。已声明active必须合法，不让坏行/坏JSON洗成启用或部分成功。显式目录不借cwd旧库证明健康；Universe/代码候选不能单独证明实际执行池。解析问题进入现有失败计数、落盘与告警流程，不能提前返回而漏计数/漏告警。 |
| quant-rs/bins/xnlh-ops/src/main.rs | 更新preflight/signals两个消费者，解析失败明确报未知/非零，不继续渲染可信结论；不运行账户请求或推送来测试。 |
| quant/config/paths.py | 去掉模块顶层建目录，仅解析并返回路径；保持既有优先级、未配置探测及环境值兼容。 |
| quant/trading/db.py | 将原路径模块提供的目录创建移到确实进入可写get_connection时；纯get_db_path不写文件，不改事务/WAL/资金语义。 |
| quant/universe/data_refresh.py | 为默认alpha首次刷新补回写入方父目录初始化，不改刷新宇宙、分页、限频、完整性或失败策略；其他需既有输入的查询不凭空建库。 |
| quant/trading/pool_bridge.py | 精度查询用绝对路径正确URI编码+mode=ro，缺库/表保持现有None与后续精度回退；不改Universe职责、精度算法、池写事务或模型。 |

执行池兼容边界：合法旧记录省略active/配置为空时的处理，先对照现有引擎契约与历史schema，不能把未知配置随意全开或把合法旧池全关。全部停用/空表可明确显示停用或无可确认池，但不借候选池宣称引擎数据健康。
未配置旧布局仍能定位正确执行池；显式选目录及CLI优先级沿用刚通过验收的第三批，不推翻既有边界。若为完成改动需要超出这6个业务文件，先报告具体新增调用证据，不自行扩改核心引擎/共享crate/规则。

## 验收与停止条件

1. 正式子进程反例先在旧实现失败：缺/坏/空/全停用池与cwd旧池、代码默认池都有新鲜bar时仍不能健康；坏JSON与active非布尔不得启用；混入坏行不得静默丢弃后通过。
2. 同时验证权威有效池、合法旧schema、未配置布局、重复标的去重，以及故障后修复恢复；三消费者检查一致。heartbeat失败须真实增加状态计数并遵守原冷却，离线注入发送器，不真实外发。
3. Python导入/路径查询前后目录与文件集合不变；桥接缺库/坏库/缺表不创建/修改文件；合法精度结果保持一致。显式写入时trading与alpha冷启动仍创建自己的目录/库，未选择的旧B不变。
4. 定向验证并集中独立审阅后，固定源码只跑一次最终全量13/13；保留实际后端、源SHA、原始日志与数字退出码。新失败按实际原因处理，不重复测到绿。
5. 本批完成于上述缺陷修复验证与可审候选；生产上线另按受影响文件分发布范围准备并授权。物理搬迁/软链撤除、新监控平台、模型与风控阈值、Q1/L3/自然事件均不塞入此批。

## 取证机制与限制

Python全部来自Git导出副本，私有env/HOME，dotenv禁用，socket阻断和私有网络namespace，sqlite连接只准夹具子树；Rust使用绑定4533c22的已留存真实release ops，独立cwd/env及禁网namespace，state只落私有A。原有私有DB主文件hash前后一致，桥接新建0字节文件单列，不声称零文件副作用。
只读本机真实库的文件元数据，未打开本机真实库取业务内容。临时导出和SQLite由TemporaryDirectory清理；下方驱动全文与JSON保留，临时脚本用后清理。
AST导航将config/trading等双导入名归一，仅静态import边；包括测试与手动脚本，不能当成实际生产加载证明或“无import即废弃”。新代码分支前还须结合CLI/动态导入与真正写入方复核。
补充驱动首次生成时有字符串转义语法错误，未进入业务探针，纠正驱动后执行；不将该次视为业务失败或删改退出码。

## 基线与真实CLI取证驱动

```python
from pathlib import Path
import subprocess,os,json,sqlite3,tempfile,tarfile,io,datetime,hashlib,ast
ROOT=Path('/mnt/d/XNLH');WT=Path('/home/man_shan_ji/wt/codex-path-tail-20261021');OUT=ROOT/'scratch/path-tail-20261021';OUT.mkdir(exist_ok=True)
PY='/home/man_shan_ji/xnlh-venv/bin/python';PIN=ROOT/'scratch/rust-path-fix-20261021/xnlh-ops'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
assert sha(PIN)=='82b92561b4a2fb83de65399d5e5be6870a3ec9e72308393bd1e4da6d2a60e791'
CHILD=r'''import os,sys,json,sqlite3,socket,importlib
from pathlib import Path
base=Path(sys.argv[1]).resolve();tree=base/'src';case=sys.argv[2]
sys.path[:0]=[str(tree),str(tree/'quant')]
import dotenv
dotenv.load_dotenv=lambda *a,**k:False
socket.socket.connect=lambda *a,**k:(_ for _ in ()).throw(RuntimeError("offline"))
socket.getaddrinfo=lambda *a,**k:(_ for _ in ()).throw(RuntimeError("offline"))
orig=sqlite3.connect;connections=[]
def guarded(path,*a,**kw):
 from urllib.parse import urlparse,unquote
 raw=os.fspath(path)
 f=Path(unquote(urlparse(raw).path) if raw.startswith('file:') else raw).resolve()
 assert f.is_relative_to(base),(f,base)
 connections.append(str(f.relative_to(base)))
 return orig(path,*a,**kw)
sqlite3.connect=guarded
selected=base/'selected';result={'case':case,'selected_existed_before':selected.exists()}
try:
 if case.startswith('paths_'):
  m=importlib.import_module('quant.config.paths')
  result.update(data_dir=str(m.DATA_DIR.relative_to(base)),resolved_db=str(Path(m.get_db_path('alpha_os.db')).relative_to(base)))
 elif case=='universe_import':
  m=importlib.import_module('quant.universe.config')
  result.update(history=str(Path(m._STOCK_PERP_DB_PATH).relative_to(base)),universe=str(Path(m._DB_PATH).relative_to(base)))
 elif case.startswith('bridge_'):
  m=importlib.import_module('quant.trading.pool_bridge')
  result['universe']=str(Path(m._universe_db_path()).relative_to(base))
  result['precision']=m._cfg_from_universe_table('TEST')
 elif case=='trading_resolver':
  m=importlib.import_module('quant.trading.db')
  result['trading_db']=str(Path(m.get_db_path()).relative_to(base))
except Exception as e:result['error']=type(e).__name__+': '+str(e)
result.update(selected_exists_after=selected.exists(),connections=connections,db_files=sorted(str(p.relative_to(base)) for p in base.rglob('*.db')))
print(json.dumps(result))
'''
def seed(path,sql,rows=None):
 path.parent.mkdir(parents=True,exist_ok=True)
 with sqlite3.connect(path) as c:
  c.executescript(sql)
  if rows:
   for statement,params in rows:c.execute(statement,params)
def execute(cmd,cwd,env):
 tick=datetime.datetime.now(datetime.timezone.utc).isoformat()
 p=subprocess.run(['unshare','-Urnm','--','setpriv','--bounding-set=-dac_override,-dac_read_search','--',*map(str,cmd)],cwd=cwd,env=env,capture_output=True,text=True,timeout=45)
 return {'started_utc':tick,'proc_returncode':p.returncode,'stdout':p.stdout,'stderr':p.stderr}
archive=subprocess.check_output(['git','-C',str(WT),'archive','HEAD','quant'])
results=[]
with tempfile.TemporaryDirectory(dir=OUT,prefix='fixtures-') as tmp:
 parent=Path(tmp)
 for case in ['paths_missing','paths_existing','paths_file','paths_blank','paths_empty','universe_import','trading_resolver','bridge_missing','bridge_selected_vs_project','bridge_present']:
  base=parent/case;tree=base/'src';tree.mkdir(parents=True)
  with tarfile.open(fileobj=io.BytesIO(archive)) as tf:
   for member in tf.getmembers():
    if member.isfile() or member.isdir():tf.extract(member,tree,filter='data')
  selected=base/'selected'
  if case=='paths_existing':selected.mkdir()
  if case=='paths_file':selected.write_text('not a directory')
  if case in ('paths_blank','paths_empty'):
   seed(tree/'data/alpha_os.db','CREATE TABLE sentinel(x TEXT); INSERT INTO sentinel VALUES("legacy");')
  if case in ('bridge_selected_vs_project','bridge_present'):
   sql='CREATE TABLE symbols(symbol TEXT,base_asset TEXT,stock_code TEXT,step_size REAL,min_qty REAL,min_cost REAL,price_precision INT);'
   seed(tree/'quant/universe/universe.db',sql,[('INSERT INTO symbols VALUES (?,?,?,?,?,?,?)',('TEST','TEST','TEST',0.01,0.01,10,2))])
   seed(selected/'universe.db',sql,[('INSERT INTO symbols VALUES (?,?,?,?,?,?,?)',('TEST','TEST','TEST',0.02,0.02,20,3))])
  env={'PATH':os.environ['PATH'],'HOME':str(base),'LANG':'C.UTF-8','PYTHON_DOTENV_DISABLED':'1','PYTHONDONTWRITEBYTECODE':'1','TELEGRAM_BOT_TOKEN':'','XNLH_DATA_DIR':'' if case=='paths_empty' else '   ' if case=='paths_blank' else str(selected)}
  before={str(f.relative_to(base)):sha(f) for f in base.rglob('*.db')}
  r=execute([PY,'-c',CHILD,base,case],base,env)
  r.update(case=case,before_db_files=before,after_db_files={str(f.relative_to(base)):sha(f) for f in base.rglob('*.db')})
  if r['proc_returncode']==0:r['parsed']=json.loads(r['stdout'])
  results.append(r);print(case,r['proc_returncode'],r['stdout'].strip(),flush=True)
 for case in ['valid_pool','missing_pool_legacy','inactive_pool_legacy','broken_pool_legacy','invalid_config','no_pool_anywhere','local_universe_fallback']:
  base=parent/case;base.mkdir();selected=base/'selected';selected.mkdir()
  now=(datetime.datetime.now(datetime.timezone.utc)-datetime.timedelta(seconds=10)).strftime('%Y-%m-%d %H:%M:%S')
  seed(selected/'alpha_os.db','CREATE TABLE ohlcv_1h(symbol TEXT, ts TEXT);',[('INSERT INTO ohlcv_1h VALUES(?,?)',('LEGACY_ONLY',now))])
  seed(selected/'trading_log.db','CREATE TABLE equity(ts TEXT); CREATE TABLE shadow_state(key TEXT,value TEXT);',[('INSERT INTO equity VALUES(?)',(now,)),('INSERT INTO shadow_state VALUES(?,?)',('breadth_gate_state',json.dumps({'asof':now})))])
  if case in ('valid_pool','inactive_pool_legacy','invalid_config'):
   with sqlite3.connect(selected/'trading_log.db') as c:
    c.execute('CREATE TABLE pool_symbols(symbol TEXT,config TEXT)')
    c.execute('INSERT INTO pool_symbols VALUES(?,?)',('REAL_NO_BAR' if case=='valid_pool' else 'LEGACY_ONLY','{"active":true}' if case=='valid_pool' else '{"active":false}' if case=='inactive_pool_legacy' else 'BROKEN_JSON'))
  if case=='broken_pool_legacy':
   with sqlite3.connect(selected/'trading_log.db') as c:c.execute('CREATE TABLE pool_symbols(bad TEXT)')
  if case not in ('invalid_config','no_pool_anywhere'):
   dest=selected/'universe.db' if case=='local_universe_fallback' else base/'quant/universe/universe.db'
   seed(dest,'CREATE TABLE symbols(base_asset TEXT,state TEXT);',[('INSERT INTO symbols VALUES(?,?)',('LEGACY_ONLY','PRODUCTION'))])
  env={'PATH':os.environ['PATH'],'HOME':str(base),'LANG':'C.UTF-8','PYTHON_DOTENV_DISABLED':'1','TELEGRAM_BOT_TOKEN':'','XNLH_DATA_DIR':str(selected)}
  before={str(f.relative_to(base)):sha(f) for f in base.rglob('*.db')}
  r=execute([PIN,'heartbeat','--data-dir',selected,'--fail-threshold','99'],base,env)
  r.update(case=case,before_db_files=before,after_db_files={str(f.relative_to(base)):sha(f) for f in base.rglob('*.db')},state_paths=sorted(str(f.relative_to(base)) for f in base.rglob('real_heartbeat_state.json')))
  results.append(r);print(case,r['proc_returncode'],r['stdout'].strip(),flush=True)
physical=[]
for relative in ['data','quant/data','data/alpha_os.db','data/hyperliquid_1h.db','data/trading_log.db','data/universe.db','quant/data/alpha_os.db','quant/data/hyperliquid_1h.db','quant/data/stock_perp.db','quant/data/trading_log.db','quant/universe/universe.db']:
 p=ROOT/relative;r={'path':relative,'exists':p.exists(),'symlink':p.is_symlink()}
 if p.is_symlink():r['link_text']=os.readlink(p)
 r['resolved']=str(p.resolve())
 if p.exists():
  s=p.stat();r.update(size=s.st_size,device=s.st_dev,inode=s.st_ino)
 physical.append(r)
sources=['quant/config/paths.py','quant/config/settings.py','quant/trading/db.py','quant/trading/pool_bridge.py','quant/universe/config.py','quant-go/pkg/config/paths.go','quant-rs/bins/xnlh-ops/src/heartbeat.rs']
out={'source_sha':subprocess.check_output(['git','-C',str(WT),'rev-parse','HEAD'],text=True).strip(),'main_baseline':'1635bf98e626a7fcc704685bd7bc326e5b5e3c1f','source_sha256':{f:sha(WT/f) for f in sources},'ops_binary_sha256':sha(PIN),'cases':results,'local_physical_metadata_only':physical,'scope':'private Git-export Python sources and synthetic SQLite only; private env/HOME, disabled dotenv, network namespace, sqlite path guard; real pinned Rust CLI; local DB metadata only; no production; state output private; no business changes'}
(OUT/'evidence.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
```

## 冷启动依赖与默认池补充驱动

```python
from pathlib import Path
import subprocess,os,json,sqlite3,tempfile,tarfile,io,datetime,hashlib
ROOT=Path('/mnt/d/XNLH');WT=Path('/home/man_shan_ji/wt/codex-path-tail-20261021');OUT=ROOT/'scratch/path-tail-20261021';PY='/home/man_shan_ji/xnlh-venv/bin/python';PIN=ROOT/'scratch/rust-path-fix-20261021/xnlh-ops'
CHILD=r'''import sys,os,json,socket,sqlite3
from pathlib import Path
b=Path(sys.argv[1]).resolve();s=b/'src';sys.path[:0]=[str(s),str(s/'quant')]
import dotenv
dotenv.load_dotenv=lambda *a,**k:False
socket.getaddrinfo=lambda *a,**k:(_ for _ in ()).throw(RuntimeError("offline"))
socket.socket.connect=lambda *a,**k:(_ for _ in ()).throw(RuntimeError("offline"))
orig=sqlite3.connect
def guarded(path,*a,**k):
 p=Path(str(path)).resolve();assert p.is_relative_to(b),str(p)
 return orig(path,*a,**k)
sqlite3.connect=guarded
r={}
try:
 if sys.argv[2]=='trading':
  from quant.trading.db import get_connection
  with get_connection() as c:c.execute('CREATE TABLE sentinel(x INT)')
  r['result']='write succeeded'
 else:
  from quant.universe import data_refresh as m
  m.get_tradifi_listed=lambda:[]
  r['result']=m.refresh_alpha_os(verbose=False,fetch_page=lambda *a:[])
except Exception as e:r['error']=type(e).__name__+': '+str(e)
r['selected_exists']=(b/'selected').exists()
r['files']=sorted(str(p.relative_to(b)) for p in b.rglob('*.db'))
print(json.dumps(r))
'''
data=subprocess.check_output(['git','-C',str(WT),'archive','HEAD','quant'])
results=[]
with tempfile.TemporaryDirectory(dir=OUT,prefix='owner-fixture-') as tmp:
 for owner in ['trading','alpha']:
  for variant in ['original','private_remove_import_mkdir']:
   b=Path(tmp)/(owner+'-'+variant);s=b/'src';s.mkdir(parents=True)
   with tarfile.open(fileobj=io.BytesIO(data)) as tf:
    for member in tf.getmembers():
     if member.isfile() or member.isdir():tf.extract(member,s,filter='data')
   if variant!='original':
    p=s/'quant/config/paths.py';p.write_text(p.read_text().replace('os.makedirs(str(DATA_DIR), exist_ok=True)','pass  # private diagnostic mutation: no business change'))
   env={'PATH':os.environ['PATH'],'HOME':str(b),'PYTHON_DOTENV_DISABLED':'1','PYTHONDONTWRITEBYTECODE':'1','TELEGRAM_BOT_TOKEN':'','XNLH_DATA_DIR':str(b/'selected')}
   p=subprocess.run(['unshare','-Urnm','--','setpriv','--bounding-set=-dac_override,-dac_read_search','--',PY,'-c',CHILD,str(b),owner],cwd=b,env=env,text=True,capture_output=True,timeout=40)
   r={'owner':owner,'variant':variant,'proc_returncode':p.returncode,'stdout':p.stdout,'stderr':p.stderr}
   results.append(r);print(owner,variant,p.stdout.strip(),flush=True)
 for case in ['default_pool_fresh','active_string_false']:
  b=Path(tmp)/case;b.mkdir();d=b/'selected';d.mkdir()
  now=(datetime.datetime.now(datetime.timezone.utc)-datetime.timedelta(seconds=10)).strftime('%Y-%m-%d %H:%M:%S')
  with sqlite3.connect(d/'alpha_os.db') as c:
   c.execute('CREATE TABLE ohlcv_1h(symbol TEXT,ts TEXT)')
   c.executemany('INSERT INTO ohlcv_1h VALUES(?,?)',[(x,now) for x in ['SNDK','SPCX','LEGACY_ONLY']])
  with sqlite3.connect(d/'trading_log.db') as c:
   c.execute('CREATE TABLE equity(ts TEXT)');c.execute('INSERT INTO equity VALUES(?)',(now,))
   c.execute('CREATE TABLE shadow_state(key TEXT,value TEXT)');c.execute('INSERT INTO shadow_state VALUES(?,?)',('breadth_gate_state',json.dumps({'asof':now})))
   if case=='active_string_false':
    c.execute('CREATE TABLE pool_symbols(symbol TEXT,config TEXT)')
    c.execute('INSERT INTO pool_symbols VALUES(?,?)',('LEGACY_ONLY','{"active":"false"}'))
  env={'PATH':os.environ['PATH'],'HOME':str(b),'TELEGRAM_BOT_TOKEN':'','XNLH_DATA_DIR':str(d)}
  p=subprocess.run(['unshare','-Urnm','--',str(PIN),'heartbeat','--data-dir',str(d),'--fail-threshold','99'],cwd=b,env=env,text=True,capture_output=True,timeout=30)
  r={'case':case,'proc_returncode':p.returncode,'stdout':p.stdout,'stderr':p.stderr};results.append(r);print(case,p.stdout.strip(),flush=True)
(OUT/'owners-and-pool-evidence.json').write_text(json.dumps({'source_baseline':'1635bf9','private_diagnostic_mutation_only':True,'cases':results},indent=2)+chr(10))
```
