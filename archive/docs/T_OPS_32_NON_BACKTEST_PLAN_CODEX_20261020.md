# T-OPS-32 非回测显式目录边界：复现与最小修复计划

> 执行更新：用户已明确“按这个范围修”；首批实施与最终验证见[修复报告](T_OPS_32_NON_BACKTEST_FIX_CODEX_20261020.md)。下文保留立项当时范围与停止条件。

- 主审/取证：codex；2026-10-20；基线origin/main=`2a0ac36aaa06c11776ee5f52747fa6ef0422d9ac`。
- 分支：codex/T-OPS-32-nonbacktest-plan。仅归档与看板，不改业务；不连接生产、不读生产库，不搬库、不拔链，不改变信号/策略/风控。
- 上一告警发布已完成：ops38756e4a、三服务未重启、09:30自然cron成功；对应文档32eec64仍在独立分支待批准，不因主看板旧状态重复派工或重复部署。此事实来自上一任务原始收据，不是本轮再次查云。

## 为什么现在做、到哪里停止

当Agent显式指定一组私有数据时，工具不能缺库后悄悄读另一组旧数据。否则研究/选股/面板与诊断看似可用，实则检查的不是用户选中的输入。本轮只证明当前实现与调用边界，形成可批准的批次；不把已知例外一律当生产故障，也不为统一形式改变库的生产角色。

现有DEC-20261014-02写明：“T-OPS-32形成具体计划，未经确认不拔链/改路径”；看板总项也保留计划确认边界。此次“继续推进”可完成只读取证与具体方案，不自动视作该路径方案批准。停止条件：真实反例、源码与消费闭包、明确改动文件、正反向验收和未改范围均已给出，等待具体实施确认。

## 真实反例与证据强度

Python：git archive导出当前完整quant源码到scratch私有临时树，每场景新子进程实际导入原模块，未复制路径表达式造假逻辑；真实调用Flask query_db查询合成sentinel。子进程环境重建、dotenv禁用、网络连接/DNS禁止，sqlite连接守卫只准私有树内；未调用完整选股/桥接写池。临时源码/数据库已删除，原始stdout/stderr/数字退出码与源码哈希保留`scratch/nonbacktest-paths-20261020/`。

| 私有场景 | Universe行情选择 | 面板行情选择/实际查询 | 结论 |
|---|---|---|---|
| 指定A缺库，旧B有效 | B | B，查到legacy_B | 确认跨目录回退 |
| A有0字节库，旧B有效 | B | A，返回no such table | 两端有效性语义不同；不能概括为都回退或都正常 |
| A有有效库，旧B有效 | A | A，查到selected_A | 正向控制有效 |
| 未配置目录，仅历史布局B有库 | B | B，查到legacy_B | 现有自动发现兼容行为，拟保留 |

四场景均退出0；FeedWatcher默认路径始终quant/data/alpha_os.db，显式db_path则保持selected/alpha_os.db；SignalAuditor签名默认输入/输出是quant/data/alpha_os.db与signal_audit.db。本轮没有实例化SignalAuditor，初始化落盘行为只做源码核对，不能说已实测其默认写库。quant/config/paths.py导入时会创建所选DATA_DIR；selected_missing导入后目录出现，未从此推论创建了数据库。

Go：用显式私有Config调用真实导出入口RunDBDiag(Action=tables,TargetDB=hl)，A/历史B各有唯一表名；输出仅legacy_B。两个fixture文件调用前后SHA不变，进程退出0。未调用LoadConfigWithOptions，因为它会探测固定宿主.env文件；不是完整CLI环境隔离证明。Go依赖禁网（GOPROXY/GOSUMDB off），无SSH/公共网络/凭据读取；工具链缓存可写，不宣称全进程纯读。

Rust：只静态核对main.rs/heartbeat.rs，本轮未构建、未运行Rust入口，不把旧rlib或旧二进制当本轮新实测。

## 文件、消费者与角色边界

