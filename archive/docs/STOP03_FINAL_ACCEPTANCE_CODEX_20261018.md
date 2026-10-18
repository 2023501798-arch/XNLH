# STOP03 最终代码验收（codex；2026-10-18）

候选：agy/T-FIX-20261018-STOP03@426eaa719ac8b23463ab94f60af83b9636d98d84。业务源码df19be9eb7e7dc777586ad6ca952870497d3c610。基点origin/main@0529f19。

## 结论与证据

限定代码验收通过，可提交用户审批核心止损/仓位路径改动及主干合入。此前C1–C3预审及独立165项Rust模块测试结论保持，fmt与非test目标clippy -D warnings通过。本轮不再修改业务或测试代码。

codex独立核查最终提交相对df19be9的差分仅三份文档；quant-rs、quant非docs及quant-go无业务差分，沿用预审代码验证，无须重跑同一全量门禁。

全量日志scratch/code_check_full_stop03_final.log实际SHA256为ad3d74aedaf787bba8835470a6b31518be0e2fe60aff126976a14493d0a254e3，与JSON收据和报告相符。原始结果13/13 PASS；proc_returncode=0；TESTS为404 passed、5 skipped。门禁自身耗时378.54s，收据monotonic378.65s，分别保留。

收据记录UTC起止07:36:32.806619–07:42:23.939106，其墙钟差351.132487s与monotonic不同；不据此声称时钟稳定或归因手工修改，耗时采用monotonic。没有修改收据。

skip说明按已知三条显式历史环境skip和Node不可用时的两条前端skip与总数核对；原门禁日志没有逐例-rs输出，不将静态归因称为逐条原始skip收据，也不为补该说明重跑整套pytest。

## 后端与证明范围

本轮门禁使用缓存ops 5974d055cb4a77e8c454d09d0d960169792c0aebea3152581d42fba69cb21934（8,207,800字节），可追溯STOP02_RS_20261017.md中的既有产物；不是今天已部署的ff912e77产物，也不声称由STOP03候选新构建。backtest-cli为既有1eac9f8512f864df75fd24a0f9389b4f8d9f49dd4f8d0daf6ef7cd0639a99e4f。

STOP03仅修改real的engine/db与测试，不改ops/backtest源码；这里的缓存后端门禁证明范围与STOP03新交易代码分开。候选交易代码由独立worktree按df19be9三个Rust文件逐一核对Git blob后编译，cargo test -p xnlh-real 165项通过。全量Python门禁及缓存二进制冒烟不升格为候选release验证。

若后续部署，必须从批准候选的干净源码构建新的xnlh-real release，记录源码/原件/压缩层摘要并执行候选二进制隔离冒烟，再按生产基线和授权流程报批；禁止直接上传现有缓存real当作本次发布物。本轮不要求重复全量，也没有批准部署、重启或回滚。

## 合入候选

agy候选相对主干7文件、4089+/76-，其中3个Rust文件，其余归档文档/看板。不修改突破模型或风控阈值。用户尚未对本候选核心路径和main合入作最终批准。

本验收记录所在codex分支仅文档，不自动混入agy候选，不要求为纯验收文档再跑门禁。所有原始收据保留主仓scratch；本轮未连接生产、未读取生产库或凭据，未合main、未部署。
