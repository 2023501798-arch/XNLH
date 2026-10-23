# 本地研究扩展安全切换 — codex — 2026-10-23

## 已完成

用户“好 开始下一部分”，承接已合主干abbc64b的本地环境生效工作。新分支基于最新origin/main，承接上一合入状态回写c7377ed；业务源码/依赖锁不改。这里只切换WSL研究虚拟环境，不是生产部署。

原quant_rs包及quant_pyo3-1.0.0.dist-info完整目录已归档，逐文件SHA与tar读回校验通过。备份路径 /mnt/d/XNLH/scratch/pyo3-activation-20261023/quant-pyo3-before.tar.gz ，SHA256 be1a3288b9e1a3532b6d64804a64e742976bb2f3f24cbc3e73dbf5d424295d61。旧扩展摘要2e4eb842，保留原editable direct_url元数据；新产物为固定wheel安装，未继续冒充editable构建。旧件仅用于追溯和必要故障处理，仍有旧依赖风险，不将恢复旧包作为常规安全回退。

使用已验证wheel的完整摘要5bc5c6eebe3b16f57fb128dc69f1c7ba5a248d46348ff72019bbfa69c116ebf0，pip禁用索引和依赖解析，以force-reinstall替换本包，退出0。未改动其他Python包或Rust/Go程序。新进程直接从日常venv加载.so，SHA256 cbcfffb182475bf23fd9532ad3eddefe54fa0a7fa25cb46a66ad1dfc33a2fb85；不是通过私有candidate-site遮盖旧环境，也不是只核对仍为1.0.0的包版本号。

## 定向验证

- test_pyo3_boundary_contract.py与test_pyo3_acceleration.py：13通过，0跳过，直接退出0，外部11.726秒。
- 单/双分辨率多空成交、入场权限关闭、非法输入显式异常、滚动门禁/费用及显式数据源隔离均由现有正式测试执行。
- 进入禁网用户/挂载命名空间，隐藏项目.env；真实已安装.so摘要硬断言后才运行测试。使用私有SQLite backup，原alpha_os.db SHA前后401c50b8一致。
- 本轮无业务代码改动，未重复全量门禁；此前统一候选实际新扩展与新引擎组合13/13的证据仍保留。此次证明日常环境已实际生效，不扩大为独立环境L3或完整交易所行为验收。
- 新进程加载已验收；未重启任何已有长期运行研究会话。已加载旧库的进程不能因磁盘更新被当作已切换。

## 下一步发布边界

待发布real仍为939351e78e96b88d2d602d06e58aa06ba99e0d21b7aa0c45838e1491e0c22ed5，包含EF-02与快照保留修复；ops无新变化，无需重复替换。产物由干净受测eaf3031构建，已合主干abbc64b的quant-rs逐字相同；[组合门禁与发布准备](RELEASE_INTEGRATION_CODEX_20261023.md)保留完整来源证明。

生产前基线尚未取得：需单独授权trading_log.db只读.backup，下载只读核对资金/峰值/连亏/熔断/Gate、最新完整持仓快照及未决单，再向用户报备来源、双层SHA、当前运行SHA和回滚命令后获明确部署批准。06:14:33 UTC只读服务/日志核查是前轮历史快照，不能冒充部署时账本基线。备份与临时目录可采用/tmp/xnlh-release-20261023-abbc64b，未创建于远端。

本轮未连接生产、未读生产库、未上传或替换远端文件、未重启/回滚、未合入文档分支。当前云端是否变化未在本轮重查。EF-03/EF-04等新设计不在此环境切换批次启动。主工作区原有两项删除保留。
