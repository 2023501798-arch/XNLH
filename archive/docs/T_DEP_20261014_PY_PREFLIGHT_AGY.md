# T-DEP-20261014-PY 预检与执行前清单（agy取证，codex修订）

- **核验人员 / 身份**: `agy`（反重力 2.0 桌面端）
- **核验基准 commit**: `28f405b8528d5f470db1329098c606cdeb0f7510`
- **分支基点**: `origin/main @ 66259b0f3fc0e30b5005f1118843fac37c8ecc25`
- **原取证来源**: `agy/T-DEP-20261014-PY-preflight@4869ec900c5bc7c7457c995963026e873206c2d7`；取证05:12–05:16为历史窗口。
- **修订分支**: `codex/T-DEP-20261014-PY-takeover`；基点最新origin/main66259b0，未覆盖agy原分支。
- **核验时间**: 2026-10-14 05:12–05:16 UTC
- **环境**: WSL (Ubuntu-24.04), Python `/home/man_shan_ji/xnlh-venv/bin/python`
- **原预检操作属性**: **严格只读**（未上传文件、未重启服务、未连接/读取生产数据库、未修改 Gate）

---

## 一、三文件发布包与源码核验

### 1. 发布包与解压层哈希
- 发布包路径: `scratch/closeout-20261014/release.tar.gz`
- GZ SHA256: `ecb6cbd63a376c158318a60fe3f2fc02c3a273ea000d831550434496abb94424` (与 `deployment-manifest.json` 记录一致)
- 解压 TAR SHA256: `9efb9757566b0f15edb662d38b65350c35c0924e165f4fdee1bf83fd4b68db86` (与 `deployment-manifest.json` 记录一致)
- 成员列表: 严格仅包含 3 个目标文件，无任何附加杂质：
  1. `quant/hl/feed_watch.py`
  2. `quant/trading/db.py`
  3. `quant/trading/pool_bridge.py`

### 2. 载荷逐文件字节与 AST 核验
与固定来源 `28f405b8528d5f470db1329098c606cdeb0f7510`（及当前主干 HEAD `66259b0`）比对结果：

| 文件路径 | 载荷 SHA256 | Git `28f405b` 逐字节匹配 | AST 解析 |
|---|---|---|---|
| `quant/hl/feed_watch.py` | `5688ed349fa555d74627494f1ef60b0d77a8dcf68cd232db684f7518e6b894d6` | MATCH (True) | PASS |
| `quant/trading/db.py` | `cc31ed92287aae21575f8fb1140716555927f3723db1ec813b1a32e28d937ede` | MATCH (True) | PASS |
| `quant/trading/pool_bridge.py` | `c94569fbc83253368ccf18d9d0685d3d00548b8e24b1bb1e273d2a6e473da45c` | MATCH (True) | PASS |

`git diff 28f405b..HEAD --` 对上述三文件差异为空。

### 3. 清单与回滚脚本一致性
- `scratch/closeout-20261014/deployment-manifest.json` 预期生产现场 SHA256 与 `scratch/closeout-20261014/rollback.sh` 的 `old` 数组逐项一致：
  - `quant/hl/feed_watch.py`: `d9ebf645935eee9d39be9f90063f97d8e1d92ee28824bae488449e180b1a7dfd`
  - `quant/trading/db.py`: `c59450a7d5bfaf2c6fc0794b58054b57285e09e303a446c135f4f86ca9995776`
  - `quant/trading/pool_bridge.py`: `c720511cf93606b69664e43f21db3e48545432df2839e11d6377ce3fe722518e`
- 候选新 SHA256 与 `rollback.sh` 的 `new` 数组逐项一致：
  - `quant/hl/feed_watch.py`: `5688ed349fa555d74627494f1ef60b0d77a8dcf68cd232db684f7518e6b894d6`
  - `quant/trading/db.py`: `cc31ed92287aae21575f8fb1140716555927f3723db1ec813b1a32e28d937ede`
  - `quant/trading/pool_bridge.py`: `c94569fbc83253368ccf18d9d0685d3d00548b8e24b1bb1e273d2a6e473da45c`
- 回滚脚本逻辑核对：仅在本地存在，未上传至云端；执行时预先检查 `run_daily`，校验备份旧SHA及目标为已知旧/新SHA，不覆盖生产数据库。

---

## 二、生产服务与运行状态只读核验 (2026-10-14 05:12–05:16 UTC)

### 1. 远端源文件现场 SHA256 核验
通过 SSH 连接 `xnlh-aliyun` 直接读取：
- `/opt/xnlh/quant/hl/feed_watch.py`: `d9ebf645935eee9d39be9f90063f97d8e1d92ee28824bae488449e180b1a7dfd` (与预期一致，无漂移)
- `/opt/xnlh/quant/trading/db.py`: `c59450a7d5bfaf2c6fc0794b58054b57285e09e303a446c135f4f86ca9995776` (与预期一致，无漂移)
- `/opt/xnlh/quant/trading/pool_bridge.py`: `c720511cf93606b69664e43f21db3e48545432df2839e11d6377ce3fe722518e` (与预期一致，无漂移)

