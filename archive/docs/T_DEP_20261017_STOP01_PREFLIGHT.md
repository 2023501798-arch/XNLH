# T-DEP-20261017-SL01: STOP-01 生产发布预检方案（只准备、不部署）

- **任务编号**：`T-DEP-20261017-SL01`
- **执行角色**：`agy`
- **编制时刻**：`2026-10-17 03:50:00 UTC`
- **代码基线**：`origin/main @ e23f5db941f0fa6e4de6dac6868b72073b4bc342`
- **当前状态**：`preflight_ready_for_review`（发布准备已就绪，未合 main，未连接生产数据库，未执行生产写入）

---

## 1. 来源与发布产物规范

### 1.1 源码基线与工作树状态
- **基线 Commit SHA**：`e23f5db941f0fa6e4de6dac6868b72073b4bc342`
- **源码工作树状态**：干净（`git status` 无未跟踪文件、无本地修改，完全同源）。
- **已复用门禁证据**：`code_check.py --full` 全量门禁 13/13 PASS（耗时 292.66s，`REAL_EXIT_CODE=0`，TESTS 403 passed / 6 skipped），原始证据已落盘至 `scratch/code_check_full_combined.log`（SHA256: `d9164ef0fd1216724a3d628b1b60dede4906d4cc709af4a691a8646efa8254ad`）。

### 1.2 本地构建发布物详情
- **构建工具链**：
  - `rustc 1.99.0 (b940084d7 2026-09-28)`
  - `cargo 1.99.0 (5f94df478 2026-08-27)`
- **构建命令**：
  ```bash
  cd quant-rs && cargo build --release --bin xnlh-real
  ```
- **发布产物路径**：`quant-rs/target/release/xnlh-real`
- **产物文件大小**：`7,881,848` 字节
- **产物 SHA256**：
  ```text
  123815cb76a20126b730185dab7e93a447f76dc695d86216cb0c704656ebde06
  ```
- **运行依赖（ldd 动态链接分析）**：
  ```text
  linux-vdso.so.1
  libssl.so.3 => /lib/x86_64-linux-gnu/libssl.so.3
  libcrypto.so.3 => /lib/x86_64-linux-gnu/libcrypto.so.3
  libgcc_s.so.1 => /lib/x86_64-linux-gnu/libgcc_s.so.1
  libm.so.6 => /lib/x86_64-linux-gnu/libm.so.6
  libc.so.6 => /lib/x86_64-linux-gnu/libc.so.6
  /lib64/ld-linux-x86-64.so.2
  ```
- **发布最小性保证**：仅发布二进制文件 `xnlh-real`；不顺带更新 `xnlh-ops`、Go 面板或任何 Python 脚本。严禁在本地启动连接真实账户的交易引擎。

---

## 2. 生产环境只读取证现状

取证时刻：`2026-10-17 03:49:00 UTC`，通过 WSL 侧 `ssh xnlh-aliyun` 严格执行只读查询（无 sudo、无写入、未读取生产数据库与凭据）：

### 2.1 现役服务与进程状态
- **服务状态**：`active (running)`（`systemctl is-active xnlh-real` 返回 `active`，退出码 0）
- **现役 MainPID**：`2349429`
- **启动时间**：`Tue 2026-10-13 17:23:46 UTC`（已平稳运行 3 天 10 小时）
- **重启计数**：`NRestarts=0`
- **内存占用**：`23.2M`（峰值 `24.5M`，上限 `512.0M`）
- **CPU 累计**：`4min 14s`

### 2.2 现役二进制与磁盘信息
- **现役目标路径**：`/opt/xnlh/bin/xnlh-real`
- **现役文件大小**：`7,878,648` 字节
- **现役 SHA256**：
  ```text
  f69dc7859eebb9d7b12ff4b3257c6ddea2b561d6f221fd962679b8ee4c0d65ad
  ```
- **磁盘空间**：`/dev/vda3` 总量 40G，已用 9.9G，可用 28G，使用率 27%（空间充裕）。

### 2.3 近期日志节拍
- **最新心跳（2026-10-17 03:49:01 UTC）**：
  `[Heartbeat] Equity: $785.76 | Margin: $0.00 | Positions: 0 | Exposure: 0.0%`
- **心跳周期**：约 30~33 秒输出一次，节拍均匀稳定；
- **WS Feed**：`03:38:19 UTC` 触发过轻量重连后即刻重新订阅 `AllMids`，连接正常，双轨循环 ACTIVE。

### 2.4 证据边界与待授权项声明
> [!IMPORTANT]
> **证据边界说明**：运行日志仅代表对应时间点的心跳打印记录，**绝不能**据旧日志直接断言当前线上持仓或资金绝对安全。
> 按照授权边界，完整的底层资金（`capital` / `equity`）、持仓明细、风控状态（`peak_equity` / `consecutive_losses`）及 Gate 状态持久化于生产数据库 `/opt/xnlh/data/trading_log.db`，本轮未读生产库。**真实基线列为“待用户明确授权后，通过 `.backup` 副本核查”**。

