# 工程收尾核对（codex；2026-10-26）

## 结论与边界

用户明确“可以 核对吧”。本轮只核对业务，不修改实现、不合main、不发布。
固定核对主干6cf84580254c4113c5f178378c9a33194caba95d；agy这批已由其他执行过程合入，
并非仍待合。合入不等于本次独立验收已通过。

**结论：采集器/目录/现役面板已有收据及只读核对；本地门禁镜像改动未通过独立核查。**
当前可集中修复的新增问题是一批GATE-SHM-EQUIVALENCE，涉及镜像等价性与环境恢复；
不是重新开启一轮系统大改。已有资金费/NAV是独立功能与证据/政策事项，观察和冻结项保持原分类。

## 已确认问题（同一批返修）

| 编号 | 级别 | 位置（6cf8458） | 触发与实测 | 最小处置与验收 |
|---|---|---|---|---|
| G1 | P1，本地验证输入 | quant/scripts/code_check.py:235-260 | alpha与hyperliquid为不同实体时，镜像把后者强行软链到alpha；显式BASELINE_DATA_DIR被覆盖，baseline alpha也取实时源，universe取硬编码仓内路径。私有实库实测HISTORY_HL变LIVE_ALPHA、PINNED_BASELINE变LIVE_ALPHA、PINNED_UNIVERSE变REPO_UNIVERSE。 | 每角色核对来源，只有同一实体才能共享；尊重显式固定baseline与原SHA；两实体/独立基线/显式缺失必须有反向测试。 |
| G2 | P1，本地验证输入 | quant/scripts/code_check.py:236 | 只copy主.db文件，不含WAL。真实SQLite连接保留已提交WAL时，源能读到COMMITTED_IN_WAL，镜像查询无该记录。不是人为修改断言。 | 对活库取SQLite一致副本，固定sealed baseline保持原已登记内容；带非空WAL/并发checkpoint/读失败/满盘需要明确失败或恢复原输入，不能假装等价。 |
| G3 | P2，环境恢复 | quant/scripts/code_check.py:224-279 | enabled=False时进入过程没有保存/修改环境，但exit仍删除调用者BASELINE_DATA_DIR与XNLH_SHM_DATA_DIR。私有实测两变量均被删。准备中途失败也存在相同提前cleanup路径。 | 只恢复实际修改过的变量；覆盖disabled、无源/不可用内存目录、复制失败、嵌套与正常退出，原环境逐项一致。 |

修复拟限quant/scripts/code_check.py、quant/config/paths.py及正式回归测试。
镜像应限制在门禁/只读研究输入，不能让通用get_db_path静默改写任意库职责；
私有实测镜像目前可以被普通SQLite连接写入，原源不变且镜像退出即删除，现有“只读”称呼不构成权限保证。
具体选择（只读句柄或门禁显式输入）须在实施前明确，不在本次自行修改路径解析。

provenance.source_versions把OSError折叠为None也已做纯函数错误注入，确认错误未传播。
但本轮没有证明因此造成真实实验误判，且原exists路径已有类似吞错边界；列为审阅注意，不另计新增P1，
本次不追加该处修复任务，也不据此宣称已证明实际资金风险。

## 核对通过的部分

旧test_pyo3_acceleration.py的5个测试函数，在新4文件中全部保留；
20条assert的完整AST计数与内容一致，没有发现删断言/改数值阈值。
这证明拆分保留静态断言，不证明新镜像使用了等价输入；上述G1/G2在现有测试中没有专门边界用例。

已执行6类私有入口探针（实际ShmGateCache/paths/source_versions，无复制生产算法）：
分角色库、显式基线、镜像可写性、真实WAL提交、disabled环境恢复与错误注入。
临时镜像目录仅重定向到本worktree scratch，未做吞吐基准，也未以该替身声称/dev/shm性能。
初次探针因本地mkdtemp替身递归而失败，无有效业务结论；修正探针后取得归档JSON。
本轮已发现确定的反例，因此未无差别重跑全量13道门禁；修复后应对最终SHA执行定向及全量。
agy提交中的67.93s/13道通过为其已有自报，本轮未把该数字当独立验收。
该提交没有随Git提交归档原始全量日志/退出码收据，实际完整验证应绑定后续最终SHA。

## 现役与已合状态