### 2. 生产服务与进程状态
- `xnlh-real.service`:
  - ActiveState: `active (running)`
  - MainPID: `2349429`
  - NRestarts: `0`
  - ActiveEnterTimestamp: `Tue 2026-10-13 17:23:46 UTC`
- `xnlh-dashboard.service`:
  - ActiveState: `active (running)`
  - MainPID: `2349434`
  - NRestarts: `0`
  - ActiveEnterTimestamp: `Tue 2026-10-13 17:23:46 UTC`
- 行情收集器 `market_collector`:
  - PID: `1755712` （记录启动于Sep22；仅确认取证时点运行）
- `run_daily.py`:
  - 进程核查: 无活动进程，未在执行选股或拉新任务。

### 3. 生产运行 Rust 二进制核验
- `/opt/xnlh/bin/xnlh-real`: `f69dc7859eebb9d7b12ff4b3257c6ddea2b561d6f221fd962679b8ee4c0d65ad`
- `/proc/2349429/exe`: `f69dc7859eebb9d7b12ff4b3257c6ddea2b561d6f221fd962679b8ee4c0d65ad` （运行/proc/exe文件SHA与磁盘一致，不是进程内存哈希）
- `/opt/xnlh/bin/xnlh-ops`: `4b13d19b1592a1b9e57a7350b338512be5695e5ae5083f38d393360e161d3c01`

### 4. 生产日志只读核验 (`/opt/xnlh/data/logs/trading.log`)
- **心跳观察**: 所读日志窗口（04:47:05–05:13:46 UTC，最新心跳 05:13:46 UTC `[Heartbeat] Equity: $785.76 | Margin: $0.00 | Positions: 0 | Exposure: 0.0%`），心跳节拍维持在 31s–34s，该窗口内无 >90s 间隔；不把日志间隔当 equity 账本表审计，不代表全天连续性。
- **整点同步**: 2026-10-14 05:00:02 UTC `[FeedSync] Successfully synced 360 bars to alpha_os.db for ["CRWV", "GME", "HIMS", "SAMSUNG", "SOXL"]`，5 池标的整点行情同步正常。
- **Gate 拦截**: 2026-10-14 05:00:02 UTC `[Gate] Breadth gate CLOSED: breadth gate ON (day: 2026-10-13, b_now: Some(0.2143), drop: Some(-25.7)pp). Skip opening entries.`，日志见门禁拦截新入场，未查询账本/交易所，不据此证明无成交。
- **信号落盘**: 2026-10-14 05:00:02 UTC `[Signal] Persisted 5 signal records to trading_log.db`。
- **异常扫描**: 观察窗口内未见 panic、ERROR 或 `[SL-Guard] Warning`。

### 5. 看板只读接口核验 (Port 5002)
- 未认证访问 `/api/overview` 与 `/experiments` 均直接返回 `HTTP/1.1 401 UNAUTHORIZED`，fail-closed 机制有效在位。
- 未读取或触碰生产 `.env` 凭据。

---

## 三、待审阅执行前命令清单与失败停止条件 (未执行，纯文本审阅)

> [!IMPORTANT]
> 以下命令清单仅供用户与验收方逐条文本审阅，**尚未获得执行授权，严禁执行任何生产写入**。

### Step 0: 执行前只读前置断言
```bash
set -euo pipefail
cd /mnt/d/XNLH
ssh xnlh-aliyun 'bash -s' > scratch/closeout-20261014/supplement-baseline.json << 'EOF'
set -euo pipefail
# 1. 确认无选股/拉新任务
if pgrep -af '[r]un_daily.py' >/dev/null; then
    echo "STOP: run_daily is running." >&2
    exit 1
fi
# 2. 确认现场三源文件 SHA256 零漂移
test "$(sha256sum /opt/xnlh/quant/hl/feed_watch.py | cut -d' ' -f1)" = "d9ebf645935eee9d39be9f90063f97d8e1d92ee28824bae488449e180b1a7dfd"
test "$(sha256sum /opt/xnlh/quant/trading/db.py | cut -d' ' -f1)" = "c59450a7d5bfaf2c6fc0794b58054b57285e09e303a446c135f4f86ca9995776"
test "$(sha256sum /opt/xnlh/quant/trading/pool_bridge.py | cut -d' ' -f1)" = "c720511cf93606b69664e43f21db3e48545432df2839e11d6377ce3fe722518e"
# 3. 记录当前服务 PID
python3 -B - <<'PY'
import hashlib,json,subprocess
from pathlib import Path
fields=['ActiveState','MainPID','NRestarts','ExecMainStartTimestamp']
services={}
for unit in ['xnlh-real','xnlh-dashboard','xnlh-market-collector']:
    text=subprocess.check_output(['systemctl','show',unit,'--property='+','.join(fields)],text=True)
    values=dict(line.split('=',1) for line in text.splitlines() if '=' in line)
    assert all(field in values for field in fields), (unit,'missing fields')
    assert values['ActiveState']=='active' and int(values['MainPID'])>0, (unit,values)
    services[unit]=values
running=hashlib.sha256(Path('/proc/'+services['xnlh-real']['MainPID']+'/exe').read_bytes()).hexdigest()
disk=hashlib.sha256(Path('/opt/xnlh/bin/xnlh-real').read_bytes()).hexdigest()
assert running==disk, 'running binary differs from disk'
from datetime import datetime,timezone
print(json.dumps({'utc':datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S'),'services':services,'real_sha256':running}))
PY
EOF
```
- **失败停止条件**: `run_daily` 处于运行态，或现场任一源文件 SHA 漂移，或服务非 active，立即退出并不执行任何后续动作。

