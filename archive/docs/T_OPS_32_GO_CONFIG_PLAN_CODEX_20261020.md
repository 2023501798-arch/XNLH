# T-OPS-32 第二批：Go 配置与同步路径计划

- 执行人：codex。
- 基线：c2c7fd37d13099a9d4e80ffcf7e066f4c4b368d4（首批已由用户明确批准并快进合入）。
- 本轮：本地隔离取证与计划；没有修改业务源码，没有执行同步或连接生产。
- 本文为计划时点记录。用户随后明确“按这两文件范围修”，实施与最终门禁见[修复报告](T_OPS_32_GO_CONFIG_SYNC_FIX_CODEX_20261020.md)；不继承首批生产权限。

## 为什么下一批处理这里

首批修正了 RunDBDiag 的 HL 角色，但真实 CLI 会先经过 LoadConfigWithOptions。
若这个入口仍把用户选定的账本目录换成旧目录，读库消费者仍可能展示错误账本。
同时 RunSync 在独立表内固定了下载路径，不消费该解析结果；只修读取配置会保留读写不一致。

## 已核实的调用链与证据等级

`cmd/xnlh-ctl/main.go:64` -> `LoadConfigWithOptions` -> Config -> `RunDBDiag` / serve 只读 API / sync。

1. P1（本地运维数据正确性）：环境变量显式指定 A，A/trading_log.db 缺失，且 A 的父目录下 quant/data/trading_log.db 存在 B，实际 LoadConfigWithOptions -> RunDBDiag(tables,trading) 成功显示 `legacy_B`，无错误。A 有库时则显示 `selected_A`。不是所有 A 布局都会触发，旧候选由 filepath.Dir(dataDir) 拼接。
2. P1（同源配置）：只在显式 ConfigFile 中写 XNLH_DATA_DIR，解析器在加载文件前调用 resolveDataDir，且之后不消费文件中的数据目录。实际入口显示 `auto_discovered_B`。文件本身正常加载，不把这描述为所有配置项都失效。
3. P2（静态确认、同步未运行）：RunSync 的 trading/alpha 目标分别固定 ProjectRoot/data 下，忽略 cfg.TradingDBPath/AlphaOSDBPath。配置选择 A 后，其读写目标可不同。未运行 SSH、SCP 或 RunSync，不声称已有下载错位事件。
4. 选池角色属于独立约束：当前 project/quant/universe/universe.db 优先，缺失才选 dataDir/universe.db。私有用例证实两条分支。这本身不能直接定性为“应该把选池库搬进 A”；Python 写池和桥接仍保留项目角色。第二批不改变 universe 解析优先级。

实际 Go 取证用 Git archive 导出固定源码，只增加 scratch 内 runner，调用真实 LoadConfigWithOptions 与 RunDBDiag，没有手写复制路径解析。CLI run 函数及 serve HTTP 未在本轮执行，其消费者关系来自静态核对。SQLite 内使用可区分表名，没有任何交易业务数据。

## 拟定最小修改范围（待确认）

业务文件仅两份，及对应正式测试：

- `quant-go/pkg/config/paths.go`：读取现有配置文件映射后再解析数据目录，明确环境变量优先于配置文件，未配置保留自动发现。显式目录的 trading_log.db 缺失/0 字节/损坏均不得触发跨目录回退；错误由原只读消费方报告，不创建缺库。显式空白或非法路径需明确拒绝，路径规范化必须与既有相对路径契约兼容。不修改账户、SSH/API 配置的优先级，不扩大 .env 自动搜索或读取范围。
- `quant-go/pkg/ops/sync.go`：本地 trading/alpha 下载目标采用 cfg.TradingDBPath 与 cfg.AlphaOSDBPath，保持明确读取与同步写入目标一致；universe 继续采用现有项目 canonical 目标，不借此合并选池实体。远端源路径、backup 参数与本地备份留存、远端临时清理及校验流程保留。需要抽取内部目标构造或注入传输时，仍在同文件完成，不改公共 import、不拆模块。

这会改变显式配置下同步的本地写入目标，必须在确认后实施，不自动运行真实同步。若未来需要允许 universe 独立覆盖，单列角色约定与 Python/桥接闭包，不塞入本批。

## 测试及完成条件