| 位置 | 当前行为 | 消费与归属 | 本批处理建议 |
|---|---|---|---|
| quant/universe/config.py:26-35 | 指定目录无有效HL库后回退quant/data | run_daily、data_refresh、asset_score_v2、context_features、quality_scorer、registry、rolling_engine/rolling_backtest | 仅显式目录禁止跨目录回退 |
| quant/dashboard/app.py:1458-1463 | 指定目录无HL文件后回退两级旧路径 | /api/pool使用query_db读取STOCK_PERP_DB（/api/data_status只读DB_ALPHA）；选池/评分等使用UNIVERSE_DB | 行情显式目录缺库应未知/报错，保留只读 |
| quant/hl/feed_watch.py:34,60,272 | 构造器/CLI默认写死quant/data/alpha | 手动sync/check、backfill_hl_history；data_refresh只调用fetch_candles并由外层落库 | 默认解析尊重显式目录，显式db优先；不改变外层落库 |
| quant/hl/signal_auditor.py:41-69 | 默认行情库及审计输出固定quant/data，构造期初始化输出库 | 手动CLI及测试；未见run_daily调用其完整审计执行 | 默认尊重显式目录，两角色独立覆盖；不启用生产审计下单 |
| quant-go/pkg/ops/db_diag.go:72-77 | hl路径硬编码ProjectRoot/quant/data | Go db tables/stats/freshness/continuity/integrity的公共dbMap | 改为cfg.DataDir/hyperliquid_1h.db；不改其他角色 |
| quant-go/pkg/config/paths.go:97-108 | trading缺库可回退邻目录；universe按projectRoot→dataDir | 全CLI/API入口配置 | 已知例外保留，后批明确契约再改；本批不碰.env加载 |
| quant-rs/bins/xnlh-ops/src/main.rs:356 | 显式目录不存在时可继续自动发现 | 多运维子命令 | 独立后批；先区分目录选择与只读/写入入口建目录职责 |
| main.rs:1491/1745/1963/2592等、heartbeat.rs:339等 | universe固定/相对探测/池缺失回退语义不一 | sync/inspect/verify/breadth/heartbeat | 独立后批，生产universe实体和池fallback不改成同一行情库 |

重要区别：universe.db是选股持久业务实体，目前Universe _DB_PATH、pool_bridge._universe_db_path与面板UNIVERSE_DB相互对齐；本轮实测三者都指向同一私有quant/universe/universe.db路径。XNLH_DATA_DIR的行情/账本目录不能不加区分地替换它，否则可能拆开评分、桥接和面板。生产历史两行情实体也不能因本地软链而合并。

rolling_backtest.py:568还有alpha存在性切到_STOCK_PERP_DB_PATH的业务源选择：属旧滚动评估入口，不能拿模块化回测已修复推断此入口已统一。本批先确保后者在显式目录下不跨目录；同目录不同角色的优先级保持现状，不改策略或回测模型。完整入口是否仍有其他错误待对应场景验证，不在这里宣称穷尽。

## 第一批具体修改计划（用户已于本会话明确“按这个范围修”）

只改下列5个业务文件及对应正式回归测试，不搬目录、不增加平台、不改import名称或拆模块：

1. Universe config：显式非空XNLH_DATA_DIR锚定目录下hyperliquid_1h.db；缺失/0字节/损坏不可回退旧B。消费方按原角色检测并报告目标库缺失/损坏；保留未配置时的历史自动发现。不得靠宽泛except恢复跨目录回退，不修改_DB_PATH、模型/评分参数或池状态。
2. Flask app：显式目录下STOCK_PERP_DB只指向所选目录；没有对应行情时返回明确错误/不可用，不能借旧B展示健康行情。保留未配置目录的兼容探测，所有query_db仍mode=ro，不创建缺失库。若API已有空对象表示未知，先核对真实前端再决定是否需要增加错误字段，不无故扩改共享页面。
3. FeedWatcher：显式db参数/CLI --db优先；未提供时才从当前明确目录决定alpha路径，未配置目录保持旧默认。默认解析避免函数默认参数在导入时绑定旧路径；None可表示自动，显式空字符串/非法路径应拒绝，不用db_path or default吞掉错误。fetch-only不因缺库失败、不新建数据库；仅明确sync操作可以初始化目标库/父目录。主函数打印与check/sync实际路径必须一致。
4. SignalAuditor：行情输入与审计输出独立解析，显式参数均保留；未提供时同样尊重所选目录，未配置保留旧布局。只允许初始化所选审计输出，行情输入缺失不得凭空造库或改读旧B；不传broker，不把构造器修改当授权联网/下单。
5. Go RunDBDiag：hl角色改用cfg.DataDir，其他dbMap键原样；真实tables/stats等入口在A存在/B存在与A缺失/B存在两组下均不能读B。该批不调用/修改.env加载，不动config.LoadConfig的trading/universe回退或SSH路径。

