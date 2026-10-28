# 市场日历与面板时钟修复（codex，2026-10-28）

## 来源与范围

用户确认“先统一市场日历、面板和运维核查，保持模型固定UTC”，随后“继续”。从最新origin/main（ed3de34）创建codex/T-FIX-20261028-market-calendar；专项扫描材料另在b9c59fd，不混入其提交。不启用子代理，不操作生产。

本批实现共享Python正股日历、现有面板时段显示和本地只读预览。Rust交易守卫、下单、风控、信号函数、选股、回测和cron零修改。这里的统一是面板/采集标记/本地核查统一消费日历；不声称Rust假期数据已改成同一物理来源。

## 实现

- `quant/config/market_calendar.py`：新增session_schedule、market_clock；使用现有2026/2027整日假期表和IANA纽约/首尔时区。补齐美股提前收盘，日期源为[NYSE/ICE官方2026–2028公告](https://ir.theice.com/press/news-details/2025/NYSE-Group-Announces-2026-2027-and-2028-Holiday-and-Early-Closings-Calendar/)。本次仅开放已有假期表覆盖的2026/2027；其他年份明确无效。KR沿用既有常规09:00–15:30口径，不新增特殊交易日政策。
- `is_regular_session`改为消费相同日程，保留24/7分支；现有公共采集/样本导入会因此获得2027支持及美股提前收盘标记，不改变引擎K线获取或模型。
- `/api/system_status`返回calendar；市场OPEN同时检查日期、假期、分钟边界。移除只按钟点的市场状态回退；失败显示UNKNOWN，不伪装成已休市或在交易。
- Python/Go两份共享panel.js逐字节一致；纽约开盘直接显示日历UTC时间。正股提前收盘与既有引擎EOD时钟映射分列：例如11-27为18:00/21:00 UTC，不改变引擎执行，不把正股收盘称为账户已清仓。
- 阶段条/倒计时区分固定信号bar与闭合评估：14点突破bar可延续14/15/16，最早在15/16/17读取；16点突破可延续至18点bar。倒计时按可信运行hold_hours与未来交易日列出候选整点，并过滤既有引擎EOD。它是计划时点，不是保证会发单；实际下单仍以执行记录为准。
- 新本地命令无网络、数据库、文件写入、切换或重启操作：

```bash
python -m quant.scripts.check_market_calendar --at '2026-11-02 14:30:00'
```

省略--at查看当前UTC；支持指定未来日期预览，输出日历版本、正股开收盘、既有引擎EOD映射和未来14天内有效交易日。无效日期报错；未覆盖年份退出1。没有新增网页按钮/控制平台，没有人工强制夏冬模式。

## 验证

定向命令（WSL Ubuntu-24.04，既有venv，PYTHONDONTWRITEBYTECODE=1）：

```bash
python -m pytest -q -p no:cacheprovider quant/tests/test_market_clock.py quant/tests/test_market_calendar.py quant/tests/test_go_config_evidence_regressions.py quant/tests/test_dashboard_runtime.py quant/tests/test_risk_review_regressions.py -k 'not native_gate'
```

最终93 passed,1 deselected（22.70s）；被排除的是本批无关native_gate测试，未声称全量门禁。已有2027“必须无效”断言随覆盖范围扩至2027明确改为支持2027、拒绝2028，并增加新的假期/跨年反例，不改交易基线。

首轮92项通过后，独立命令冒烟暴露旧config包初始化依赖pytest路径的问题（ModuleNotFoundError: config）。已改为从固定仓内路径直接加载同一纯日历文件，不加载旧settings或扫描数据库，并新增空目录、无PYTHONPATH的真实子进程用例。最终上述93项及独立`python -B -m quant.scripts.check_market_calendar --at '2026-11-02 14:30:00'`均返回0。不将前轮测试通过冒充独立命令已通过。

新增测试执行真实共享JS函数（冻结时钟、最小DOM，非完整浏览器截图）、真实Flask函数AST（隔离财务IO，另有现有认证路由回归）、本地CLI、日历开闭边界。覆盖10-30、11-02、10-31周末、11-27和12-24提前收盘、2027/2028、17点延续评估、冬季20:30、假期后的倒计时。

业务改动仅限日历、面板后端、两份JS和新只读命令；`git diff -- quant-rs quant/trading quant/universe`应为空。当前布局、壁纸、模板和交易模型保持。

## 交付边界

局部验证候选，尚未运行13项全量门禁，尚未合入/部署。Python/Go资产同源需持续保持；若将来发布Go serve，它没有calendar字段时显示日历未同步，不以Go现有固定CLOSED充当日历。

Rust仍按既有整小时开盘守卫/日历/EOD运行，未添加半日市清仓；没有因此宣称所有市场时钟已统一。若要改变实盘半日市行为或统一Rust物理日历，需要另行明确范围。修改冻结模型为NYSE相对窗口仍属于策略验证，未实施。

完整合入门禁、独立复核与具体发布清单属于下一步；没有生产数据库、服务器或凭据读取，无运行时权限扩大。