- 首先固化两个当前已复现的真实入口反例；新实现对 A 缺失、0 字节、损坏、有效都必须锚定 A，B 始终有效且可区分。
- 测试 environment > ConfigFile > 既有自动发现、显式相对路径/空白值、未配置兼容，避免只测 resolveDataDir 私有函数。
- 配置/读取测试不得创建 A；所有输入及 B 前后 SHA 一致。子进程重建环境；默认宿主 .env、自动发现数据库目录均在私有 mount namespace 中覆盖，不读凭据、不连接生产。
- 真实 RunSync 使用隔离传输/进程 fixture 验证 trading、alpha 的下载落点与读取 Config 一致，缺父目录时仅在明确 sync 操作创建目标；取证来源不能只靠测试自写目标表。覆盖单目标/all、默认兼容、失败不覆盖旧目标、备份与清理。不执行真实 SSH/SCP。
- 保留 universe 的项目角色正例与既有 fallback，不因显式行情/账本目录改变选池实体。
- 定向 config/ops/serve 测试与 Go race/vet；独立审查后，对最终含代码候选运行一次 code_check.py --full。失败保留收据，不改断言求绿。
- 结束于上述两文件问题收口，Rust detect_data_dir、Python import 建目录、物理库/软链整理及 L3/Q1 不扩入。

## 首批状态及发布关系

首批已合入 main@c2c7fd3；Python/Go 修改尚未部署。此前09:28告警 ops 发布及其文档已包含在该主干，不重复合旧文档分支。不能用首批合入授权执行生产部署。

本轮选择先把同链剩余解析/同步问题定位清楚；没有证据表明必须立刻替换生产交易引擎。本轮不核查生产新鲜度或资金状态。

## 隔离失误与纠正

第一轮 `config_file_only` 没有屏蔽自动发现数据库目录，真实入口只读命中了本地 /mnt/d/XNLH/data/trading_log.db，并显示历史表名/行数；未读取生产、未执行写库或同步。该轮未对宿主库做前后指纹，不宣称已用 SHA 证明宿主文件不变。原记录保留 `receipt-initial-isolation-gap.json`；这不是“全程仅私有库”的证据。

修正后在私有 user/mount/network namespace 内用合成目录覆盖宿主自动发现数据目录，并用空文件覆盖宿主 .env（不读取原内容、宿主文件不替换）。重跑四场景均有直接数字退出0，私有输入前后 SHA 相等；临时源码/数据库/二进制自动删除。宿主仍可能被 stat 判断存在（用于决定挂载），不等同读取内容。构建在正常 namespace，探针执行关闭网络。未运行全量门禁，因只有取证/文档变更。

## 最终原始收据

