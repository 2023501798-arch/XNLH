# T-OPS-32 首批非回测路径边界修复（codex；2026-10-20）

基线main@2a0ac36；用户明确“按这个范围修”，批准[五文件计划](T_OPS_32_NON_BACKTEST_PLAN_CODEX_20261020.md)。本候选只含五个业务文件、正式回归和文档；未合main、未操作生产。

## 改动与契约

- Universe行情显式目录缺库不再回退旧B；未配置仍自动发现，_DB_PATH不变。配置声明保持可导入，缺库按现有消费者返回无数据/报错，未改消费者全部错误语义，不声称统一成一个异常契约。
- Flask历史行情路径在既有dotenv加载之后判定显式目录，隐式server默认随后填充。显式目录缺库/损坏不回退；/api/pool的stock_perp明确valid=false/unavailable/error，其他只读接口和共享页面不改。未配置旧布局兼容。
- FeedWatcher默认参数构造时解析XNLH_DATA_DIR；显式文件与target_db优先，空/空白/NUL/目录路径拒绝，不以or回退。检查用mode=ro且关闭连接，缺失/坏库明确不可用；只有sync创建选中输出。CLI打印实际目标与错误。
- SignalAuditor行情输入和审计输出独立解析，默认遵守显式目录，显式参数优先；审计输出可初始化，行情只读且缺失不造库。相同路径/软硬链接输出不得把审计DDL写入行情。CLI可独立指定--audit-db，不传broker、不联网。
- Go诊断HL路径改用cfg.DataDir/hyperliquid_1h.db，其他三个角色不变。未改Go配置.env加载/回退或Rust。

## 测试与审查（阶段记录；最终结果见后文）

- 新正式Python回归先在旧业务上7 failed/3 passed，Go valid/missing/corrupt均读旧B而失败；原始red-python/red-go日志和直接数字退出码保留。
- 第一轮候选定向42 passed/1 failed，暴露CLI缺错误/路径显示，已补；未修改失败断言迁就。
- 独立Python与跨模块审查发现dotenv时序漏洞：两类真实配置文件能设目录而显式标记尚未更新；探针复现并加入真实dotenv回归。首版新增测试错误要求提前导入Universe被面板dotenv重载，已收窄为Flask真实路径断言，保留red与red-v2记录；两反例在修复前均失败，修复后通过。
- 45项Python定向通过（新边界+HL auditor/feed+data_refresh+dashboard只读+回测源边界）；Go ops全包race与vet通过。独立Python、Go、通用跨模块审阅均已复核无剩余阻塞；语言审阅不替代全量门禁。
- Go tables覆盖valid/missing/zero/corrupt，stats覆盖HL有/无，trading/alpha/universe真实tables正例和输入/旧B哈希不变。保留Go既有语义：0字节库可以是空schema；stats缺库可跳过，不声称所有动作都非零fail-closed。
- Python子进程只读私有源码/合成库，网络禁用，默认dotenv禁用；两个配置文件场景仅准真实读取指定私有文件。测试不读取宿主.env/真实库。全量拟在user+mount namespace隐藏现有宿主凭据文件，避免Go既有配置测试触及真实.env；不更改业务加载逻辑或宿主文件。
- 原始日志与数字退出码：主仓scratch/nonbacktest-boundary-20261020/。当前不重复跑全量pytest；最终code_check --full待固定本提交后执行。

## 保留边界

首批只修显式目录这条链；Go LoadConfig的trading/universe回退、Rust detect_data_dir/各universe角色、共享resolver导入建目录及物理布局评估仍由T-OPS-32总项保留。未搬库/拔链、改import名称、改变模型或交易引擎；未部署、未读取生产库、未发送消息。


## 最终全量验证与实际证据

最终业务/正式测试提交 `9240897f7e065ca0640cb6c6c1e917f95abd31de`；开始时tracked diff/status为空。之后只补本报告、看板和已完成告警部署文档，不再改五业务文件或正式测试。

初轮全量使用user+mount+network namespace（unshare -Urnm），额外切断了旧Python测试依赖的DNS和Go httptest本地回环：11/13、数字退出1；TESTS 2failed/434passed/6skipped，GO的真实错误为127.0.0.1 network is unreachable。失败日志/收据保留，不手改原始退出码。仅改验证环境为user+mount namespace（unshare -Urm），保留凭据文件空视图，恢复原测试网络；先定向复核原两个Python失败用例2passed和Go全包强制-count=1通过，再对同一源码重跑全量。没有改门禁/业务/断言迁就。网络未全局封锁，旧测试仍有DNS查询；新边界测试自身阻断公共网络，不把全量称为网络全隔离。