### Step 1: 暂存传输与两层哈希复核
```bash
set -euo pipefail
cd /mnt/d/XNLH
# 从本地 WSL 上传暂存包与清单
ssh xnlh-aliyun 'test ! -e /tmp/xnlh-closeout-20261014 && mkdir -m 700 /tmp/xnlh-closeout-20261014'
scp -O -C scratch/closeout-20261014/release.tar.gz xnlh-aliyun:/tmp/xnlh-closeout-20261014/
scp -O -C scratch/closeout-20261014/deployment-manifest.json scratch/closeout-20261014/supplement-baseline.json xnlh-aliyun:/tmp/xnlh-closeout-20261014/

# 远端核验压缩层与解压层哈希
ssh xnlh-aliyun 'bash -s' << 'EOF'
set -euo pipefail
cd /tmp/xnlh-closeout-20261014
test "$(sha256sum release.tar.gz | cut -d' ' -f1)" = "ecb6cbd63a376c158318a60fe3f2fc02c3a273ea000d831550434496abb94424"
test "$(gzip -dc release.tar.gz | sha256sum | cut -d' ' -f1)" = "9efb9757566b0f15edb662d38b65350c35c0924e165f4fdee1bf83fd4b68db86"
python3 -B - <<'PY'
import ast,gzip,hashlib,io,json,tarfile
from pathlib import Path
stage=Path.cwd()
manifest=json.loads((stage/'deployment-manifest.json').read_text())
names=['quant/hl/feed_watch.py','quant/trading/db.py','quant/trading/pool_bridge.py']
assert manifest['source_commit']=='28f405b8528d5f470db1329098c606cdeb0f7510'
assert [item['path'] for item in manifest['files']]==names
pending=[]
with tarfile.open(fileobj=io.BytesIO(gzip.decompress((stage/'release.tar.gz').read_bytes())),mode='r:') as archive:
    assert archive.getnames()==names, 'unexpected archive members'
    for item in manifest['files']:
        member=archive.getmember(item['path'])
        assert member.isfile() and not member.issym() and not member.islnk()
        raw=archive.extractfile(member).read()
        assert hashlib.sha256(raw).hexdigest()==item['sha256'], item['path']
        ast.parse(raw,filename=item['path'])
        pending.append((item['path'],raw))
for name,raw in pending:
    path=stage/name
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(raw)
PY
test "$(sha256sum quant/hl/feed_watch.py | cut -d' ' -f1)" = "5688ed349fa555d74627494f1ef60b0d77a8dcf68cd232db684f7518e6b894d6"
test "$(sha256sum quant/trading/db.py | cut -d' ' -f1)" = "cc31ed92287aae21575f8fb1140716555927f3723db1ec813b1a32e28d937ede"
test "$(sha256sum quant/trading/pool_bridge.py | cut -d' ' -f1)" = "c94569fbc83253368ccf18d9d0685d3d00548b8e24b1bb1e273d2a6e473da45c"
EOF
```
- **失败停止条件**: 上传失败、GZ/TAR 任一层哈希不符、成员不是严格三普通文件、载荷哈希不符或 AST 解析失败，立即退出，不进入备份与替换。

### Step 2: 现场原件与清单备份
```bash
ssh xnlh-aliyun 'bash -s' << 'EOF'
set -euo pipefail
backup_dir=/opt/xnlh/backup/T-CLOSE-20261014-python
test ! -e "$backup_dir"
test ! -L "$backup_dir"
sudo -n mkdir -p "$backup_dir/quant/hl" "$backup_dir/quant/trading"
sudo -n cp -p /opt/xnlh/quant/hl/feed_watch.py "$backup_dir/quant/hl/"
sudo -n cp -p /opt/xnlh/quant/trading/db.py "$backup_dir/quant/trading/"
sudo -n cp -p /opt/xnlh/quant/trading/pool_bridge.py "$backup_dir/quant/trading/"
sudo -n cp -p /tmp/xnlh-closeout-20261014/deployment-manifest.json /tmp/xnlh-closeout-20261014/supplement-baseline.json "$backup_dir/"

# 复核备份件 SHA
test "$(sha256sum "$backup_dir/quant/hl/feed_watch.py" | cut -d' ' -f1)" = "d9ebf645935eee9d39be9f90063f97d8e1d92ee28824bae488449e180b1a7dfd"
test "$(sha256sum "$backup_dir/quant/trading/db.py" | cut -d' ' -f1)" = "c59450a7d5bfaf2c6fc0794b58054b57285e09e303a446c135f4f86ca9995776"
test "$(sha256sum "$backup_dir/quant/trading/pool_bridge.py" | cut -d' ' -f1)" = "c720511cf93606b69664e43f21db3e48545432df2839e11d6377ce3fe722518e"
EOF
```
- **失败停止条件**: 备份目录创建失败、复制失败或备份原件 SHA 校验不符，停止并留存现场，禁止替换。