```json
{
  "source_sha": "c2c7fd37d13099a9d4e80ffcf7e066f4c4b368d4",
  "finished_utc": "2026-10-20T14:19:45.811643+00:00",
  "cases": [
    {
      "returncode": 0,
      "stdout": {
        "data_dir": "/mnt/d/XNLH/scratch/go-config-plan-20261020/private-1g1awjof/selected_missing/project/selected",
        "trading": {
          "error": "",
          "stderr": "",
          "stdout": "[\n  {\n    \"name\": \"legacy_B\",\n    \"rows\": 0\n  }\n]\n"
        },
        "trading_path": "/mnt/d/XNLH/scratch/go-config-plan-20261020/private-1g1awjof/selected_missing/project/quant/data/trading_log.db",
        "universe": {
          "error": "",
          "stderr": "",
          "stdout": "[\n  {\n    \"name\": \"project_pool\",\n    \"rows\": 0\n  }\n]\n"
        },
        "universe_path": "/mnt/d/XNLH/scratch/go-config-plan-20261020/private-1g1awjof/selected_missing/project/quant/universe/universe.db"
      },
      "stderr": "",
      "masked_host_env_paths": [
        "/mnt/d/XNLH/.env",
        "/mnt/d/XNLH/data"
      ],
      "case": "selected_missing",
      "db_hashes_unchanged": true,
      "selected_trading_created": false,
      "private_root": "/mnt/d/XNLH/scratch/go-config-plan-20261020/private-1g1awjof/selected_missing"
    },
    {
      "returncode": 0,
      "stdout": {
        "data_dir": "/mnt/d/XNLH/scratch/go-config-plan-20261020/private-1g1awjof/selected_valid/project/selected",
        "trading": {
          "error": "",
          "stderr": "",
          "stdout": "[\n  {\n    \"name\": \"selected_A\",\n    \"rows\": 0\n  }\n]\n"
        },
        "trading_path": "/mnt/d/XNLH/scratch/go-config-plan-20261020/private-1g1awjof/selected_valid/project/selected/trading_log.db",
        "universe": {
          "error": "",
          "stderr": "",
          "stdout": "[\n  {\n    \"name\": \"project_pool\",\n    \"rows\": 0\n  }\n]\n"
        },
        "universe_path": "/mnt/d/XNLH/scratch/go-config-plan-20261020/private-1g1awjof/selected_valid/project/quant/universe/universe.db"
      },
      "stderr": "",
      "masked_host_env_paths": [
        "/mnt/d/XNLH/.env",
        "/mnt/d/XNLH/data"
      ],
      "case": "selected_valid",
      "db_hashes_unchanged": true,
      "selected_trading_created": true,
      "private_root": "/mnt/d/XNLH/scratch/go-config-plan-20261020/private-1g1awjof/selected_valid"
    },
    {
      "returncode": 0,
      "stdout": {
        "data_dir": "/mnt/d/XNLH/data",
        "trading": {
          "error": "",
          "stderr": "",
          "stdout": "[\n  {\n    \"name\": \"auto_discovered_B\",\n    \"rows\": 0\n  }\n]\n"
        },
        "trading_path": "/mnt/d/XNLH/data/trading_log.db",
        "universe": {
          "error": "",
          "stderr": "",
          "stdout": "[\n  {\n    \"name\": \"project_pool\",\n    \"rows\": 0\n  }\n]\n"
        },
        "universe_path": "/mnt/d/XNLH/scratch/go-config-plan-20261020/private-1g1awjof/config_file_only/project/quant/universe/universe.db"
      },
      "stderr": "",
      "masked_host_env_paths": [
        "/mnt/d/XNLH/.env",
        "/mnt/d/XNLH/data"
      ],
      "case": "config_file_only",
      "db_hashes_unchanged": true,
      "selected_trading_created": false,
      "private_root": "/mnt/d/XNLH/scratch/go-config-plan-20261020/private-1g1awjof/config_file_only"
    },
    {
      "returncode": 0,
      "stdout": {
        "data_dir": "/mnt/d/XNLH/scratch/go-config-plan-20261020/private-1g1awjof/project_universe_missing/project/selected",
        "trading": {
          "error": "",
          "stderr": "",
          "stdout": "[\n  {\n    \"name\": \"legacy_B\",\n    \"rows\": 0\n  }\n]\n"
        },
        "trading_path": "/mnt/d/XNLH/scratch/go-config-plan-20261020/private-1g1awjof/project_universe_missing/project/quant/data/trading_log.db",
        "universe": {
          "error": "",
          "stderr": "",
          "stdout": "[\n  {\n    \"name\": \"selected_other_pool\",\n    \"rows\": 0\n  }\n]\n"
        },
        "universe_path": "/mnt/d/XNLH/scratch/go-config-plan-20261020/private-1g1awjof/project_universe_missing/project/selected/universe.db"
      },
      "stderr": "",
      "masked_host_env_paths": [
        "/mnt/d/XNLH/.env",
        "/mnt/d/XNLH/data"
      ],
      "case": "project_universe_missing",
      "db_hashes_unchanged": true,
      "selected_trading_created": false,
      "private_root": "/mnt/d/XNLH/scratch/go-config-plan-20261020/private-1g1awjof/project_universe_missing"
    }
  ],
  "source_sha256": {
    "quant-go/pkg/config/paths.go": "1ea9d84d53e7c2c599e260d3c5b0d9afe862b9ef16a3f71d0068afd56e1b1fe7",
    "quant-go/pkg/ops/db_diag.go": "3d4dbb854cb5af6e6a73edaffb41e1ff6eac8140969eda0f3aff27ab4b818d95",
    "quant-go/pkg/ops/sync.go": "e5970125148e06b91cac1e7df996656e7ef9e9ee3b4b77ad30ccc70ee49fb932"
  },
  "scope": "actual LoadConfigWithOptions -> RunDBDiag tables; private SQLite only; host env and autodiscovery directories masked in a private mount namespace; network disabled; no SSH or sync execution"
}
```

## 自包含探针（修正隔离版本）