| 部分 | 本轮核对结果 | 处置 |
|---|---|---|
| 主干 | main/origin/main=6cf8458，agy两个提交已合，主树干净 | 不再把该候选列待合，但镜像需返修 |
| 目录 | 16冻结实现已归位，旧导入兼容；c10077f及发布记录1b08ae8已合 | 无新搬目录任务 |
| 采集器 | 6860c98修复/37f5504部署记录已合；新源5e0768b2在云 | 0.173秒正常停启/757条排空收据保持有效，当前服务正常 |
| 面板 | 源码、JS、CSS、HTML、Gunicorn配置均与当前主干对应文件同SHA；PID2900248正常 | 原“生产未复核”字段过期，可校准为文件/服务已复核；本轮不扩大成所有财务API验收 |
| Rust/ops | real ad5ec661、ops d8df08e5与既有部署收据一致；real PID2855416正常 | 本轮无需为本地门禁提速重启交易服务 |
| 新镜像代码生产影响 | 云端paths.py仍为旧b639f22b，code_check.py/provenance.py在所查路径不存在；新镜像代码未部署到这些现役路径 | 当前确认问题在本地研究/门禁，不报成线上交易引擎故障 |
| 看板生产锚点 | 中部“当前生产锚点”仍写10-18 OPEN01旧版本/PID/旧池，顶部却有后续发布 | 必须分开标历史，补最新服务/来源，历史金融副本不升级为实时财务状态 |

生产核对时间13:41:04 UTC；面板资源核对13:46:43 UTC（北京时间21:41/21:46）。
只读文件SHA与systemctl元数据，未读生产DB/凭据，未重启/写服务器。
二进制不在Git源码树内，以已批准部署SHA比对，不能把“没有Git二进制blob”标成不一致。

## 剩余事项分流与下一步

1. **可推进代码返修：1批**，G1/G2/G3集中处理，范围与验收明确后开工；本次没有修复代码。
2. **状态收尾**：本批校准确定的已合/发布标签和历史锚点，不抹除原始收据；最终修复后补一次版本表。
3. **未启用功能**：资金费身份/归属/最终性、现金流中性NAV/风险政策；不能按当前证据标完成，也不作为本地镜像回归的完成条件。
4. **事件观察**：OBS16/17/18/19/24，等待真实Gate变化/成交等后取证；不制造交易。
5. **历史/冻结**：BT02历史证据阻塞，SEC01/02、OPS07/06、OPS14、TEST04按原决定冻结/挂起。
6. **OPS32**：源边界修复已合，现有物理布局/软链按决定保留；总项未勾不是还有一轮默认搬库待执行。
7. **记忆**：此前两条替换提案尚待用户审阅；其中“agy未合main”是13:09的旧快照，当前以6cf8458已合但镜像独立核查未通过为准。本轮不自行批准记忆或操作其审阅入口。

停止条件：集中镜像返修通过、最终业务SHA全量验证、用户批准合入、有限状态校准完成后，
再宣布这一阶段工程收尾。不要把全部远期功能和被动观察塞进同一完成条件。

## 自包含复现附录

将下列代码放到隔离worktree的scratch后执行；W改为该worktree，并先创建W/scratch/closeout-review目录。
只创建私有SQLite和临时目录，不接网络，不读取主仓库/生产数据库。
源码审阅固定6cf8458；本轮仅为反例取证，不把探针作为业务实现。