---

## 3. 标准部署操作规程（等待授权）

本节内容为标准操作方案，**当前阶段仅作方案审阅，未获用户明确回复“执行”前严禁运行任何写入命令**。

### 3.1 传输与两级哈希校验
1. 本地打包并计算 gzip 哈希：
   ```bash
   gzip -c /mnt/d/XNLH-wt/agy-T-DEP-20261017-SL01-preflight/quant-rs/target/release/xnlh-real > /tmp/xnlh-real-123815cb.gz
   sha256sum /tmp/xnlh-real-123815cb.gz
   ```
2. 通过 scp 传输至生产机器临时目录：
   ```bash
   scp -O -C /tmp/xnlh-real-123815cb.gz xnlh-aliyun:/tmp/
   ```
3. 远端校验压缩包哈希、解压并比对二进制哈希：
   ```bash
   ssh xnlh-aliyun "sha256sum /tmp/xnlh-real-123815cb.gz && gzip -dc /tmp/xnlh-real-123815cb.gz > /tmp/xnlh-real.new-123815cb && chmod +x /tmp/xnlh-real.new-123815cb && sha256sum /tmp/xnlh-real.new-123815cb"
   ```
   **门禁条件**：远端解压后 SHA256 必须严格等于 `123815cb76a20126b730185dab7e93a447f76dc695d86216cb0c704656ebde06`，字节数必须等于 `7,881,848`。不符立即终止。

### 3.2 备份与原子替换
1. 备份现役二进制：
   ```bash
   ssh xnlh-aliyun "sudo cp -p /opt/xnlh/bin/xnlh-real /opt/xnlh/bin/xnlh-real.bak-f69dc785 && sha256sum /opt/xnlh/bin/xnlh-real.bak-f69dc785"
   ```
   **核查**：备份 SHA256 必须严格等于 `f69dc7859eebb9d7b12ff4b3257c6ddea2b561d6f221fd962679b8ee4c0d65ad`。
2. 原子替换二进制：
   ```bash
   ssh xnlh-aliyun "sudo mv /tmp/xnlh-real.new-123815cb /opt/xnlh/bin/xnlh-real && sudo chown root:root /opt/xnlh/bin/xnlh-real && sudo chmod 755 /opt/xnlh/bin/xnlh-real"
   ```

### 3.3 服务重启与验证
1. 重启 systemd 服务：
   ```bash
   ssh xnlh-aliyun "sudo systemctl restart xnlh-real"
   ```
2. 双通道状态交叉验证（遵守 AGENTS.md §4.1 纪律）：
   ```bash
   ssh xnlh-aliyun "systemctl is-active xnlh-real && systemctl status xnlh-real --no-pager | head -n 12"
   ssh xnlh-aliyun "ps -ef | grep xnlh-real | grep -v grep"
   ```
   **要求**：状态必须为 `active (running)`，MainPID 变更为新 PID，NRestarts 为 0。
3. 检查启动日志块（首周期 Boot 行为）：
   ```bash
   ssh xnlh-aliyun "tail -n 35 /opt/xnlh/data/logs/trading.log"
   ```
   **要求**：确认新二进制启动，加锁正常，WS 连接建立，AllMids 订阅成功，无 panic、无 ERROR。

---

## 4. 回滚方案与停止条件

### 4.1 一键回滚命令
若服务未能正常进入 `active`、启动后出现 panic、或首个周期内异常退出，立即执行回滚：
```bash
ssh xnlh-aliyun "sudo systemctl stop xnlh-real && sudo cp -p /opt/xnlh/bin/xnlh-real.bak-f69dc785 /opt/xnlh/bin/xnlh-real && sudo chmod 755 /opt/xnlh/bin/xnlh-real && sudo systemctl start xnlh-real"
```
**回滚验证**：
```bash
ssh xnlh-aliyun "sha256sum /opt/xnlh/bin/xnlh-real && systemctl is-active xnlh-real && systemctl status xnlh-real --no-pager | head -n 10"
```
确认回滚后二进制恢复为 `f69dc7859eebb9d7b12ff4b3257c6ddea2b561d6f221fd962679b8ee4c0d65ad`，服务恢复 active。

### 4.2 停止条件与异常处置
- **持仓与状态漂移**：部署前若通过 `.backup` 副本核查发现当前存在未平持仓或风控熔断处于非稳态，停止部署，向用户报告现场，重新评估，绝不强行重启；
- **传输校验失败**：若远端解压后 SHA256 与本地编译产物不一致，立即删除 `/tmp/` 临时文件，停止部署；
- **重启后 30 秒无响应**：若 `systemctl status` 读数异常或未能正常启动，立刻执行回滚命令并保留现场日志。