```python
from pathlib import Path
import os,subprocess,tempfile,tarfile,io,sqlite3,json,hashlib,datetime
ROOT=Path('/mnt/d/XNLH');OUT=ROOT/'scratch/go-config-plan-20261020';OUT.mkdir(exist_ok=True)
GO=r"""package main
import("bytes";"context";"encoding/json";"os";"xnlh/ops/pkg/config";"xnlh/ops/pkg/ops";"xnlh/ops/pkg/output")
func main(){opts:=config.LoadOptions{};if len(os.Args)>1{opts.ConfigFile=os.Args[1]};c,e:=config.LoadConfigWithOptions(opts);if e!=nil{panic(e)};results:=map[string]interface{}{"data_dir":c.DataDir,"trading_path":c.TradingDBPath,"universe_path":c.UniverseDBPath};for _,role:=range []string{"trading","universe"}{var b,errs bytes.Buffer;p:=output.NewPrinter(&b,&errs,output.FormatJSON,true,false,false);e=ops.RunDBDiag(context.Background(),c,p,ops.DBDiagOptions{Action:"tables",TargetDB:role});m:=map[string]interface{}{"stdout":b.String(),"stderr":errs.String(),"error":""};if e!=nil{m["error"]=e.Error()};results[role]=m};json.NewEncoder(os.Stdout).Encode(results)}
"""
INNER=r"""import sys,subprocess,json
from pathlib import Path
empty=sys.argv[1];binary=sys.argv[2];cfg=sys.argv[3];fallback=sys.argv[4]
masked=[]
for p in ('/mnt/d/XNLH/.env','/opt/xnlh/.env'):
    if Path(p).exists():
        subprocess.run(['mount','--bind',empty,p],check=True);masked.append(p)
for target in ('/mnt/d/XNLH/data','/opt/xnlh/data'):
    if Path(target).is_dir():
        subprocess.run(['mount','--bind',fallback,target],check=True);masked.append(target)
p=subprocess.run([binary,*([cfg] if cfg else [])],capture_output=True,text=True,timeout=30)
print(json.dumps({'returncode':p.returncode,'stdout':p.stdout,'stderr':p.stderr,'masked_host_env_paths':masked}))
"""
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def db(p,table):
    p.parent.mkdir(parents=True,exist_ok=True)
    with sqlite3.connect(p) as c:c.execute('CREATE TABLE '+table+'(marker TEXT)')
results=[]
with tempfile.TemporaryDirectory(dir=OUT,prefix='private-') as tmp:
    base=Path(tmp);source=base/'source';source.mkdir()
    raw=subprocess.check_output(['git','-C',str(ROOT),'archive','c2c7fd3','quant-go'])
    with tarfile.open(fileobj=io.BytesIO(raw),mode='r:') as t:t.extractall(source,filter='data')
    module=source/'quant-go';(module/'scratch').mkdir();(module/'scratch/probe.go').write_text(GO)
    binary=base/'probe';empty=base/'empty';empty.touch();fallback=base/'autodetect';fallback.mkdir();db(fallback/'trading_log.db','auto_discovered_B')
    build=subprocess.run(['go','build','-o',str(binary),'./scratch/probe.go'],cwd=module,text=True,capture_output=True,timeout=180)
    (OUT/'build.stdout').write_text(build.stdout);(OUT/'build.stderr').write_text(build.stderr)
    assert build.returncode==0,build.stderr
    for case in ('selected_missing','selected_valid','config_file_only','project_universe_missing'):
        root=base/case;project=root/'project';selected=project/'selected';selected.mkdir(parents=True)
        old=project/'quant/data/trading_log.db';db(old,'legacy_B')
        if case=='selected_valid':db(selected/'trading_log.db','selected_A')
        if case!='project_universe_missing':db(project/'quant/universe/universe.db','project_pool')
        db(selected/'universe.db','selected_other_pool')
        configfile=project/'private.env';configfile.write_text('XNLH_DATA_DIR='+str(selected)+'\nHL_MASTER_ADDRESS=0x0000000000000000000000000000000000000000\n')
        env={'PATH':os.environ['PATH'],'HOME':str(root),'XNLH_PROJECT_ROOT':str(project)}
        if case!='config_file_only':env['XNLH_DATA_DIR']=str(selected)
        watched=list(root.rglob('*.db'));before={str(p.relative_to(root)):digest(p) for p in watched}
        p=subprocess.run(['unshare','-Urnm','--','/home/man_shan_ji/xnlh-venv/bin/python','-c',INNER,str(empty),str(binary),str(configfile) if case=='config_file_only' else '',str(fallback)],cwd=project,env=env,text=True,capture_output=True,timeout=45)
        assert p.returncode==0,p.stderr
        r=json.loads(p.stdout);assert r['returncode']==0,r
        payload=json.loads(r['stdout']);r['stdout']=payload
        after={str(p.relative_to(root)):digest(p) for p in root.rglob('*.db')}
        assert before==after,(before,after)
        r.update(case=case,db_hashes_unchanged=True,selected_trading_created=(selected/'trading_log.db').exists(),private_root=str(root))
        results.append(r);print(json.dumps(r,ensure_ascii=False),flush=True)
    receipt={'source_sha':'c2c7fd37d13099a9d4e80ffcf7e066f4c4b368d4','finished_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'cases':results,'source_sha256':{f:digest(ROOT/f) for f in ('quant-go/pkg/config/paths.go','quant-go/pkg/ops/db_diag.go','quant-go/pkg/ops/sync.go')},'scope':'actual LoadConfigWithOptions -> RunDBDiag tables; private SQLite only; host env and autodiscovery directories masked in a private mount namespace; network disabled; no SSH or sync execution'}
    (OUT/'receipt.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+'\n')

```