- 最终门禁：13/13 PASS，直接数字退出 `0`；门禁内338.75秒，外部monotonic 338.836秒。
- TESTS：436 passed / 6 skipped；PARITY_CONTRACT 2 passed / 20 deselected；其余分项见下方原始输出。
- 最终原始日志SHA256 `fcd01f9594d141973086463b709ebbdcc28bf646e972b9a0cf1d50612144f5b7`；失败轮SHA256 `42b09c2ad4fcde2cea69827d4e530c28ebeceeb8e00cf8c6c96b6784112ed19a`。
- Go最终构建物（未安装）：10,887,428字节，SHA256 `a0366fb8ca497b807a925786a32a3719c5971ec784f72d98a08cebc3e0fc465f`，保留主仓scratch/nonbacktest-boundary-20261020/xnlh-ctl。

### 原始门禁输出（失败轮与通过轮均保留）

```text
===========================================================================
  XNLH Code Check — 全量发布门禁 (13/13 完整验证)
===========================================================================
  [PASS] BLIND            (35.54s) — Total Return:        +14.55% | U-1 guard ON
  [PASS] DATA             ( 2.77s) — 核心 [('SNDK', 4584), ('SPCX', 3537)], universe 175 标的, hyperliquid_1h 212 标的 (最新 5.1 天前), 格式统一无重复
  [PASS] SYNTAX           ( 0.95s) — 145 files
  [PASS] F821             ( 0.23s) — all clean
  [PASS] PARAM_AUDIT      ( 2.30s) — 🎉 审计全部通过: 52/52 项参数 100% 吻合！实盘与回测无断链。
  [FAIL] TESTS            (252.97s) — 2 failed, 434 passed, 6 skipped in 252.02s (0:04:12)
  [PASS] PARITY_CONTRACT  ( 2.54s) — 2 passed, 20 deselected in 2.08s
  [PASS] INTEGRATION      (14.69s) — RESULT: 6 PASS / 0 FAIL
  [PASS] RUST_PARITY      ( 3.41s) — RESULT: 0 discrepancies
  [PASS] RUST_CONTRACT    ( 1.02s) — 汇总: 实盘域 ERROR 0 / WARN 16   ｜   回测域记录 100 处（豁免）
  [PASS] OPS_PARITY       (14.45s) — 🎉 [PASS] ALL OPS PARITY CHECKS PASSED (100% Match)
  [FAIL] GO               (15.96s) — go test 失败: ok  	xnlh/ops/cmd/xnlh-ctl	0.339s
ok  	xnlh/ops/pkg/config	0.010s
ok  	xnlh/ops/pkg/db	0.496s
--- FA
  [PASS] DOCS_AUDIT       ( 0.23s) — README/依赖清单/环境模板 100% 同源无过时残留
===========================================================================
  RESULT: 11/13 PASS [总耗时: 347.08s]  FAILED: ['TESTS', 'GO']
===========================================================================

```

```text
===========================================================================
  XNLH Code Check — 全量发布门禁 (13/13 完整验证)
===========================================================================
  [PASS] BLIND            (32.95s) — Total Return:        +14.55% | U-1 guard ON
  [PASS] DATA             ( 2.58s) — 核心 [('SNDK', 4584), ('SPCX', 3537)], universe 175 标的, hyperliquid_1h 212 标的 (最新 5.1 天前), 格式统一无重复
  [PASS] SYNTAX           ( 0.79s) — 145 files
  [PASS] F821             ( 0.14s) — all clean
  [PASS] PARAM_AUDIT      ( 2.12s) — 🎉 审计全部通过: 52/52 项参数 100% 吻合！实盘与回测无断链。
  [PASS] TESTS            (239.00s) — 436 passed, 6 skipped in 238.08s (0:03:58)
  [PASS] PARITY_CONTRACT  ( 2.54s) — 2 passed, 20 deselected in 2.07s
  [PASS] INTEGRATION      (13.77s) — RESULT: 6 PASS / 0 FAIL
  [PASS] RUST_PARITY      ( 3.40s) — RESULT: 0 discrepancies
  [PASS] RUST_CONTRACT    ( 0.97s) — 汇总: 实盘域 ERROR 0 / WARN 16   ｜   回测域记录 100 处（豁免）
  [PASS] OPS_PARITY       (13.35s) — 🎉 [PASS] ALL OPS PARITY CHECKS PASSED (100% Match)
  [PASS] GO               (26.89s) — 静态同源 / vet / test / build 全通 (Go 1.22 确定性可复现构建)
  [PASS] DOCS_AUDIT       ( 0.24s) — README/依赖清单/环境模板 100% 同源无过时残留
===========================================================================
  RESULT: 13/13 PASS [总耗时: 338.75s]
===========================================================================

```