### Step 3: 同目录暂存与逐文件原子替换
```bash
ssh xnlh-aliyun 'bash -s' << 'EOF'
set -euo pipefail
if pgrep -af '[r]un_daily.py' >/dev/null; then exit 1; fi
python3 -B - <<'PY'
import hashlib,json,subprocess
from pathlib import Path
fields=['ActiveState','MainPID','NRestarts','ExecMainStartTimestamp']
services={}
for unit in ['xnlh-real','xnlh-dashboard','xnlh-market-collector']:
    text=subprocess.check_output(['systemctl','show',unit,'--property='+','.join(fields)],text=True)
    values=dict(line.split('=',1) for line in text.splitlines() if '=' in line)
    assert all(field in values for field in fields), (unit,'missing fields')
    assert values['ActiveState']=='active' and int(values['MainPID'])>0, (unit,values)
    services[unit]=values
running=hashlib.sha256(Path('/proc/'+services['xnlh-real']['MainPID']+'/exe').read_bytes()).hexdigest()
disk=hashlib.sha256(Path('/opt/xnlh/bin/xnlh-real').read_bytes()).hexdigest()
assert running==disk, 'running binary differs from disk'
baseline=json.loads(Path('/tmp/xnlh-closeout-20261014/supplement-baseline.json').read_text())
assert services==baseline['services'] and running==baseline['real_sha256'], 'pre-replacement baseline drift'
manifest=json.loads(Path('/tmp/xnlh-closeout-20261014/deployment-manifest.json').read_text())
for item in manifest['files']:
    original=Path('/opt/xnlh')/item['path']
    backup=Path('/opt/xnlh/backup/T-CLOSE-20261014-python')/item['path']
    assert original.is_file() and not original.is_symlink()
    assert hashlib.sha256(original.read_bytes()).hexdigest()==item['expected_production_sha256']
    assert hashlib.sha256(backup.read_bytes()).hexdigest()==item['expected_production_sha256']
PY
stage=/tmp/xnlh-closeout-20261014
paths=(quant/hl/feed_watch.py quant/trading/db.py quant/trading/pool_bridge.py)
new_shas=(5688ed349fa555d74627494f1ef60b0d77a8dcf68cd232db684f7518e6b894d6 cc31ed92287aae21575f8fb1140716555927f3723db1ec813b1a32e28d937ede c94569fbc83253368ccf18d9d0685d3d00548b8e24b1bb1e273d2a6e473da45c)

for name in "${paths[@]}"; do
    tmp="/opt/xnlh/${name}.stage-T-CLOSE-20261014"
    test ! -e "$tmp"
    test ! -L "$tmp"
done
# 三个暂存都通过校验后才开始逐文件替换；跨文件不是原子事务。
for i in "${!paths[@]}"; do
    tmp="/opt/xnlh/${paths[$i]}.stage-T-CLOSE-20261014"
    sudo -n install -m 644 "$stage/${paths[$i]}" "$tmp"
    test "$(sha256sum "$tmp" | cut -d' ' -f1)" = "${new_shas[$i]}"
done
if pgrep -af '[r]un_daily.py' >/dev/null; then exit 1; fi
for i in "${!paths[@]}"; do
    dest="/opt/xnlh/${paths[$i]}"
    sudo -n mv -T "${dest}.stage-T-CLOSE-20261014" "$dest"
    test "$(sha256sum "$dest" | cut -d' ' -f1)" = "${new_shas[$i]}"
done
EOF
```
- **失败停止条件**: 任意一个文件暂存安装或 `mv -T` 原子替换返回非 0，或新文件哈希校验失败，立即停止，**严禁自动回滚**，保留所有现场证据供人工判定。

### Step 4: 仅重启 xnlh-dashboard 服务
```bash
ssh xnlh-aliyun 'bash -s' << 'EOF'
set -euo pipefail
sudo -n systemctl restart xnlh-dashboard
systemctl is-active xnlh-dashboard
EOF
```
- **失败停止条件**: dashboard 重启失败或状态非 active，停止并报告；**严禁重启 `xnlh-real`，严禁重启 `market_collector`**。

