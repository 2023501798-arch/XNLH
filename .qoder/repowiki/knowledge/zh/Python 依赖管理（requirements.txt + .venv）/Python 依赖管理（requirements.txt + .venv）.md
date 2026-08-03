---
kind: dependency_management
name: Python 依赖管理（requirements.txt + .venv）
category: dependency_management
scope:
    - '**'
source_files:
    - quant/requirements.txt
    - .venv/
    - dca/README.md
---

本仓库采用最简化的 Python 依赖管理方案，未使用任何现代包管理器（如 pipenv、poetry、conda），仅通过 `quant/requirements.txt` 声明第三方依赖，配合项目根目录的 `.venv` 虚拟环境运行。

**1. 使用的系统与工具**
- **包管理器**: 标准 `pip`（通过 `requirements.txt` 安装）
- **虚拟环境**: 项目根目录下的 `.venv` 目录
- **无锁文件**: 未发现 `requirements.lock`、`poetry.lock`、`Pipfile.lock` 等锁定文件
- **无私有源**: 未发现 `pip.conf`、`setup.cfg` 中的 `index-url` 或 `trusted-host` 配置

**2. 核心依赖清单**
`quant/requirements.txt` 将依赖分为三类：
- **核心库**: duckdb>=0.10.0、numpy>=1.24.0、pandas>=2.0.0、requests>=2.28.0、python-dotenv>=1.0.0、ccxt>=4.0.0、scipy>=1.10.0
- **API/Web 服务**: fastapi>=0.109.0、uvicorn>=0.27.0、flask>=3.0.0、psutil>=5.9.0
- **开发工具**: pytest（已注释，未启用）

DCA 子系统 (`dca/`) 在 README 中额外声明了 `requests`、`flask`、`python-dotenv` 三个依赖，与主项目存在部分重叠。

**3. 架构与约定**
- 所有 Python 代码均从 `.venv` 虚拟环境执行（见 systemd service 文件中 `/opt/xnlh/.venv/bin/python`）
- 依赖版本使用 `>=` 宽松约束，未固定具体版本号，存在依赖漂移风险
- 无 `pyproject.toml`、`setup.py`、`setup.cfg` 等打包配置文件，项目以脚本方式直接运行
- 无依赖更新自动化流程，未见 CI 中 `pip install -r requirements.txt` 步骤

**4. 约束与问题**
- 未发现依赖冲突检测机制
- 无依赖安全扫描（如 `pip-audit`、`safety`）
- DCA 子模块的依赖声明与主项目分离，可能导致环境不一致
- 测试依赖被注释掉，单元测试可能无法在当前环境中运行