```python
from pathlib import Path
import ast,errno,hashlib,importlib.util,json,os,sqlite3,sys,tempfile
from unittest.mock import patch
W=Path('/home/man_shan_ji/wt/codex-closeout-review')
LAB=W/'scratch/closeout-review'
os.environ['PYTHON_DOTENV_DISABLED']='1'
os.environ['XNLH_DATA_DIR']=str(LAB/'unused-data')
def load(name,path):
 spec=importlib.util.spec_from_file_location(name,path)
 mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod);return mod
gate=load('audit_gate',W/'quant/scripts/code_check.py')
prov=load('audit_provenance',W/'quant/backtest/pipeline/provenance.py')
results=[]
def create(path,value):
 path.parent.mkdir(parents=True,exist_ok=True)
 with sqlite3.connect(path) as c:
  c.execute('CREATE TABLE items(value TEXT)')
  c.execute('INSERT INTO items VALUES(?)',(value,))
def rows(path):
 with sqlite3.connect(Path(path).as_uri()+'?mode=ro',uri=True) as c:return c.execute('SELECT value FROM items').fetchall()
saved=dict(os.environ)
try:
 with tempfile.TemporaryDirectory(dir=LAB,prefix='probe-') as directory:
  root=Path(directory)
  alpha=root/'input/alpha_os.db';hl=root/'input/hyperliquid_1h.db';base=root/'explicit-baseline'
  create(alpha,'LIVE_ALPHA');create(hl,'HISTORY_HL');create(base/'alpha_os.db','PINNED_BASELINE')
  create(base/'hyperliquid_1h.db','PINNED_HL');create(base/'universe.db','PINNED_UNIVERSE')
  fakeroot=root/'repo';create(fakeroot/'data/baseline/universe.db','REPO_UNIVERSE')
  actual_mkdtemp=tempfile.mkdtemp
  def new_mirror(*a,**k):return actual_mkdtemp(prefix='mirror-',dir=root)
  os.environ['BASELINE_DATA_DIR']=str(base)
  os.environ.pop('XNLH_SHM_DATA_DIR',None);os.environ.pop('XNLH_TEST_ISOLATION',None)
  with patch.object(gate,'_resolve_db',side_effect=lambda name:str(alpha if name=='alpha_os.db' else hl)),patch.object(gate,'ROOT',str(fakeroot)),patch.object(gate.tempfile,'mkdtemp',side_effect=new_mirror):
   with gate.ShmGateCache() as cache:
    mirror=Path(cache.temp_dir)
    picked=Path(os.environ['BASELINE_DATA_DIR'])
    results.append({'case':'distinct_role_sources','alpha_source':rows(alpha),'hl_source':rows(hl),'mirrored_hl':rows(mirror/'hyperliquid_1h.db'),'role_preserved':rows(hl)==rows(mirror/'hyperliquid_1h.db')})
    results.append({'case':'explicit_pinned_baseline','expected':rows(base/'alpha_os.db'),'actual':rows(picked/'alpha_os.db'),'configured_baseline_respected':rows(base/'alpha_os.db')==rows(picked/'alpha_os.db'),'universe_expected':rows(base/'universe.db'),'universe_actual':rows(picked/'universe.db')})
    paths=load('audit_paths',W/'quant/config/paths.py')
    selected=Path(paths.get_db_path('alpha_os.db'))
    before=hashlib.sha256(alpha.read_bytes()).hexdigest()
    with sqlite3.connect(selected) as c:c.execute("INSERT INTO items VALUES('WRITTEN_TO_MIRROR')")
    results.append({'case':'advertised_readonly_mirror','write_accepted':len(rows(selected))==2,'original_unchanged':hashlib.sha256(alpha.read_bytes()).hexdigest()==before,'shared_paths_redirects':selected==mirror/'alpha_os.db'})
  # Real SQLite commit remains in WAL, no checkpoint; plain main-file copy loses it.
  walroot=root/'wal';walroot.mkdir()
  source=walroot/'alpha_os.db'
  conn=sqlite3.connect(source)
  conn.execute('CREATE TABLE items(value TEXT)');conn.commit()
  conn.execute('PRAGMA journal_mode=WAL');conn.execute('PRAGMA wal_autocheckpoint=0')
  conn.execute("INSERT INTO items VALUES('COMMITTED_IN_WAL')");conn.commit()
  assert Path(str(source)+'-wal').stat().st_size>0
  with patch.object(gate,'_resolve_db',return_value=str(source)),patch.object(gate,'ROOT',str(fakeroot)),patch.object(gate.tempfile,'mkdtemp',side_effect=new_mirror):
   with gate.ShmGateCache() as cache:
    results.append({'case':'committed_wal_data','source_rows':rows(source),'mirror_rows':rows(Path(cache.temp_dir)/'alpha_os.db'),'wal_bytes':Path(str(source)+'-wal').stat().st_size,'equivalent_snapshot':rows(source)==rows(Path(cache.temp_dir)/'alpha_os.db')})
  conn.close()
  # Disabled or early-failed cache must not delete caller environment.
  os.environ['BASELINE_DATA_DIR']=str(base);os.environ['XNLH_SHM_DATA_DIR']='caller-mirror'
  with gate.ShmGateCache(enabled=False):pass
  results.append({'case':'disabled_cache_restores_environment','baseline_after':os.environ.get('BASELINE_DATA_DIR'),'shm_after':os.environ.get('XNLH_SHM_DATA_DIR'),'preserved':os.environ.get('BASELINE_DATA_DIR')==str(base) and os.environ.get('XNLH_SHM_DATA_DIR')=='caller-mirror'})
  # The actual signature function swallows stat errors on an existing WAL.
  actual_stat=os.stat
  def failed_stat(path,*args,**kwargs):
   if os.fspath(path)==str(alpha)+'-wal':raise PermissionError(errno.EACCES,'fixture denied',os.fspath(path))
   return actual_stat(path,*args,**kwargs)
  propagated=False
  with patch.object(prov.os,'stat',side_effect=failed_stat):
   try:signature=prov.source_versions([alpha])
   except PermissionError:propagated=True
  results.append({'case':'permission_error_must_not_be_absence','error_propagated':propagated,'signature':signature})
finally:
 os.environ.clear();os.environ.update(saved)
(LAB/'probes.json').write_text(json.dumps(results,ensure_ascii=False,indent=2)+'\n')
print(json.dumps(results,ensure_ascii=False,indent=2))

```