### Step 5: 部署后只读校验，成功后单独清理暂存
```bash
set -euo pipefail
cd /mnt/d/XNLH
ssh xnlh-aliyun 'bash -s' > scratch/closeout-20261014/supplement-post.json << 'EOF'
set -euo pipefail
# 1. 确认新源码 SHA 与 AST
test "$(sha256sum /opt/xnlh/quant/hl/feed_watch.py | cut -d' ' -f1)" = "5688ed349fa555d74627494f1ef60b0d77a8dcf68cd232db684f7518e6b894d6"
test "$(sha256sum /opt/xnlh/quant/trading/db.py | cut -d' ' -f1)" = "cc31ed92287aae21575f8fb1140716555927f3723db1ec813b1a32e28d937ede"
test "$(sha256sum /opt/xnlh/quant/trading/pool_bridge.py | cut -d' ' -f1)" = "c94569fbc83253368ccf18d9d0685d3d00548b8e24b1bb1e273d2a6e473da45c"
python3 -B - /opt/xnlh/quant/hl/feed_watch.py /opt/xnlh/quant/trading/db.py /opt/xnlh/quant/trading/pool_bridge.py <<'PY'
import ast,sys
from pathlib import Path
for filename in sys.argv[1:]:
    ast.parse(Path(filename).read_bytes(),filename=filename)
PY

# 2. 三服务/运行SHA相对当次基线断言及限定日志检查
python3 -B - <<'PY'
import hashlib,json,subprocess
from pathlib import Path
fields=['ActiveState','MainPID','NRestarts','ExecMainStartTimestamp']
services={}
for unit in ['xnlh-real','xnlh-dashboard','xnlh-market-collector']:
    text=subprocess.check_output(['systemctl','show',unit,'--property='+','.join(fields)],text=True)
    values=dict(line.split('=',1) for line in text.splitlines() if '=' in line)
    assert all(field in values for field in fields), (unit,'missing fields')
    assert values['ActiveState']=='active' and int(values['MainPID'])>0, (unit,values)
    services[unit]=values
running=hashlib.sha256(Path('/proc/'+services['xnlh-real']['MainPID']+'/exe').read_bytes()).hexdigest()
disk=hashlib.sha256(Path('/opt/xnlh/bin/xnlh-real').read_bytes()).hexdigest()
assert running==disk, 'running binary differs from disk'
from datetime import datetime,timezone
import re
baseline=json.loads(Path('/tmp/xnlh-closeout-20261014/supplement-baseline.json').read_text())
for unit in ['xnlh-real','xnlh-market-collector']:
    assert services[unit]==baseline['services'][unit], (unit,'unexpected restart/state change')
assert running==baseline['real_sha256'], 'real binary changed'
assert services['xnlh-dashboard']['ExecMainStartTimestamp']!=baseline['services']['xnlh-dashboard']['ExecMainStartTimestamp'], 'dashboard restart not evidenced'
lines=subprocess.check_output(['tail','-150','/opt/xnlh/data/logs/trading.log'],text=True).splitlines()
dated=[line for line in lines if re.match(r'\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}',line)]
recent=[line for line in dated if line[:19]>=baseline['utc']]
assert not any(key in line for line in recent for key in ['panic','ERROR','[SL-Guard] Warning']), 'new error; retain staging'
beats=[datetime.strptime(line[:19],'%Y-%m-%d %H:%M:%S').replace(tzinfo=timezone.utc) for line in dated if '[Heartbeat]' in line]
assert beats and 0<=(datetime.now(timezone.utc)-max(beats)).total_seconds()<=90, 'heartbeat not fresh'
print(json.dumps({'utc':datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S'),'services':services,'real_sha256':running,'logs_after_baseline':recent,'database_access':False}))
PY

# 3. 确认未认证访问 5002 端口仍为 401
test "$(curl --max-time 5 -sS -o /dev/null -w "%{http_code}" http://127.0.0.1:5002/api/overview)" = "401"

EOF
# 只在上述SSH/Python/HTTP全部成功，且本地post收据已保存后清理任务暂存。
ssh xnlh-aliyun 'test "$(realpath /tmp/xnlh-closeout-20261014)" = /tmp/xnlh-closeout-20261014 && rm -rf -- /tmp/xnlh-closeout-20261014'
```
- **失败停止条件**: 新文件 SHA 不符、AST 解析异常、任一服务非 active/PID 无效、real/collector 基线漂移、dashboard 重启未证实、新日志异常、心跳不新鲜或接口非 401，记录异常停止，报告验收方。

### Step 6: 经授权的回滚入口 (仅在单独获批后执行)
```bash
# 回滚脚本仅在本地，禁止上传常驻；须获单独授权后经 SSH stdin 执行
ssh xnlh-aliyun 'bash -s' < scratch/closeout-20261014/rollback.sh
```
- **回滚范围**: 恢复 `/opt/xnlh/backup/T-CLOSE-20261014-python` 中的 3 个旧源文件并重启 dashboard；**绝对不覆盖生产数据库**。

---

## 四、执行前阻塞项与观察边界（历史准备状态，实际部署见第六、七节）

### 1. 技术与执行阻塞项（Blockers）
- **授权阻塞**: 生产写入、上传、备份与 dashboard 重启尚未获得用户在当次会话对具体动作的明确授权（“执行”）。根据 `AGENTS.md` §3 Ask First 2/3，未经用户明确授权，严禁任何生产写操作。
- **main 合入阻塞**: 本分支为独立交付分支，未经用户对合入的单独批准，严禁自审或合入 `main`。