### 未验证的6项skip

仅对这6项查询原因，没有重复运行全套pytest；跳过不算通过。

```text
ssssss                                                                   [100%]
=========================== short test summary info ============================
SKIPPED [1] quant/tests/test_engine_fixes_20260816.py:187: 环境依赖: 需K线种子/已归档db_cleanup — 本地不可复现, 见DECISIONS V22.x
SKIPPED [1] quant/tests/test_engine_fixes_20260816.py:322: 环境依赖: 需K线种子/已归档db_cleanup — 本地不可复现, 见DECISIONS V22.x
SKIPPED [1] quant/tests/test_engine_fixes_20260816.py:431: 环境依赖: 需K线种子/已归档db_cleanup — 本地不可复现, 见DECISIONS V22.x
SKIPPED [2] quant/tests/test_system_audit_remaining.py:255: Node unavailable: frontend behaviour not verified in this environment
SKIPPED [1] quant/tests/test_system_audit_remaining.py:338: fresh release binary unavailable; smoke not verified
6 skipped in 2.84s

```

### 真实选股消费者补充探针

同一业务SHA下，真实`quant.universe.registry._count_1h_bars`在私有A缺失/0字节/坏库/有效库四场景：分别返回0、0、DatabaseError、1。旧B固定有3条记录且从未连接；全部私有数据库前后哈希不变。此结果是额外离线探针，不冒称完整run_daily、写池或生产换股验收。首版探针在结果打印处漏import json，未形成成功收据；补齐探针导入后四场景通过，业务/正式测试不变。

### 输入、后端与凭据隔离

- 门禁输入是本地历史源的私有SQLite backup；HL逻辑名指向私有alpha实体，不描述成两个独立物理库。下面的源库前/后SHA一致只证明三个主文件，不包括所有缓存/旁文件，也不是生产库证明。
- Rust业务未改，复用已绑定SHA的ops38756e4a与backtest1eac9f85；记录了实际Python/Go/PyO3身份，不冒称独立环境可重建（L3仍保留）。
- 本轮既有宿主/mnt/d/XNLH/.env仅在新mount namespace内绑定空文件视图，原文件未替换、未读取内容。namespace结束视图自动消失，Go旧LoadConfig测试可安全读取空视图；没有放宽或修改产品的.env加载逻辑。namespace uid为0但映射原本地用户，不使用生产sudo。
- 原始收据、私有输入/后端哈希、失败轮lastfailed、后续复测、环境与Go产物身份全部在主仓scratch/nonbacktest-boundary-20261020/；本轮没有网络连接生产，没有沿用之前生产写权限。

