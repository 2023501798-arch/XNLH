# 面板性能修复 · codex · 2026-11-01

状态：本地候选验证通过，待用户合入；未部署。
分支 `codex/T-FIX-20261101-frontend-performance`。
基点 `origin/main@3a52fafb62c680c521c8778fb6abe13a902610df`；受测代码 `9f6b882a9bd941a0496ae4deee4554637e96fbcf`。后续提交只登记验证材料和任务状态。

## 修复内容与边界

| 入口 / 问题 | 本批行为 | 实测与边界 |
|---|---|---|
| api() 重入把等待当失败 | 同 URL 共享 Promise；最多四个活动请求，排队不消耗活动请求八秒超时；超时释放队列槽 | 待返回时账户保持原有效状态；真实 503、超时及非法账户响应仍失效；超时后可重新请求 |
| 轮询重叠、错误放大 | 三组各自单航；完成后安排下一轮；网络/服务错误退避，仅缺失聚合接口才兼容独立端点 | 两次同组调用只发一次请求；500 不再扩成四次请求 |
| 启动等待全部元数据 | 各组响应分别绘制，启动完成后才开定时轮询 | 配置响应被暂停时账户仍立即显示；初始 API 并发上限四 |
| 快轮重复绘制市场 | 删除重复 renderFactorGauges→renderMarkets 调用；不变视图保留节点 | 每快轮市场绘制两次变一次；行情未变不生成 spark SVG；成交节点保持 |
| 走势图按长度失效 | 内容/配色组成 revision；双端复用生成结果 | 48 点长度不变、末值变化时实际 DOM 路径更新 |
| 权益图重复重建 | 数据、尺寸、基准与涨跌配色未变时保留 SVG/交互节点 | 两千点序列不变时 hover 节点保持；尺寸变化仍更新 |
| 旧 WebSocket 干扰新连接 | 回调校验连接代次；退休连接关闭；唯一重连定时器，指数退避与抖动 | 旧 onerror 后新建连接，再收到旧 onclose，新连接引用保持 |
| 缓存装入全市场报价 | 只保存当前池与账面持仓的报价，移除过期/无关项 | 合成 600 个无关报价加五个池标的，缓存/显示价键均仅五；池外真实持仓保留估值与报价 |
| 隐藏页继续高频工作 | 隐藏页面暂停三组轮询，前台错峰恢复；隐藏信号/系统页不重建 DOM | 隐藏文档调用三组刷新不发请求；打开信号页即时取数，并继续两秒快轮节拍 |
| 重复拉取大信号/库统计 | Flask fast_poll 增加 signals=0 紧凑模式，旧 API 默认不变；隐藏信号页用紧凑模式；库统计按需取、五分钟缓存；价格历史五分钟更新 | 紧凑请求不执行信号 SQL；Go 后端未改，忽略新参数仍兼容，不宣称 Go 获得相同载荷裁剪收益 |
| 字体与动效 | 外部字体非阻塞加载；尊重减少动态效果，停止落雪 RAF | 字体响应被暂停时脚本/API 仍启动；保留壁纸、布局与默认样式 |
| WSGI 缓存击穿 | 每键独立锁、双检、有限等待；TTL 按完成后的单调时间计；异常不缓存 | 四个同键并发冷请求只执行一次 fetcher，另一键不被阻塞；异常恢复与 TTL 到期回归通过 |

只修改 Flask 只读聚合/展示缓存与共享前端，没有修改交易、信号计算、资产身份、风控阈值、费用扣减或写库路径。三对 HTML/JS/CSS 逐字节一致，门禁断言没有放宽。

## 验证

新增回归先在旧实现复现四项失败，再修复。定向执行：

    python -m pytest -q quant/tests/test_frontend_performance.py quant/tests/test_dashboard*.py quant/tests/test_go_config_evidence_regressions.py

定向结果 118 passed，包含真实 Flask 私有 SQLite、共享 JS 虚拟 DOM、真实 Chromium 145.0.7632.6 的桌面/手机回归。
测试入口 `quant/tests/test_frontend_performance.py` 与 `quant/tests/frontend_performance_browser.cjs`。浏览器使用已有工具，不自动安装；缺少浏览器时明确 skip，本次已实际运行。

[浏览器输出](frontend-performance-20261101/browser-results.json)包含十四组场景：等待、重复绘制、等长行情、权益图、报价范围、旧连接事件、减少动效、隐藏文档、并发上限、真实失败、页面错误、渐进启动、字体等待及手机视口。全部使用合成 API 和假 WebSocket，无生产数据/凭据/交易所网络。
这是功能与调度证据，不是 FPS、GPU、峰值内存或公网延迟基准。桌面/手机两套市场骨架继续保留；没有为了移除少量隐藏字段更新而改写布局。默认玻璃效果与壁纸保留。

完整门禁在固定受测提交且前后工作树干净时执行 `python quant/scripts/code_check.py --full`。
数据环境为已有本地隔离输入：

- XNLH_DATA_DIR：`/mnt/d/XNLH-wt/codex-T-DOC-20261101-decisions-summary/scratch/closeout-input`。
- BASELINE_DATA_DIR：上述目录的 `baseline`。
- Rust 源相对 main 无差分，复用已绑定产物目录 `/home/man_shan_ji/.cargo_target_cache/xnlh-closeout-20261101`。

结果 **13/13 PASS**；TESTS **795 passed / 6 skipped**；直接捕获 `proc_returncode=0`、`parent_returncode=0`。门禁内耗时 113.60 秒，收据外部耗时 118.256 秒。六项测试跳过不写成已验证。没有重新取生产库或伪造本地数据新鲜度。

[原始收据](frontend-performance-20261101/receipt.json) · [原始日志](frontend-performance-20261101/output.log) · [分项事件](frontend-performance-20261101/events.jsonl)。
日志 SHA256：`ececc99d151a6915915436e8797dafeb3e5a3ff68b1215a0e1a96ee12d42d0f4`。

## 交付状态

codex 自行核对调用与失败恢复链，按用户要求未启用子代理。候选完成本地验证；用户批准后方可合入，发布另按现役规程办理。本轮未合 main、未部署、未读取生产库或凭据、未操作生产服务。
网络或后端真实失败仍显示异常；本批消除等待误清空、并发放大和重复绘制，没有把所有未知提示隐藏。