### 2. 观察与证据边界（非部署技术阻塞）
- **生产数据库读取边界**: 本轮只读核验未获授权读取生产数据库或拉取新副本；金融基线沿用 2026-10-13 17:24:28 副本记录（`peak_equity=805.651642`、`capital=785.76031`、0 仓），不冒称本次重新读取生产库。
- **Gate 状态观察边界**: 05:12–05:16 UTC 历史取证时 Gate 为 CLOSED (b_now=0.2143)，该窗口内未见自然恢复，日志见拦截新入场，未查账本/交易所；不手动开门，不为验收试单。

### codex修订后的执行边界

- 每段均须在上一段退出0后继续；本轮没有执行生产命令。Step0服务逐项active且PID有效、运行/磁盘SHA一致才生成本地当次基线；Step3再次核对服务/旧源码/备份/无run_daily，不用历史固定PID。
- Step1除原包和manifest外，仅额外暂存当次非敏感服务基线JSON；校验gzip及tar两层SHA，严格三普通成员，先只读AST后写暂存源码。Step2旧备份目录存在即停，保留三源码原件、manifest与服务基线共五项逻辑资产，不覆盖旧回滚资产。
- Step3所有同目录暂存文件先全部校验，再逐个mv；已有临时目标即停。部分失败留证，不自动回滚；跨文件不是原子事务，不宣称已给选股与发布建立互斥锁。
- Step5三服务均active；real/collector的PID、启动时刻、NRestarts与当次基线相同；运行real SHA不变；dashboard有本次重启证据，限定日志无新异常且心跳新鲜、401通过后才清暂存。只读AST使用python3 -B和ast.parse，不import业务、不产生pyc；不存在未经验证的.venv路径依赖。
- 日志只证明限定观察，金融信息仍沿用历史副本；不连接生产数据库、不改Gate/参数、订单、cron/unit、凭据，不重启Rust或collector。备份/暂存/替换/仅dashboard重启及清理仍须具体批准，回滚须另获批准。

用户明确“你接替他”，codex登记2026-10-14 06:58:05 UTC；本轮仅修清单，隔离验证结果见第五节。未连生产、未合主干、未执行本清单。

## 五、codex 接手验证与交付

- **收工时点**: 2026-10-14 07:09:25 UTC；分支 `codex/T-DEP-20261014-PY-takeover`，业务源码未修改，未连接生产、未合入 main、未执行发布或回滚。
- **验证时点**: 2026-10-14 07:07:51 UTC。直接提取本文件的七段 Bash 命令，全部 `bash -n` 通过；嵌入 Python 语法检查通过。使用私有目录与模拟 systemctl/进程/日志运行真实清单片段，没有网络请求，不接触原库。
- **正常与反向检查**: 25 项预期全部满足，明细如下。服务/日志断言验证使用模拟状态，不能替代批准后的生产验收；传输、sudo 备份/替换、重启、HTTP 与回滚未真实执行。

| 检查组 | 用例数 | 结果与边界 |
|---|---:|---|
| 执行前服务与源文件 | 7 | 全部 active 放行；三个服务分别 inactive、active/PID=0、源文件漂移、run_daily 在运行均退出非 0 |
| 发布后服务与日志 | 10 | 正常状态放行；real/collector 重启、三个服务 inactive、运行 SHA 变化、新 ERROR、陈旧心跳、dashboard 无重启证据均退出非 0 |
| 发布包 | 6 | 正常包通过；gzip 错、TAR 预期错、多成员、软链成员、载荷 SHA 错均拒绝且不写暂存源码。后三项直接调用同一成员校验片段，独立于固定包哈希验证边界 |
| 只读 AST | 2 | 正常源码通过，坏语法非 0；两个场景前后文件列表与哈希不变，无 pyc |

- **来源一致性**: 三份载荷分别与固定 commit `28f405b8528d5f470db1329098c606cdeb0f7510`、本分支工作树逐字节相同，三个 SHA 与清单一致；gzip 保持 `ecb6cbd6…`，未重新打包。
- **验证收据**: 本地 `scratch/closeout-20261014/takeover-validation.json`；临时验证脚本与私有模拟目录随用随清。按文档级验证不运行全量门禁。
- **交接状态（07:09:25 UTC 历史时点）**: 三项返工已完成，本清单替代 `4869ec9` 对应七段执行命令。生产旧三源码仍只具历史取证，部署时须先重新执行 Step 0；现阶段为本地验证完成、等待主干合入及生产写入分别批准，不能登记为已补发布。

---

## 六、agy 获用户明确授权后的补发布执行与验收记录

- **执行人员 / 分支**: `agy`；分支 `agy/T-DEP-20261014-PY-execute`（基点 `origin/main @ 66259b0f3fc0e30b5005f1118843fac37c8ecc25`）。
- **授权来源 / 登记时点**: agy 报告用户对报备清单明确回复“执行”，其登记时点为 2026-10-14 07:23 UTC；用户在本会话亦确认已让 agy 执行。不将登记时点冒称消息的独立 UTC 时间戳。
- **完成时点**: 2026-10-14 07:27:04 UTC。