```json
{
  "full_gate": {
    "source_sha": "9240897f7e065ca0640cb6c6c1e917f95abd31de",
    "tracked_diff_empty_before": true,
    "started_utc": "2026-10-20T13:46:20.318905+00:00",
    "finished_utc": "2026-10-20T13:51:59.154650+00:00",
    "monotonic_seconds": 338.836,
    "proc_returncode": 0,
    "log_sha256": "fcd01f9594d141973086463b709ebbdcc28bf646e972b9a0cf1d50612144f5b7"
  },
  "inputs": {
    "inputs": [
      {
        "source": "/mnt/d/XNLH/scratch/fresh_data/alpha_os.db",
        "source_sha256": "401c50b8503f9c512a4f0fc456e4326f64b7a1c77cd7eebc882e2455c7db4a3e",
        "private_copy": "/mnt/d/XNLH-wt/codex-T-FIX-20261020-nonbacktest-boundary/scratch/gate-data/alpha_os.db",
        "private_sha256": "b0a08258cc85df1a334c0f5c65a773d6680a632875261f255aed39f7b5ab5700"
      },
      {
        "source": "/mnt/d/XNLH/scratch/fresh_data/universe.db",
        "source_sha256": "1144edec028341a0b01461b72fbadc699af5022f069c759133233482f612966d",
        "private_copy": "/mnt/d/XNLH-wt/codex-T-FIX-20261020-nonbacktest-boundary/scratch/gate-data/universe.db",
        "private_sha256": "ca9f3688bb373751b7fb475284559497b6fb98e48906ca0ed5ecb309136d0c0b"
      },
      {
        "source": "/mnt/d/XNLH/scratch/fresh_data/trading_log.db",
        "source_sha256": "f1b41c216ff692a7230b1834ebe87fa54c4a2d977c36abada43d1db1089558c7",
        "private_copy": "/mnt/d/XNLH-wt/codex-T-FIX-20261020-nonbacktest-boundary/scratch/gate-data/trading_log.db",
        "private_sha256": "b52e85538f696f1a7b86be68df92ac9a4438b1298a7fe43146ceae49391c8c21"
      }
    ],
    "backends": [
      {
        "source": "/mnt/d/XNLH/scratch/alert-delivery-20261020/xnlh-ops",
        "source_sha256": "38756e4a2cc546f3113d6169c00507592696b12e402cdd3f4f9e3a8bb9c82e33",
        "backend": "/mnt/d/XNLH-wt/codex-T-FIX-20261020-nonbacktest-boundary/scratch/gate-target/release/xnlh-ops",
        "backend_sha256": "38756e4a2cc546f3113d6169c00507592696b12e402cdd3f4f9e3a8bb9c82e33"
      },
      {
        "source": "/home/man_shan_ji/.cargo_target_cache/xnlh/release/backtest-cli",
        "source_sha256": "1eac9f8512f864df75fd24a0f9389b4f8d9f49dd4f8d0daf6ef7cd0639a99e4f",
        "backend": "/mnt/d/XNLH-wt/codex-T-FIX-20261020-nonbacktest-boundary/scratch/gate-target/release/backtest-cli",
        "backend_sha256": "1eac9f8512f864df75fd24a0f9389b4f8d9f49dd4f8d0daf6ef7cd0639a99e4f"
      }
    ],
    "private_data_dir": "/mnt/d/XNLH-wt/codex-T-FIX-20261020-nonbacktest-boundary/scratch/gate-data",
    "wiring": [
      "/mnt/d/XNLH-wt/codex-T-FIX-20261020-nonbacktest-boundary/data",
      "/mnt/d/XNLH-wt/codex-T-FIX-20261020-nonbacktest-boundary/quant/universe/universe.db",
      "/mnt/d/XNLH-wt/codex-T-FIX-20261020-nonbacktest-boundary/quant-rs/target"
    ],
    "logical_historical_alias": "hyperliquid_1h.db -> private alpha_os.db",
    "production_read": false,
    "independent_build_proof": false,
    "preparation_note": "First wiring attempt refused a preexisting empty worktree/data created during targeted tests; verified empty then rmdir, no existing database removed."
  },
  "source_databases_after": [
    {
      "path": "/mnt/d/XNLH/scratch/fresh_data/alpha_os.db",
      "sha256": "401c50b8503f9c512a4f0fc456e4326f64b7a1c77cd7eebc882e2455c7db4a3e",
      "matches_before": true
    },
    {
      "path": "/mnt/d/XNLH/scratch/fresh_data/universe.db",
      "sha256": "1144edec028341a0b01461b72fbadc699af5022f069c759133233482f612966d",
      "matches_before": true
    },
    {
      "path": "/mnt/d/XNLH/scratch/fresh_data/trading_log.db",
      "sha256": "f1b41c216ff692a7230b1834ebe87fa54c4a2d977c36abada43d1db1089558c7",
      "matches_before": true
    }
  ],
  "credential_view": {
    "mechanism": "unshare -Urm; private mount namespace; existing credential paths bind-mount empty view without replacing host files",
    "hidden_paths": [
      "/mnt/d/XNLH/.env"
    ],
    "host_file_contents_read": false,
    "namespace_uid": 0
  },
  "environment": {
    "candidate": "9240897f7e065ca0640cb6c6c1e917f95abd31de",
    "python": {
      "path": "/home/man_shan_ji/xnlh-venv/bin/python",
      "sha256": "e50d468e8b0adfb05733f5b87b3cff34829c4a8c1aea50c865aa8bdfe4bb150f"
    },
    "source_sha256": {
      "quant/universe/config.py": "38c1498685f142d11c1b5ad013a5a07bf7a9e1fffd0d76d998e6d07b8ca555e6",
      "quant/dashboard/app.py": "526a4760ab77699d854c60d825b61ae0d2a98ce20cf559f25947b730895b41ae",
      "quant/hl/feed_watch.py": "b45d8e0e723639ba0373b11e75ab644c7cc4272bda3e81e0d3b05602fd5719e7",
      "quant/hl/signal_auditor.py": "3b70d22623738cd518865a3e9dc789263be1c62ccad55f46f7c42052b81dc28b",
      "quant-go/pkg/ops/db_diag.go": "3d4dbb854cb5af6e6a73edaffb41e1ff6eac8140969eda0f3aff27ab4b818d95",
      "quant/tests/test_nonbacktest_data_boundary.py": "64010fb4bdf205ea799d89a211ce4d5766ebfc7c32a2a5b0ffbef30d5989dea8",
      "quant-go/pkg/ops/db_diag_boundary_test.go": "e719c547e1ec7a89bac0bfee1a4aa56998acf964b89c36015610ced3c0cf58c5",
      "quant/scripts/code_check.py": "4b76a11d6b7018dca86151b17f05723282adbd738d0e560e5251728adef09256"
    },
    "go_version": "go version go1.22.2 linux/amd64",
    "packages": {
      "pytest": "9.0.3",
      "pandas": "2.3.3",
      "duckdb": "1.5.2",
      "flask": "3.1.3",
      "python-dotenv": "1.2.2"
    },
    "quant_rs_spec": "/home/man_shan_ji/xnlh-venv/lib/python3.12/site-packages/quant_rs/__init__.py",
    "quant_rs_files": {
      "/home/man_shan_ji/xnlh-venv/lib/python3.12/site-packages/quant_rs/quant_rs.cpython-312-x86_64-linux-gnu.so": "2e4eb8426592dc7868182b0619246c0396d525e6fd7f22b64a233f86b4513f8b"
    }
  }
}
```