若实现中发现必须改以上文件之外的写池/引擎/模型/路径角色、目录迁移或公共导入，停下报差分与原因，不自动扩范围。

## 正反向验收与停止条件

- 子进程隔离组合：显式A缺失、0字节、损坏、有合法数据，外部B始终放有效且可区分数据；验证真实解析、读取和明确错误，不只比较路径字符串。
- Python写边界：Feed sync以假网络sender驱动真实写入，只写A指定输出；只检查/加载不造库；Auditor私有输出只写A，显式输入/输出覆盖相互独立。
- 未配置目录的历史布局与显式CLI覆盖正向用例保持；测试每次新进程，避免import缓存或默认参数制造假通过。
- Universe _DB_PATH/bridge路径/面板UNIVERSE_DB一致，不改变生产选池实体；测试不能调用真实run_daily或真实pool写入。
- Go真实RunDBDiag私有Config与缺库错误证明，不用重写dbMap的假实现，不让测试读宿主.env。
- 目标数据库与B旧库前后指纹/连接路径核验；零公共网络/生产/真实凭据。
- 修改后先定向测试与集中审查；含代码候选合main前按AGENTS跑一次最终全量13/13，失败保留原始收据，不为绿灯放宽断言。当前纯文档不跑门禁。
- 第一批停止于显式目录这条链通过；T-OPS-32总项仍保留Go配置、Rust入口角色、共享resolver导入建目录及物理布局评估，不把计划完成记成整个任务完成。

## 导入闭包证据与限制

根据本基线Git跟踪的Python源AST扫描，量化包内绝对/相对导入及quant/省略quant两种名称归一为边；未执行import来推断废弃。下面是直接入边，完整传递入边留python-probe.json。动态import、函数名字符串和手动CLI不能由静态图穷尽，因此结合上面的rg调用核对与实际入口记录，不以无入边判退役。

### quant.config.paths

- `quant/backtest/adapter/duckdb_catalog.py`
- `quant/backtest/pipeline/base.py`
- `quant/backtest/pipeline/engine.py`
- `quant/backtest/pipeline/storage.py`
- `quant/config/session_detect.py`
- `quant/hl/client.py`
- `quant/hl/rotation_driver.py`
- `quant/scripts/backfill_hl_history.py`
- `quant/scripts/backtest_hl_baseline.py`
- `quant/scripts/check_breadth.py`
- `quant/scripts/code_check.py`
- `quant/scripts/compare_rust_py.py`
- `quant/scripts/compare_trades.py`
- `quant/scripts/export_to_parquet.py`
- `quant/scripts/verify_integration.py`
- `quant/tests/test_backtest_source_boundary.py`
- `quant/trading/db.py`
- `quant/universe/asset_score_v2.py`
- `quant/universe/config.py`
- `quant/universe/data_refresh.py`
- `quant/universe/hyperliquid_selector.py`
- `quant/universe/rolling_backtest.py`

### quant.universe.config