### 1. 分段执行记录（每段退出码均严格为 0）
1. **Step 0 前置只读取证 (07:22:59 UTC)**:
   - 确认无 `run_daily` 进程；
   - 现场三源文件 SHA256 零漂移（与 expected prior 逐项一致）；
   - 三服务均处于 active 态，MainPID > 0，NRestarts 均为 0；
   - 运行中的 Rust /proc/PID/exe 文件与磁盘 `/opt/xnlh/bin/xnlh-real` SHA256 一致（`f69dc785…`）；
   - 生成本地基线收据 `scratch/closeout-20261014/supplement-baseline.json` 并向用户报备具体动作。
2. **Step 1 暂存上传与两层哈希复核 (07:24:53 UTC)**:
   - GZ SHA256 `ecb6cbd63a376c158318a60fe3f2fc02c3a273ea000d831550434496abb94424` 校验通过；
   - TAR SHA256 `9efb9757566b0f15edb662d38b65350c35c0924e165f4fdee1bf83fd4b68db86` 校验通过；
   - 严格仅包含 3 个普通文件成员，无软链/硬链；载荷 SHA256 逐项匹配；
   - 只读 AST 解析 3/3 全部通过，成功写入远端 `/tmp/xnlh-closeout-20261014/`。
3. **Step 2 现场原件与清单备份 (07:25:17 UTC)**:
   - 备份目录 `/opt/xnlh/backup/T-CLOSE-20261014-python` 成功创建；
   - 现场 3 份原源文件、`deployment-manifest.json` 与 `supplement-baseline.json` 备份到位；
   - 备份原件 SHA 逐项复核通过（feed_watch: `d9ebf645…`，db: `c59450a7…`，pool_bridge: `c720511c…`）。
4. **Step 3 同目录暂存与逐文件原子替换 (07:25:46 UTC)**:
   - 再次校验三服务状态与基线无漂移、现场原件与备份 SHA 无漂移、无 `run_daily` 正在执行；
   - 同目录下安装 `.stage-T-CLOSE-20261014` 暂存文件，校验新 SHA 通过；
   - `mv -T` 原子替换三个文件，替换后目标文件新 SHA256 逐项复核通过。
5. **Step 4 仅重启 dashboard 服务 (07:26:22 UTC)**:
   - 执行 `sudo -n systemctl restart xnlh-dashboard`，确认 `active`；
   - **绝对未触碰或重启 `xnlh-real` 与 `xnlh-market-collector`**。
6. **Step 5 部署后只读校验与暂存清理 (07:27:04 UTC)**:
   - 新源文件 SHA256 逐项匹配（feed_watch: `5688ed34…`，db: `cc31ed92…`，pool_bridge: `c94569fbc8…`）；
   - 只读 AST 重新解析 3/3 通过；
   - `xnlh-real` (PID `2349429`) 与 `xnlh-market-collector` (PID `1755712`) PID、启动时间与 NRestarts 保持不变；运行 Rust 二进制 SHA 保持 `f69dc785…`；
   - `xnlh-dashboard` 重启被证实（新 MainPID `2358253`，启动时间 `Wed 2026-10-14 07:26:15 UTC`）；
   - 心跳日志（07:23:04–07:26:49 UTC）新鲜正常落盘，无 panic、ERROR 或 SL-Guard Warning；
   - 5002 端口未认证请求返回 `401 UNAUTHORIZED`（fail-closed）；
   - 校验成功后仅清理云端 `/tmp/xnlh-closeout-20261014` 暂存目录，保留 `/opt/xnlh/backup/` 资产；
   - 本地成功保存部署后收据 `scratch/closeout-20261014/supplement-post.json`。

### 2. 生产前后关键指标比对

| 检查项 | 部署前现场基线 (07:22:59 UTC) | 部署后现场状态 (07:27:04 UTC) | 状态 |
|---|---|---|---|
| `feed_watch.py` SHA256 | `d9ebf645935eee9d39be9f90063f97d8e1d92ee28824bae488449e180b1a7dfd` | `5688ed349fa555d74627494f1ef60b0d77a8dcf68cd232db684f7518e6b894d6` | MATCH 新源码 |
| `db.py` SHA256 | `c59450a7d5bfaf2c6fc0794b58054b57285e09e303a446c135f4f86ca9995776` | `cc31ed92287aae21575f8fb1140716555927f3723db1ec813b1a32e28d937ede` | MATCH 新源码 |
| `pool_bridge.py` SHA256 | `c720511cf93606b69664e43f21db3e48545432df2839e11d6377ce3fe722518e` | `c94569fbc83253368ccf18d9d0685d3d00548b8e24b1bb1e273d2a6e473da45c` | MATCH 新源码 |
| `xnlh-real` PID / 启动 | `2349429` / `Tue 2026-10-13 17:23:46 UTC` | `2349429` / `Tue 2026-10-13 17:23:46 UTC` | 保持不变 (NRestarts=0) |
| `xnlh-market-collector` PID | `1755712` / `Tue 2026-09-22 06:13:47 UTC` | `1755712` / `Tue 2026-09-22 06:13:47 UTC` | 保持不变 (NRestarts=0) |
| `xnlh-dashboard` PID | `2349434` / `Tue 2026-10-13 17:23:46 UTC` | `2358253` / `Wed 2026-10-14 07:26:15 UTC` | 证实重启并 active |
| 运行 Rust 二进制 SHA256 | `f69dc7859eebb9d7b12ff4b3257c6ddea2b561d6f221fd962679b8ee4c0d65ad` | `f69dc7859eebb9d7b12ff4b3257c6ddea2b561d6f221fd962679b8ee4c0d65ad` | 保持一致 |
| 端口 5002 未认证 | `401 UNAUTHORIZED` | `401 UNAUTHORIZED` | fail-closed 有效 |
| 生产数据库访问 | 无 | 无 (`database_access: false`) | 未连接/未查生产库 |