## 实际验证驱动归档

驱动在scratch执行后归档并删除；初轮多了network namespace参数-n，使用独立v1日志文件，其他业务源码相同。输入来自本地源库的mode=ro SQLite backup，接线/后端身份如上。首次接线拒绝了定向测试遗留的空worktree/data目录，经核对确实为空后rmdir再建私有软链，没有删除任何旧库。

```python
from pathlib import Path
import subprocess,os,json,time,datetime,hashlib,sys,re
ROOT=Path('/mnt/d/XNLH');WT=Path('/mnt/d/XNLH-wt/codex-T-FIX-20261020-nonbacktest-boundary');OUT=ROOT/'scratch/nonbacktest-boundary-20261020'
subprocess.run(['mount','--make-rprivate','/'],check=True)
empty=OUT/'empty-credential-file';empty.write_bytes(b'')
targets=[ROOT/'.env',ROOT/'quant/.env',ROOT/'quant/.env.dashboard',Path('/opt/xnlh/.env'),Path('/opt/xnlh/.env.dashboard'),WT/'.env',WT/'quant/.env',WT/'quant/.env.dashboard',WT.parent/'.env']
hidden=[]
for path in targets:
    if path.is_file():
        subprocess.run(['mount','--bind',str(empty),str(path)],check=True)
        assert path.stat().st_size==0
        hidden.append(str(path))
(OUT/'credential-isolation-v2.json').write_text(json.dumps({'mechanism':'unshare -Urm; private mount namespace; existing credential paths bind-mount empty view without replacing host files','hidden_paths':hidden,'host_file_contents_read':False,'namespace_uid':os.getuid()},indent=2)+'\n')
if len(sys.argv)>1 and sys.argv[1]=='skips':
    selected=['quant/tests/test_engine_fixes_20260816.py::test_r6_equity_cleanup_preserves_daily_baseline','quant/tests/test_engine_fixes_20260816.py::test_r8_full_cycle_entry_and_sl_exit_integration','quant/tests/test_engine_fixes_20260816.py::test_r9_eod_force_close','quant/tests/test_system_audit_remaining.py::test_panel_risk_render_clears_old_normal_state_when_data_unavailable','quant/tests/test_system_audit_remaining.py::test_actual_binary_dry_run_ignores_credentials_and_real_ledger_paths']
    cmd=['/home/man_shan_ji/xnlh-venv/bin/python','-m','pytest','-q','-rs','-p','no:cacheprovider',*selected]
    result=subprocess.run(cmd,cwd=WT,text=True,capture_output=True,env={**os.environ,'PYTHON_DOTENV_DISABLED':'1','PYTHONDONTWRITEBYTECODE':'1'})
    text=result.stdout+result.stderr;(OUT/'retained-skips.log').write_text(text)
    (OUT/'retained-skips.json').write_text(json.dumps({'command':cmd,'proc_returncode':result.returncode,'log_sha256':hashlib.sha256(text.encode()).hexdigest(),'note':'Only the six skipped cases queried; full pytest not repeated'},indent=2)+'\n')
    print(text);sys.exit(result.returncode)

if len(sys.argv)>1 and sys.argv[1]=='probe':
    commands=[('namespace-recheck-python',['/home/man_shan_ji/xnlh-venv/bin/python','-m','pytest','-q','-p','no:cacheprovider','quant/tests/test_hl_infra_hardening.py::test_client_validate_url_and_fake_ip','quant/tests/test_hl_signal_auditor.py::test_feed_watcher_fetch_candles_parsing'],WT),('namespace-recheck-go',['go','test','-count=1','./...'],WT/'quant-go')]
    for label,cmd,cwd in commands:
        result=subprocess.run(cmd,cwd=cwd,text=True,capture_output=True,env={**os.environ,'PYTHON_DOTENV_DISABLED':'1','PYTHONDONTWRITEBYTECODE':'1','GOPROXY':'off','GOSUMDB':'off'})
        text=result.stdout+result.stderr;(OUT/(label+'.log')).write_text(text)
        (OUT/(label+'.json')).write_text(json.dumps({'command':cmd,'proc_returncode':result.returncode,'log_sha256':hashlib.sha256(text.encode()).hexdigest(),'network_namespace_isolated':False,'credential_paths_hidden':hidden},indent=2)+'\n')
        print(label,result.returncode,text[-2000:],flush=True)
        if result.returncode:sys.exit(result.returncode)
    sys.exit(0)

sha=subprocess.check_output(['git','-C',str(WT),'rev-parse','HEAD'],text=True).strip()
assert subprocess.check_output(['git','-C',str(WT),'status','--porcelain'],text=True).strip()==''
manifest=json.loads((OUT/'gate-inputs.json').read_text());env=os.environ.copy()
for key in list(env):
    if re.search(r'PRIVATE_KEY|API_KEY|API_SECRET|TOKEN|PASSWORD|DASHBOARD_PASS|MASTER_ADDRESS|ACCOUNT_ADDRESS',key,re.I):env.pop(key,None)
env.update(XNLH_DATA_DIR=manifest['private_data_dir'],PYTHON_DOTENV_DISABLED='1',PYTHONDONTWRITEBYTECODE='1',GOPROXY='off',GOSUMDB='off')
cmd=['/home/man_shan_ji/xnlh-venv/bin/python','quant/scripts/code_check.py','--full'];log=OUT/'full-gate-v2.log';assert not log.exists()
started=datetime.datetime.now(datetime.timezone.utc).isoformat();tick=time.monotonic()
with log.open('w') as output:
    proc=subprocess.Popen(cmd,cwd=WT,env=env,stdout=output,stderr=subprocess.STDOUT,text=True);code=proc.wait()
receipt={'source_sha':sha,'tracked_diff_empty_before':True,'command':cmd,'cwd':str(WT),'started_utc':started,'finished_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'monotonic_seconds':round(time.monotonic()-tick,3),'proc_returncode':code,'log_sha256':hashlib.sha256(log.read_bytes()).hexdigest(),'private_inputs':manifest,'credential_isolation':'credential-isolation-v2.json','source_databases_after':[]}
for item in manifest['inputs']:
    path=Path(item['source']);actual=hashlib.sha256(path.read_bytes()).hexdigest();receipt['source_databases_after'].append({'path':str(path),'sha256':actual,'matches_before':actual==item['source_sha256']})
(OUT/'full-gate-v2.json').write_text(json.dumps(receipt,indent=2)+'\n')
print(log.read_text());print(json.dumps(receipt,indent=2));sys.exit(code)

```

