---
kind: build_system
name: 构建与部署系统 — Python 脚本 + systemd 服务管理
category: build_system
scope:
    - '**'
source_files:
    - quant/requirements.txt
    - quant/run_datacollect.py
    - quant/run_real.py
    - quant/control.py
    - quant/xnlh-data.service
    - quant/xnlh-real.service
    - quant/xnlh-dashboard.service
    - quant/docs/deployment.md
---

## 1. 构建系统与工具链
- 语言与依赖：纯 Python 项目，依赖通过 `quant/requirements.txt` 声明（DuckDB、NumPy、Pandas、CCXT、FastAPI、Flask、Uvicorn 等），未使用虚拟环境打包工具（无 setup.py / pyproject.toml / Makefile / Dockerfile）。
- 测试：使用 pytest（在 `control.py` 中通过 `subprocess.run([sys.executable, "-m", "pytest", ...])` 调用），但 `requirements.txt` 中 pytest 被注释掉，需手动安装。
- 无 CI/CD 流水线：仓库中未发现 `.github/workflows`、Jenkinsfile、CI YAML 等自动化构建配置。

## 2. 关键文件与包
- 依赖清单：`quant/requirements.txt`
- 进程入口脚本：
  - `quant/run_datacollect.py` — 数据采集守护进程（Binance Futures OHLCV/OI/Funding）
  - `quant/run_real.py` — 实盘交易引擎（带进程锁防止重复启动）
  - `quant/control.py` — 交互式控制中枢（状态观测、分析、运维、测试一键执行）
- systemd 服务单元：
  - `quant/xnlh-data.service` — 数据收集服务
  - `quant/xnlh-real.service` — 实盘交易服务
  - `quant/xnlh-dashboard.service` — Flask Web Dashboard 服务
- 部署文档：`quant/docs/deployment.md`（服务器 IP、Python 版本、目录结构、systemctl 命令）

## 3. 架构与约定
- 运行模型：每个子系统是一个独立的 Python 脚本，由 systemd 以 `simple` 类型托管，自动重启（Restart=always, RestartSec=10），并限制内存上限（MemoryMax/MemoryLimit=512M）。
- 路径约定：所有服务统一工作目录为 `/opt/xnlh`，数据目录为 `/opt/xnlh/data`，日志输出到 `/opt/xnlh/data/logs/<name>.log`。
- 环境变量：通过 `python-dotenv` 加载 `.env` 文件（本地 `./quant/.env` 和远程 `/opt/xnlh/.env` 双重回退），敏感信息（BINANCE_API_KEY/SECRET）不提交代码库。
- 进程安全：`run_real.py` 使用平台无关的进程锁（POSIX fcntl / Windows msvcrt）确保同一时刻仅一个实盘引擎实例运行。
- 服务编排：无容器化或编排工具，直接通过三个独立的 systemd unit 文件管理服务生命周期。

## 4. 约定与约束
- 依赖管理：所有第三方库版本通过 `quant/requirements.txt` 中的 `>=` 语义指定最低版本，未锁定精确版本。
- 部署流程：本地修改 → SCP/rsync 上传至服务器 → `systemctl restart <service>` → 检查日志确认运行（见 `docs/deployment.md`）。
- 日志规范：每个服务的 stdout/stderr 均 append 到 `/opt/xnlh/data/logs/<service>.log`，便于集中查看。
- 测试执行：通过 `control.py` 的 CLI 别名（如 `test`、`pytest`）或 Dashboard 内嵌 pytest 调用，测试文件位于 `quant/tests/`。
- 环境变量优先级：运行时显式设置的环境变量优先于 `.env` 文件（`XNLH_DATA_DIR` 仅在未定义时注入默认值）。
- 历史兼容：服务器存在 `/opt/xnlh/smc/` 旧路径，部署文档明确要求不要重命名以避免破坏既有部署。