### 3. 未做与边界声明
- 未连接或读取生产数据库，金融字段沿用 2026-10-13 17:24:28 副本记录；
- 未修改 Gate 状态，未手动开门或下单；
- 未修改任何业务代码与策略风控阈值；
- 本分支未自行合入 `main`，交由 codex 独立验收。


## 七、codex 独立验收（2026-10-14 08:34:34 UTC）

- **验收对象 / 分支**: `agy/T-DEP-20261014-PY-execute@739c5c11b0274a3715366b246f54305c56948c6d`。本候选基于最新远程主干 `66259b0f3fc0e30b5005f1118843fac37c8ecc25` 建立 `codex/T-DEP-20261014-PY-acceptance-final`，引用并保留 agy 原登记，修正证据措辞与当前状态；agy 原分支保留。
- **结论**: 三文件补发布本体验收通过，文档及状态候选待用户批准合入 main。验收没有重新执行发布、回滚或重启，也未读生产数据库、凭据、改变 Gate 或发订单。
- **取证方法**: WSL 经 SSH stdin 执行标准库 `python3 -B`；读取目标三源码并 `ast.parse`/SHA256，与固定 Git 源 `28f405b8528d5f470db1329098c606cdeb0f7510` 比对。读取三件旧备份 SHA 和两个备份 JSON；逐单元 `systemctl show` 采集 ActiveState/MainPID/NRestarts/ExecMainStartTimestamp，`ps` 交叉确认。读取 `/proc/PID/exe` 与磁盘 Rust SHA，未检查“进程内存哈希”。未上传脚本，不 import 业务。
- **源文件与回滚资产**: 三目标新 SHA、AST、普通文件属性均符合清单，无同目录 `.stage-T-CLOSE-20261014` 残留；三旧原件 SHA 符合 expected prior。备份 manifest 与本地 manifest 内容一致，备份服务基线与 agy 的 Step 0 本地收据一致；共五项逻辑资产。远端任务 `/tmp` 暂存不存在。现有本地包的 gzip/TAR 两层 SHA、严格三普通成员再次匹配。
- **服务与二进制**: real PID 2349429、collector PID 1755712 的状态、启动时间、NRestarts 与部署前及 agy 部署后收据一致；dashboard PID 2358253 / 启动 2026-10-14 07:26:15 UTC / active / NRestarts=0，与 agy 部署后收据一致。Rust 运行文件与磁盘 SHA 保持 `f69dc7859eebb9d7b12ff4b3257c6ddea2b561d6f221fd962679b8ee4c0d65ad`。
- **运行日志**: 读取 trading.log 最后 1200 行，按行首 UTC 筛选 >= Step 0 的 07:22:59；时间排序去重 heartbeat 后计算相邻差值。实际窗口 **07:23:04–08:34:11 UTC**，134 个心跳，最大间隔 **34s**，>90s 为 **0**；最后心跳为 $785.76 / 0 仓。该日志窗口未见 panic/ERROR/SL-Guard Warning；这是日志观察，不是 equity 表审计或采集器数据完整性证明，不外推全天。
- **行情与门禁**: 08:00:02 UTC 已同步 360 bars，目标 CRWV/GME/HIMS/SAMSUNG/SOXL；同周期 Gate 仍 CLOSED/ON，日志 day=2026-10-14、B=0.2143、drop=-12.9pp。仅核查日志，未核查门禁表、当前交易账本或交易所；自然恢复后的首笔开仓及 SL 仍未实际验收。
- **接口**: 当前面板端口 5002 的未认证 `/api/overview` 请求退出 0 且 HTTP 401；未读取认证凭据或访问认证后业务 API。
- **生效边界**: 已证明磁盘三源码到位及 dashboard 新进程；real/collector 保持原进程。未强制触发 run_daily 或 429，文件更新不等于既有 Python 进程中的模块已热重载；相关后续任务按正常调度加载，退避效果等待真实事件。
- **证据与验证范围**: 本地 `scratch/closeout-20261014/supplement-independent-live.json` 与 `supplement-independent-acceptance.json` 保存原始只读结果和逐项断言；已有 baseline/post 收据保留。文件清单、相对链接、围栏及 git diff --check 按文档级验证；不重复全量门禁。临时取证脚本随用随清。

登记 2026-10-14 08:38:13 UTC；本候选未合入主干。金融基线仍是 2026-10-13 17:24:28 UTC 历史副本，不能用新日志或源文件验收冒称资金字段已重新核对。
