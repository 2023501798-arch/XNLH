# MON01–03 草稿集中预审

- codex主审，stop02_rs_review限定复核状态IO；候选120958f9ec4aee98cb32f88cd7d369a2dbfd021f，分支agy/T-FIX-20261019-MONITOR-01-03，基线main@bca404a。
- 结论：需要返工，暂不全量门禁/合main/部署。MON01传播、三类时间校验、普通坏JSON保留路径方向成立，MON03异常读取边界与测试隔离未满足工单。

## 独立验证与范围

审阅全部业务/测试差分，未发现阈值、交易或风控改动。定向从候选源码编译执行7个heartbeat测试，全部通过，78 filtered out，1.03秒；使用TELEGRAM_BOT_TOKEN/CHAT_ID空值，主动排除下面有副作用的test_run_heartbeat_propagates_business_failure_as_err，不把它称为已独立通过。

独立私有CLI探针读取候选release实际SHA4364f4e98b595c5509a9223c56c7169ed920cdcc28105055026b1c8cd51ea7d5，与报告产物一致。私有CWD、明确pool_symbols、健康bar/equity/Gate、空token/chat，未读真实凭据或联网。循环链接/悬空链接两场景均退出0、打印OK，并被正常状态覆盖；原始结果见附录。未独立重建release，不把匹配artifact SHA当作独立构建证明。

## R1 / P1：异常路径被exists折叠为首次启动，实际覆盖为健康状态

heartbeat.rs:65–68使用!path.exists()→default。Path::exists会把metadata失败与缺失合并，循环链接(ELOOP)、悬空链接或EACCES不是可信首次启动。候选在健康数据下使用默认状态、尝试每日平安通知，并在save_state的rename处把原异常链接替换成健康JSON。

真实CLI复现：state文件指向自身、或指向不存在的目标，均returncode=0、stdout有OK，state_symlink_after=false、fail_count=0。此处不是假设攻击或风格问题，直接违背工单“异常路径不能静默当正常”。现有坏JSON测试只覆盖普通文件，没有确定性读取失败/链接分支。

最小修复：明确区分目录项不存在、目录项存在但目标异常、metadata/读取错误。可用symlink_metadata/实际read错误分型，仅真正首次NotFound可默认；已有悬空/循环等异常路径必须Err，保持原件/链接身份，连续两次执行均非零且无OK/健康通知，不重建默认文件。正常符号链接是否支持须明确，不能未经说明把合法来源换成另一份文件。不新增路径平台或改行情库布局。

## R2 / P1：新增测试会进入真实dotenv/Telegram路径，缺少自身隔离

heartbeat.rs:test_run_heartbeat_propagates_business_failure_as_err直接在测试进程调用run_heartbeat(3,Some(temp_dir))，只覆盖data_dir，没有阻止load_dotenv扫描/opt/xnlh/.env、当前/上级.env，也没有隔离继承的Telegram变量。健康场景会实际调用send_telegram；一旦运行环境含真实token/chat，就可能外发。候选报告手动CLI探针设空变量，不能替代正式测试本身的安全边界。

最小修复：把此入口验证改为正式CLI子进程，私有CWD/数据，显式token/chat空值，使用本候选cargo构建的二进制并记录身份；不要在并行Rust测试进程里set_var/remove_var或set_current_dir，避免污染其他测试。内部逻辑用假sender。覆盖健康/缺库/陈旧及R1连续两次坏状态，不能只assert内部Result来代替OS数字退出码。已有真实CLI路径不需要新平台。

## R3 / P2：原子写失败的旧状态保留缺正式回归

test_atomic_save_state只验证成功可解析和无tmp，未覆盖工单要求的写入/rename失败。静态普通文件路径目前先写后rename，没有确认提前清空旧文件；不以缺测试声称实现已坏，但本单修改状态持久化，失败路径验收不能缺。

补确定性创建/写入/rename失败场景（私有目录/受控子进程或现有可用注入方式），断言返回Err、旧状态/目标现场保持、无成功输出、临时文件处理符合记录。不要因测试造大型IO抽象或复刻假save实现；若某失败无法可靠注入，如实给出已覆盖/未覆盖和原因，不虚称所有写盘失败已验证。