- `quant/backtest/pipeline/base.py`
- `quant/scripts/verify_integration.py`
- `quant/tests/test_backtest_source_boundary.py`
- `quant/tests/test_rotation_freeze.py`
- `quant/tests/test_task_board_regressions.py`
- `quant/tests/test_volume_gate_keys.py`
- `quant/trading/pool_bridge.py`
- `quant/universe/asset_score_v2.py`
- `quant/universe/context_features.py`
- `quant/universe/data_refresh.py`
- `quant/universe/db.py`
- `quant/universe/momentum_selector.py`
- `quant/universe/quality_scorer.py`
- `quant/universe/registry.py`
- `quant/universe/report.py`
- `quant/universe/rolling_backtest.py`
- `quant/universe/rolling_engine.py`
- `quant/universe/run_daily.py`

### quant.hl.feed_watch

- `quant/scripts/backfill_hl_history.py`
- `quant/tests/test_hl_signal_auditor.py`
- `quant/tests/test_task_board_regressions.py`
- `quant/universe/data_refresh.py`

### quant.hl.signal_auditor

- `quant/tests/test_hl_signal_auditor.py`
- `quant/tests/test_task_board_regressions.py`

### quant.dashboard.app

- `quant/tests/test_dashboard_readonly.py`
- `quant/tests/test_engine_fixes_20260816.py`
- `quant/tests/test_risk_review_regressions.py`

## 原始来源身份与执行输出

```json
{
  "source_sha": "2a0ac36aaa06c11776ee5f52747fa6ef0422d9ac",
  "source_sha256": {
    "quant/config/paths.py": "4adc288f4b6acf2e605cf5201c0b302973e872f3d6ebd2e7972505ea23886028",
    "quant/universe/config.py": "15d48d96ce09c09f7344c7fd121dfa2d1b520197ceaf19f1d857e7c9184b3127",
    "quant/dashboard/app.py": "2e4e7d620e985a5587fb44d197982ddd7002a4e00654c098738096e628beb30d",
    "quant/hl/feed_watch.py": "5688ed349fa555d74627494f1ef60b0d77a8dcf68cd232db684f7518e6b894d6",
    "quant/hl/signal_auditor.py": "50296cce84f561d705c927a5a3e2d87b3bf566d0714bab0f042b7ee4b8d9cf3d",
    "quant-go/pkg/ops/db_diag.go": "151916c50075d49873988bad18d325ff1ac9390b2b44790c3909519e3d16c51a",
    "quant-go/pkg/config/paths.go": "1ea9d84d53e7c2c599e260d3c5b0d9afe862b9ef16a3f71d0068afd56e1b1fe7",
    "quant-rs/bins/xnlh-ops/src/main.rs": "79c6d269e34ad1ef922271caa740019b9e3d43e3aea94fca3ace5fb792c35f94"
  },
  "python_case_results": [
    {
      "case": "selected_missing",
      "universe_history": "quant/data/hyperliquid_1h.db",
      "universe_db": "quant/universe/universe.db",
      "bridge_universe_db": "quant/universe/universe.db",
      "dashboard_history": "quant/data/hyperliquid_1h.db",
      "dashboard_universe": "quant/universe/universe.db",
      "watcher_default": "quant/data/alpha_os.db",
      "watcher_explicit": "selected/alpha_os.db",
      "auditor_default_data": "quant/data/alpha_os.db",
      "auditor_default_output": "quant/data/signal_audit.db",
      "dashboard_actual_query": [
        {
          "marker": "legacy_B"
        }
      ],
      "sqlite_connections": [
        "quant/data/hyperliquid_1h.db"
      ],
      "selected_exists_after_import": true
    },
    {
      "case": "selected_zero",
      "universe_history": "quant/data/hyperliquid_1h.db",
      "universe_db": "quant/universe/universe.db",
      "bridge_universe_db": "quant/universe/universe.db",
      "dashboard_history": "selected/hyperliquid_1h.db",
      "dashboard_universe": "quant/universe/universe.db",
      "watcher_default": "quant/data/alpha_os.db",
      "watcher_explicit": "selected/alpha_os.db",
      "auditor_default_data": "quant/data/alpha_os.db",
      "auditor_default_output": "quant/data/signal_audit.db",
      "dashboard_actual_query": [
        {
          "error": "no such table: sentinel"
        }
      ],
      "sqlite_connections": [
        "selected/hyperliquid_1h.db"
      ],
      "selected_exists_after_import": true
    },
    {
      "case": "selected_valid",
      "universe_history": "selected/hyperliquid_1h.db",
      "universe_db": "quant/universe/universe.db",
      "bridge_universe_db": "quant/universe/universe.db",
      "dashboard_history": "selected/hyperliquid_1h.db",
      "dashboard_universe": "quant/universe/universe.db",
      "watcher_default": "quant/data/alpha_os.db",
      "watcher_explicit": "selected/alpha_os.db",
      "auditor_default_data": "quant/data/alpha_os.db",
      "auditor_default_output": "quant/data/signal_audit.db",
      "dashboard_actual_query": [
        {
          "marker": "selected_A"
        }
      ],
      "sqlite_connections": [
        "selected/hyperliquid_1h.db"
      ],
      "selected_exists_after_import": true
    },
    {
      "case": "unconfigured",
      "universe_history": "quant/data/hyperliquid_1h.db",
      "universe_db": "quant/universe/universe.db",
      "bridge_universe_db": "quant/universe/universe.db",
      "dashboard_history": "quant/data/hyperliquid_1h.db",
      "dashboard_universe": "quant/universe/universe.db",
      "watcher_default": "quant/data/alpha_os.db",
      "watcher_explicit": "selected/alpha_os.db",
      "auditor_default_data": "quant/data/alpha_os.db",
      "auditor_default_output": "quant/data/signal_audit.db",
      "dashboard_actual_query": [
        {
          "marker": "legacy_B"
        }
      ],
      "sqlite_connections": [
        "quant/data/hyperliquid_1h.db"
      ],
      "selected_exists_after_import": true
    }
  ],
  "go_result": [
    {
      "name": "legacy_B",
      "rows": 0
    }
  ],
  "go_fixture_before": {
    "selected/hyperliquid_1h.db": "f91a0ef63633c08c35ce696ab6d8c460f130e5d0cf580f9245bbe93a244e9cce",
    "project/quant/data/hyperliquid_1h.db": "8010b7d6d3a22a9862c16b7358546a3c94b1a6f05933113d67bb04be5276793e"
  },
  "go_fixture_after": {
    "selected/hyperliquid_1h.db": "f91a0ef63633c08c35ce696ab6d8c460f130e5d0cf580f9245bbe93a244e9cce",
    "project/quant/data/hyperliquid_1h.db": "8010b7d6d3a22a9862c16b7358546a3c94b1a6f05933113d67bb04be5276793e"
  }
}
```

