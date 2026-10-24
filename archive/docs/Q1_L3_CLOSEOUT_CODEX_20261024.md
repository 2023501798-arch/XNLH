# Q1 / L3 工程验证收口（codex；2026-10-24 UTC）

## 结论与固定身份

Q1原标准“20次全量13/13、快速每轮≤25s”已取得完整证据；L3同commit、独立干净用户空间release重建及有限真实入口行为对照已完成。不是全系统无缺陷证明，不是实盘新成交/告警/资金费最终性验收。

- 远程基点：88f069ceec3d8769b1786fd99207dd2d5febee5a。
- Q1固定受测源：11f205129c213b448e06630a2640dc3736cdee6c；连续运行中源码始终干净、HEAD未变。
- L3与最终门禁固定源：98a1a8ed238cf0182b6b4f81f47b837ad974c429；相对Q1仅L3合成样本/覆盖收据代码调整，Go诊断测试及所有业务源码完全相同。
- 最终全量：13/13、直接数字退出码0，165.994s，507 passed / 5 skipped。
- 未推main、未部署。历史生产运行锚点见现有部署收据；本轮没有主动生产取证。旧Go测试曾尝试真实默认网络/SSH，是否连通未知，不能声称本轮从未发生网络访问。

## Q1：完整20轮原始记录

快速每轮9 PASS / 4 SKIP；全量每轮13 PASS / 0门禁SKIP；原始日志与每轮进程退出码均已保留并重新核对SHA。

| 轮次 | 快速外部秒 | 全量外部秒 | 快速/全量退出码 | 全量门禁 |
|---|---:|---:|---|---|
| 1 | 11.368 | 165.537 | 0 / 0 | 13/13 |
| 2 | 7.608 | 173.501 | 0 / 0 | 13/13 |
| 3 | 7.654 | 138.513 | 0 / 0 | 13/13 |
| 4 | 7.148 | 135.633 | 0 / 0 | 13/13 |
| 5 | 6.954 | 136.396 | 0 / 0 | 13/13 |
| 6 | 7.403 | 160.703 | 0 / 0 | 13/13 |
| 7 | 7.759 | 140.709 | 0 / 0 | 13/13 |
| 8 | 7.000 | 143.629 | 0 / 0 | 13/13 |
| 9 | 7.304 | 146.660 | 0 / 0 | 13/13 |
| 10 | 7.205 | 138.346 | 0 / 0 | 13/13 |
| 11 | 7.155 | 136.519 | 0 / 0 | 13/13 |
| 12 | 7.106 | 135.979 | 0 / 0 | 13/13 |
| 13 | 7.702 | 135.826 | 0 / 0 | 13/13 |
| 14 | 7.003 | 138.440 | 0 / 0 | 13/13 |
| 15 | 6.853 | 150.322 | 0 / 0 | 13/13 |
| 16 | 6.901 | 137.799 | 0 / 0 | 13/13 |
| 17 | 6.856 | 136.986 | 0 / 0 | 13/13 |
| 18 | 6.846 | 134.474 | 0 / 0 | 13/13 |
| 19 | 6.849 | 137.540 | 0 / 0 | 13/13 |
| 20 | 6.899 | 135.785 | 0 / 0 | 13/13 |

快速标准中位数7.126885s、最近秩P95 7.759199s、最慢11.368331s；全量标准中位数138.072389s。不是全冷工具链基准，使用现有Go编译/测试缓存和既有Rust/PyO3后端；没有在正式20轮中剔除慢轮或失败。

### 保留的失败、写入副作用与隔离边界

1. 修复前首轮35.945s（GO27.56s）不满足≤25s，其完整20轮仍在q1-fast目录。Go JSON逐测试定位TestRunDoctor_LocalOnly约21.91s，推翻“仅冷编译”猜测。
2. 旧测试虽传127.0.0.1/虚构key，RunDoctor仍创建默认HTTP/SSH实例；它可能访问真实默认目标，3s上下文未覆盖PickProxy外部进程。只修测试：新网络namespace、空环境/私有HOME、可记录的SSH失败桩与合成公开地址；namespace不可用直接失败，不回退宿主网络。真实诊断入口0.05s通过；没有删除测试或放宽业务断言。
3. **完整全量包装器最后退出1/status=unmet仍原样保留**：这是新增的“4个私有文件物理哈希全不变”额外检查失败，不是任何一轮code_check失败。20个code_check本身均直接返回0和13/13。逐表核查原压缩快照与最终私有库，仅strategy_config.config内created_at改变；去掉该元数据后配置相同，schema及其他16表、资金/持仓/成交/风控均逐行相同。该值不参与行情、策略参数或回测计算。原4份gzip来源哈希均不变，3个行情/宇宙私有文件也不变。**不把整个门禁称为纯读，不修改原status、不放宽code_check，不丢弃这项额外检查失败**；Q1原标准与额外只读要求分别判定。
4. 全量每轮507 passed/5 skipped；另定向复核47 passed/5 skipped：2项test_system_audit_remaining.py:255缺Node，3项test_engine_fixes_20260816.py:187/322/431依赖旧种子/归档清理模块。它们不计已验证，没有用20轮重复通过消除缺口。
5. RunDoctor运行端忽略cfg SSH目标/端口的行为尚未修改；本轮先切断测试误连。作为独立、有限的Go运维正确性问题登记下一阶段，不把它称为资金/交易引擎故障。