## 返工顺序

一次处理R1–R3，先用当前候选跑红反例再修。已有MON01/三源时间等测试保持。定向cargo测试、真实CLI、fmt/clippy和受影响契约检查后提交原分支复核；暂不全量。报告补齐测试自身环境、失败分支、候选/产物/数字退出码及原始输出，不以成功常规保存代替故障注入。不合codex分支，不合main，不操作生产。

## 完整复现驱动与原始结果

探针仅在scratch临时运行，全文归档后清理；实际JSON收据保存在scratch/monitor-codex-edge-probes.json。

```python
import pathlib,tempfile,sqlite3,datetime,os,json,subprocess,hashlib
repo=pathlib.Path('/mnt/d/XNLH')
binpath=pathlib.Path('/mnt/d/XNLH-wt/agy-T-FIX-20261019-MONITOR-01-03/quant-rs/target/release/xnlh-ops').resolve()
digest=hashlib.sha256(binpath.read_bytes()).hexdigest()
assert digest=='4364f4e98b595c5509a9223c56c7169ed920cdcc28105055026b1c8cd51ea7d5',digest
results={'binary':str(binpath),'sha256':digest,'cases':{}}
with tempfile.TemporaryDirectory(dir=repo/'scratch',prefix='monitor-edges-') as tmp:
    for case in ('loop','dangling'):
        d=pathlib.Path(tmp)/case;d.mkdir()
        now=datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
        with sqlite3.connect(d/'alpha_os.db') as c:
            c.execute('create table ohlcv_1h(ts text,symbol text)')
            c.execute('insert into ohlcv_1h values (?,?)',(now,'CRWV'))
        with sqlite3.connect(d/'trading_log.db') as c:
            c.execute('create table equity(ts text)');c.execute('insert into equity values (?)',(now,))
            c.execute('create table pool_symbols(symbol text,config text)')
            c.execute('insert into pool_symbols values (?,?)',('CRWV','{"active":true}'))
            c.execute('create table shadow_state(key text,value text)')
            c.execute('insert into shadow_state values (?,?)',('breadth_gate_state',json.dumps({'asof':now})))
        state=d/'real_heartbeat_state.json'
        state.symlink_to(state.name if case=='loop' else 'absent-original-state.json')
        env=os.environ.copy();env['TELEGRAM_BOT_TOKEN']='';env['TELEGRAM_CHAT_ID']='';env['XNLH_DATA_DIR']=str(d)
        p=subprocess.run([str(binpath),'heartbeat','--data-dir',str(d)],cwd=d,env=env,text=True,capture_output=True,timeout=20)
        results['cases'][case]={'returncode':p.returncode,'stdout':p.stdout,'stderr':p.stderr,'state_symlink_after':state.is_symlink(),'state_after':state.read_text() if state.is_file() else None}
path=repo/'scratch/monitor-codex-edge-probes.json';path.write_text(json.dumps(results,ensure_ascii=False,indent=2))
print(path.read_text())
```

```json
{
  "binary": "/mnt/d/XNLH-wt/agy-T-FIX-20261019-MONITOR-01-03/quant-rs/target/release/xnlh-ops",
  "sha256": "4364f4e98b595c5509a9223c56c7169ed920cdcc28105055026b1c8cd51ea7d5",
  "cases": {
    "loop": {
      "returncode": 0,
      "stdout": "[heartbeat] 监控池 (pool_symbols): [\"CRWV\"]\n[WARN] telegram not configured, alert skipped\n[OK] 2026-10-19 10:40:36\n",
      "stderr": "",
      "state_symlink_after": false,
      "state_after": "{\"fail_count\":0,\"last_alert\":0.0,\"last_ok\":1792406436.0,\"last_daily_ping\":null}"
    },
    "dangling": {
      "returncode": 0,
      "stdout": "[heartbeat] 监控池 (pool_symbols): [\"CRWV\"]\n[WARN] telegram not configured, alert skipped\n[OK] 2026-10-19 10:40:37\n",
      "stderr": "",
      "state_symlink_after": false,
      "state_after": "{\"fail_count\":0,\"last_alert\":0.0,\"last_ok\":1792406437.0,\"last_daily_ping\":null}"
    }
  }
}
```
