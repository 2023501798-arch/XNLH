# 门禁结果自动保存（codex，2026-11-01）

第三项维护改进，独立分支 codex/T-OPS-20261101-gate-receipts，基于 origin/main@9b38e65。前两项 Go 工具及文档整理候选均未带入。

## 日常用法

~~~bash
python quant/scripts/code_check.py
python quant/scripts/code_check.py --full
python quant/scripts/code_check.py --full --report-dir scratch/code-check/release-check
~~~

原命令继续显示逐项输出，并自动保存至当前工作区 scratch/code-check 下的独立 UTC 运行目录。--report-dir 只能选当前工作区 scratch 内的位置；不存在时创建，软链逃逸被拒绝。导入模块、看 --help 不启动检查或建立报告。

每次包含：started.json（开始信息）、output.log（合并 stdout/stderr 原始字节）、events.jsonl（锁内顺序记录各检查）、receipt.json（完成结果）。原始日志不做替换；新运行不覆盖旧目录。日志与事件各有 SHA256，哈希用于核对内容，不宣称不可篡改或签名认证。

结果记录主干来源 commit、工作树是否有修改、生产者源码摘要、解释器及其摘要、实际请求参数/子进程参数和已有数据目录环境选择。只记录列出的路径环境变量，不读取 .env、不转储全部环境或读取数据库。

proc_returncode 来自父进程 Popen.returncode；负数保留进程被信号终止的事实。parent_returncode 是命令给 shell 的退出码，两者分开：记录损坏可令父进程返回2，即使子进程返回0；父进程中断时返回128+信号，子进程自己的值仍保留。elapsed_s 包含记录器到最终元数据完成的单调耗时（不计最后JSON序列化）；child_elapsed_s 单列子进程执行/日志捕获时间，不把二者冒充同一计时口径。

full_gate_passed 只在 full 模式、正常退出0、十三项名称完整且唯一、全部 PASS、记录无错时为 true。快速模式、跳过盲测、缺项、异常或中断不能据此冒充13/13；它也不代表已获合入/部署授权，来源是否干净仍单列核对。

## 接线与验证

原入口分为记录器父进程与执行原检查的子进程；仅增加结果写入和 CLI 参数解析。20个原检查/帮助函数及 ShmGateCache 的 AST 与基点相同，原顺序、Phase1失败阻断、并发任务和缓存清理保持。

正式测试覆盖直接退出码与伪PASS文本、成功十三项/快速SKIP分离、并发记录、坏/重复/缺失事件、日志短写、保存失败、独立目录、SIGTERM及中断后子进程仍返回0、原执行器失败/异常传播等。新测试及原缓存/等价/旧研究收据测试44项通过，F821定向检查通过。

真实入口另外执行两次受控快速失败：[原始记录与核对](gate-receipts-20261101/verification.json)。显式给不存在的数据目录，DATA失败、子进程/父进程均退出1，7项已执行结果与6项未执行如实保留；新旧日志均未覆盖。第二轮增加了总耗时与子进程耗时分列，生产者摘要与最终两份实现文件吻合。它们是验证失败记录机制，不是本项目实际发布门禁已失败或已通过的验收结果。

程序启动前的故障、SIGKILL/断电等不可捕获终止可能没有最终receipt；只有 started 或日志时视为未完成，不能判断通过。强制终止不能保证子进程所有临时缓存都已清理。底层检查本来具有的副作用按原验证边界理解，本次没有把整套门禁宣传为纯读。

## 交付边界

完整发布门禁未运行，候选未提PR/合main；以后含代码合入仍按 AGENTS 补齐13/13。未连接生产、未部署、未改 Python/Rust 策略风控、数据库或现役工具。原 engineering_validation_20261024.py 与旧研究收据语义未改；本批没有搬迁模块或改规则文件。

## 后续归集（2026-11-01）

上述独立验证保留原时点；现已归集到 `codex/T-CLOSE-20261101-maintenance`。联合验证与最终交付边界见[收尾记录](MAINTENANCE_CLOSEOUT_CODEX_20261101.md)，不据旧“未带入/未跑”文字推断新候选状态。
