---
kind: error_handling
name: XNLH 量化交易平台错误处理体系
category: error_handling
scope:
    - '**'
source_files:
    - dca/dca_engine.py
    - dca/dashboard_server.py
    - quant/trading/engine.py
    - quant/trading/exchange.py
---

## 错误处理架构概述

该量化交易平台采用**分层防御式错误处理**策略，在 DCA 定投引擎和 AlphaOS 交易引擎两个核心模块中实现了不同的错误处理模式。

## 主要错误处理模式

### 1. DCA 定投引擎的错误处理（dca/dca_engine.py）
- **异常类型**：广泛使用 `raise Exception(f"描述性消息")` 抛出通用异常
- **网络请求错误**：OKX API 调用失败时抛出包含 HTTP 状态码和响应内容的异常
- **状态文件损坏恢复**：JSON 解析失败时自动备份损坏文件并重置状态
- **重试机制**：限价单下单最多重试 5 次，价格下移继续尝试
- **日志记录**：使用 `logger.error()` 和 `logger.warning()` 记录错误信息
- **原子写入**：状态保存使用临时文件 + replace 的原子操作

### 2. AlphaOS 交易引擎的错误处理（quant/trading/）
- **模式验证**：构造函数中对未知交易模式抛出 `ValueError`
- **交易所适配器**：ExchangeAdapter 类对 CCXT 库调用进行 try-catch 保护
- **订单重试**：submit_order 方法内置 3 次重试逻辑，间隔 1 秒
- **降级策略**：止损止盈挂单失败时不会回退为非 reduceOnly 订单，避免风险
- **数据库异常**：所有数据库操作都有异常捕获和降级处理
- **事件驱动**：通过 event_log 模块记录交易生命周期事件

### 3. Web 服务层错误处理（dca/dashboard_server.py）
- **Flask 路由保护**：API 端点返回标准 HTTP 状态码（401, 503）
- **缓存机制**：摘要数据缓存减少 API 调用失败影响
- **健康检查**：提供 `/api/health` 端点监控系统状态
- **认证中间件**：`@require_api_key` 装饰器实现 API 访问控制

## 关键设计决策

1. **防御性编程**：几乎所有外部调用都包裹在 try-catch 中
2. **优雅降级**：单个组件失败不影响整体系统运行
3. **可观测性**：详细的日志记录和事件追踪
4. **幂等性**：订单提交使用唯一 clientOrderId 防止重复
5. **状态持久化**：关键状态保存到数据库，支持进程重启恢复

## 错误分类与处理策略

| 错误类型 | 处理方式 | 示例 |
|---------|----------|------|
| 网络超时 | 重试 + 降级 | OKX API 调用失败 |
| 数据格式错误 | 解析失败 + 默认值 | JSON 解析异常 |
| 业务逻辑错误 | 条件判断 + 跳过 | 非交易时段跳过买入 |
| 权限错误 | 401 响应 + 日志 | API Key 无效 |
| 资源不足 | 熔断机制 | 余额不足告警 |

## 监控与告警

- Telegram 通知集成用于关键错误告警
- 本地日志文件记录详细错误信息
- Dashboard 提供实时错误状态展示
- 每日仓位校验确保数据一致性