## Python实际探针（已执行，临时源码/私有库已清）

```python
from pathlib import Path
import subprocess,tarfile,io,tempfile,sqlite3,json,os,hashlib,datetime,ast
ROOT=Path('/mnt/d/XNLH');OUT=ROOT/'scratch/nonbacktest-paths-20261020';OUT.mkdir(exist_ok=False)
WT=Path('/mnt/d/XNLH-wt/codex-T-OPS-32-nonbacktest-plan')
CHILD=r"""import sys,os,json,sqlite3,socket,inspect
from pathlib import Path
from urllib.parse import urlparse,unquote
base=Path(sys.argv[1]).resolve();case=sys.argv[2];selected=base/'selected'
sys.path[:0]=[str(base),str(base/'quant')]
import dotenv
dotenv.load_dotenv=lambda *a,**k:False
dotenv.find_dotenv=lambda *a,**k:''
def forbidden(*a,**k):raise RuntimeError('network forbidden in path probe')
socket.socket.connect=forbidden;socket.create_connection=forbidden;socket.getaddrinfo=forbidden
original=sqlite3.connect;connections=[]
def guarded(path,*a,**k):
    text=str(path)
    if text==':memory:':return original(path,*a,**k)
    file=unquote(urlparse(text).path) if text.startswith('file:') else text
    target=Path(file).resolve();assert target.is_relative_to(base),str(target)
    connections.append(str(target.relative_to(base)))
    return original(path,*a,**k)
sqlite3.connect=guarded
from quant.universe import config as uc
from quant.dashboard import app as da
from quant.hl.feed_watch import FeedWatcher
from quant.hl.signal_auditor import SignalAuditor
from quant.trading.pool_bridge import _universe_db_path
watcher=FeedWatcher();explicit=FeedWatcher(db_path=str(selected/'alpha_os.db'))
audit_params=inspect.signature(SignalAuditor).parameters
out={'case':case,'universe_history':str(Path(uc._STOCK_PERP_DB_PATH).relative_to(base)),'universe_db':str(Path(uc._DB_PATH).relative_to(base)),'bridge_universe_db':str(Path(_universe_db_path()).relative_to(base)),'dashboard_history':str(Path(da.STOCK_PERP_DB).relative_to(base)),'dashboard_universe':str(Path(da.UNIVERSE_DB).relative_to(base)),'watcher_default':str(Path(watcher.db_path).relative_to(base)),'watcher_explicit':str(Path(explicit.db_path).relative_to(base)),'auditor_default_data':str(Path(audit_params['db_path'].default).relative_to(base)),'auditor_default_output':str(Path(audit_params['audit_db_path'].default).relative_to(base)),'dashboard_actual_query':da.query_db(da.STOCK_PERP_DB,'SELECT marker FROM sentinel'),'sqlite_connections':connections,'selected_exists_after_import':selected.exists()}
print(json.dumps(out,ensure_ascii=False))
"""
archive=subprocess.check_output(['git','-C',str(ROOT),'archive','2a0ac36','quant'])
results=[]
with tempfile.TemporaryDirectory(dir=OUT,prefix='private-') as temp:
    parent=Path(temp)
    for case in ('selected_missing','selected_zero','selected_valid','unconfigured'):
        base=parent/case;base.mkdir()
        with tarfile.open(fileobj=io.BytesIO(archive),mode='r:') as tar:tar.extractall(base,filter='data')
        old=base/'quant/data';old.mkdir(exist_ok=True)
        for file in ('hyperliquid_1h.db','alpha_os.db'):
            with sqlite3.connect(old/file) as db:db.execute('CREATE TABLE sentinel(marker TEXT)');db.execute('INSERT INTO sentinel VALUES (?)',('legacy_B',))
        selected=base/'selected'
        if case!='selected_missing':selected.mkdir()
        if case=='selected_zero':(selected/'hyperliquid_1h.db').touch()
        if case=='selected_valid':
            with sqlite3.connect(selected/'hyperliquid_1h.db') as db:db.execute('CREATE TABLE sentinel(marker TEXT)');db.execute('INSERT INTO sentinel VALUES (?)',('selected_A',))
        env={'PATH':os.environ['PATH'],'HOME':str(base),'PYTHONPATH':str(base)+':'+str(base/'quant'),'PYTHONDONTWRITEBYTECODE':'1','PYTHON_DOTENV_DISABLED':'1','DASHBOARD_USER':'probe','DASHBOARD_PASS':'probe'}
        if case!='unconfigured':env['XNLH_DATA_DIR']=str(selected)
        start=datetime.datetime.now(datetime.timezone.utc).isoformat()
        proc=subprocess.run(['/home/man_shan_ji/xnlh-venv/bin/python','-',str(base),case],input=CHILD,text=True,capture_output=True,cwd=base,env=env,timeout=45)
        (OUT/(case+'.stdout')).write_text(proc.stdout);(OUT/(case+'.stderr')).write_text(proc.stderr)
        meta={'case':case,'started_utc':start,'finished_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'proc_returncode':proc.returncode,'stdout_sha256':hashlib.sha256(proc.stdout.encode()).hexdigest(),'stderr_sha256':hashlib.sha256(proc.stderr.encode()).hexdigest()}
        if proc.returncode:print(meta,proc.stderr);raise RuntimeError(case+' probe failed')
        meta['result']=json.loads(proc.stdout.strip().splitlines()[-1]);results.append(meta)
        print(json.dumps(meta['result'],ensure_ascii=False),flush=True)
# Static import reverse edges: tracked Python sources only, not a proof of complete dynamic imports.
names={}
for name in subprocess.check_output(['git','-C',str(ROOT),'ls-files','quant/**/*.py','quant/*.py'],text=True).splitlines():
    path=Path(name);module='.'.join(path.with_suffix('').parts)
    if module.endswith('.__init__'):module=module[:-9]
    names[module]=name
edges={module:set() for module in names}
for module,file in names.items():
    tree=ast.parse((ROOT/file).read_text());package=module if Path(file).name=='__init__.py' else module.rpartition('.')[0]
    for node in ast.walk(tree):
        if isinstance(node,ast.Import):
            for alias in node.names:
                target=alias.name if alias.name.startswith('quant.') else 'quant.'+alias.name
                if target in names:edges[module].add(target)
        elif isinstance(node,ast.ImportFrom):
            if node.level:
                parts=package.split('.');target='.'.join(parts[:len(parts)-node.level+1]+([node.module] if node.module else []))
            else:target=node.module or '';target=target if target.startswith('quant.') else 'quant.'+target
            if target in names:edges[module].add(target)
            for alias in node.names:
                if target+'.'+alias.name in names:edges[module].add(target+'.'+alias.name)
targets=['quant.config.paths','quant.universe.config','quant.hl.feed_watch','quant.hl.signal_auditor','quant.dashboard.app']
closure={}
for target in targets:
    seen={target};todo=[target]
    while todo:
        item=todo.pop()
        for mod,deps in edges.items():
            if item in deps and mod not in seen:seen.add(mod);todo.append(mod)
    closure[target]={'direct_importers':sorted(names[m] for m,deps in edges.items() if target in deps),'transitive_importers':sorted(names[m] for m in seen if m!=target)}
source_files=['quant/config/paths.py','quant/universe/config.py','quant/dashboard/app.py','quant/hl/feed_watch.py','quant/hl/signal_auditor.py','quant-go/pkg/ops/db_diag.go','quant-go/pkg/config/paths.go','quant-rs/bins/xnlh-ops/src/main.rs']
receipt={'source_sha':'2a0ac36aaa06c11776ee5f52747fa6ef0422d9ac','cases':results,'source_sha256':{f:hashlib.sha256((ROOT/f).read_bytes()).hexdigest() for f in source_files},'static_reverse_imports':closure,'network':'socket connect/getaddrinfo blocked in Python probes','dotenv':'load_dotenv disabled; child env rebuilt without host credentials','database':'private synthetic files only; sqlite path guard; all export/fixture files removed by TemporaryDirectory','limitation':'static imports miss dynamic imports; only Python config/constructor/query helpers exercised, not full scheduler/network/Go/Rust runtime'}
(OUT/'python-probe.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+'\n')

```

## Go实际探针（已执行，临时文件已清）

```go
package main
import (
 "context"
 "os"
 "path/filepath"
 "fmt"
 "xnlh/ops/pkg/config"
 "xnlh/ops/pkg/ops"
 "xnlh/ops/pkg/output"
)
func main() {
 base:=os.Args[1]
 cfg:=&config.Config{ProjectRoot:filepath.Join(base,"project"),DataDir:filepath.Join(base,"selected"),TradingDBPath:filepath.Join(base,"selected","trading_log.db"),AlphaOSDBPath:filepath.Join(base,"selected","alpha_os.db"),UniverseDBPath:filepath.Join(base,"selected","universe.db")}
 printer:=output.NewPrinter(os.Stdout,os.Stderr,output.FormatJSON,true,false,false)
 if err:=ops.RunDBDiag(context.Background(),cfg,printer,ops.DBDiagOptions{Action:"tables",TargetDB:"hl"});err!=nil {fmt.Fprintln(os.Stderr,err);os.Exit(1)}
}

```