## L3：独立环境release与完整回放

- 官方Ubuntu Base 24.04.5 amd64镜像SHA e77b6f10c2590cef872b33ee9f635a0e3fd1f57fb074c0e52b5c7f56147a0c86；HTTPS下载并与官方SHA256SUMS核对，未声称签名验证。镜像地址：https://cdimage.ubuntu.com/ubuntu-base/releases/24.04/release/。
- A宿主用户空间，B由镜像新建的私有rootfs及其独立系统库/开发包；B不挂载宿主系统库、HOME或target。共享WSL内核及相同版本的已固定Rust编译器，这是容器式用户空间隔离，不是独立物理机器或独立编译器供应链。
- Rustc1.99.0 (b940084d7)、cargo1.99.0；复制固定编译器仅作为输入，不复用已编译项目缓存。Git archive源码逐文件摘要一致，未导出.env；cargo vendor --locked --offline固定依赖，两端target初始为空。
- 两端均cargo build --release --offline --locked --bin xnlh-real --bin xnlh-ops --bin backtest-cli。构建及运行禁网；包安装只写本批私有rootfs，未安装宿主组件。
- A/B构建直接退出0；最终三产物分别保存完整大小/SHA，**二进制哈希不同**，没有声称字节可复现或差异全部由路径导致。
- 确定性合成fixture SHA：946f2b63af99babb5ccb98ad9d38ca262e645c648240e98c75ccc3c28cb6fca7。覆盖UP与DOWN各240 UTC小时、各8笔成交，共16笔/480bar；无真实或盲测行情，无参数搜索。
- **逐笔全部交易JSON与完整逐bar equity/signals/sl_prices/timestamps/trades精确相等**，数值未设置容差、未丢弃字段；费用、方向、入退场时间/价格及理由在原始JSON内保留。
- 两套xnlh-real --dry-run --once返回0，按声明白名单仅规范运行日期/PID临时目录、明确HashSet成员次序，控制流输出一致。NullBroker/缺行情fail-closed启动不等于真实发单成功。ops仅比对--help，不冒充全部运维功能重放。
- 第一版合成行情没有成交，被非空多空覆盖断言拒绝；旧fixture/输出/二进制身份和日志保留，未标通过。第二版样本按已知信号时段构造，不修改策略。
- 初次rootfs helper位置参数错误在scratch外创建空挂载目标后立即失败；核实只有预期空dev/proc后精确清除，未安装宿主包，原失败收据保留。修正后安装只在私有rootfs完成。

## 可复现入口及证据

- 正式脚本：[Q1逐轮捕获](../../quant/research/engineering_validation_20261024.py)、[L3重建与回放](../../quant/research/release_rebuild_validation_20261024.py)。运行参数与当次源码在JSON内；rootfs准备命令见rootfs-setup-v2.log及环境清单，后续复跑先创建新的私有rootfs和输出目录，不覆盖既有收据。
- [机器证据与全部文件SHA](Q1_L3_EVIDENCE_20261024/SHA256.json)：60轮日志/退出码、首轮慢例、两次build/replay、完整交易/曲线、源清单、镜像/工具链/产物身份、最终门禁及失败记录。source.tar可从记录SHA的Git commit重新导出，不提交二进制/数据库/rootfs。
- 审阅为codex直接核对；本轮没有独立审阅Agent，不冒称独立复核。

### rootfs准备脚本（原样归档；执行于WSL私有user/mount/PID namespace）

输入root为本批私有scratch/l3-rootfs；命令unshare -Urmpf bash -s <root>，脚本如下。只将4个无凭据设备节点绑定到rootfs；apt安装目标为chroot中的系统。

```bash
set -euo pipefail
root="$1"
mount --make-rprivate /
mkdir -p "$root/proc" "$root/dev"
for node in null zero random urandom; do touch "$root/dev/$node"; mount --bind "/dev/$node" "$root/dev/$node"; done
if test ! -e "$root/dev/fd"; then ln -s /proc/self/fd "$root/dev/fd"; fi
mount -t proc proc "$root/proc"
chroot "$root" /usr/bin/env -i HOME=/root PATH=/usr/sbin:/usr/bin:/sbin:/bin DEBIAN_FRONTEND=noninteractive http_proxy=http://127.0.0.1:10808 https_proxy=http://127.0.0.1:10808 /bin/bash -s <<'INSIDE'
set -euo pipefail
apt-get -o APT::Sandbox::User=root update
apt-get -o APT::Sandbox::User=root install -y --no-install-recommends build-essential pkg-config libssl-dev ca-certificates python3 binutils file
cat /etc/os-release
gcc --version
ldd --version
dpkg-query -W
INSIDE

```