```python
from pathlib import Path
import ast,subprocess,sqlite3,tempfile,os,json,hashlib
WT=Path('/mnt/d/XNLH-wt/codex-T-FIX-20261020-nonbacktest-boundary');OUT=Path('/mnt/d/XNLH/scratch/nonbacktest-boundary-20261020')
tree=ast.parse((WT/'quant/tests/test_nonbacktest_data_boundary.py').read_text())
child=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='CHILD' for t in n.targets))
boot=child[:child.index("if mode in ('missing'")]
body=r"""
import json
from quant.universe.registry import _count_1h_bars
from quant.universe import config
before={str(p):digest(p) for p in base.rglob('*.db')}
try: result={'count':_count_1h_bars('CRWV')}
except sqlite3.Error as error: result={'error':type(error).__name__+': '+str(error)}
expected={'missing':0,'zero':0,'valid':1}
if mode=='corrupt':assert 'error' in result,result
else:assert result['count']==expected[mode],result
assert Path(config._STOCK_PERP_DB_PATH)==selected/'hyperliquid_1h.db'
assert str(base/'quant/data/hyperliquid_1h.db') not in opened,opened
assert {str(p):digest(p) for p in base.rglob('*.db')}==before
print(json.dumps({'case':mode,'result':result,'opened':opened,'all_private_databases_unchanged':True}))
"""
files=subprocess.check_output(['git','-C',str(WT),'ls-files','quant'],text=True).splitlines();results=[]
with tempfile.TemporaryDirectory(dir=OUT,prefix='universe-consumer-') as temp:
 for mode in ('missing','zero','corrupt','valid'):
  base=Path(temp)/mode;base.mkdir()
  for name in files:
   if Path(name).suffix=='.py':
    target=base/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes((WT/name).read_bytes())
  selected=base/'selected';selected.mkdir();legacy=base/'quant/data';legacy.mkdir(exist_ok=True)
  def seed(path,count):
   with sqlite3.connect(path) as conn:
    conn.execute('CREATE TABLE ohlcv_1h(ts TEXT,symbol TEXT)')
    conn.executemany('INSERT INTO ohlcv_1h VALUES (?,?)',[(str(i),'XYZ-CRWV') for i in range(count)])
  seed(legacy/'hyperliquid_1h.db',3)
  path=selected/'hyperliquid_1h.db'
  if mode=='zero':path.touch()
  elif mode=='corrupt':path.write_bytes(b'not sqlite'*200)
  elif mode=='valid':seed(path,1)
  env={'PATH':os.environ['PATH'],'HOME':str(base),'XNLH_DATA_DIR':str(selected),'PYTHON_DOTENV_DISABLED':'1','PYTHONDONTWRITEBYTECODE':'1'}
  p=subprocess.run(['/home/man_shan_ji/xnlh-venv/bin/python','-',str(base),mode],input=boot+'\n'+body,cwd=base,env=env,text=True,capture_output=True,timeout=30)
  results.append({'mode':mode,'proc_returncode':p.returncode,'stdout':p.stdout,'stderr':p.stderr})
  assert p.returncode==0,p.stdout+p.stderr
(OUT/'universe-consumer.json').write_text(json.dumps({'source_sha':'9240897f7e065ca0640cb6c6c1e917f95abd31de','actual_entry':'quant.universe.registry._count_1h_bars','cases':results,'scope':'private synthetic data only; no production or real pool writes'},ensure_ascii=False,indent=2)+'\n')
print(json.dumps(results,ensure_ascii=False,indent=2))

```

## 收尾与统一候选

同一候选纳入此前已完成的告警部署收据32eec64（仅文档），方便一次批准合入；该整合不执行新的生产动作。旧部署文档分支不再单独合入。

本批代码已修、定向/独立审查/最终全量验证完成，待用户批准主干合入。T-OPS-32总项仍未完成，后批Go配置、Rust入口/角色及布局评估照原边界。没有部署本批Python/Go改动，旧ALERT上线与本批未上线分开记录。

私有数据与target复制、三条临时接线和本次脚本在提交前删除；Go产物及原始日志/收据保留主仓scratch供验收。本任务worktree在推送后注销，不清理他人worktree，不删除未获批准的远程分支。
