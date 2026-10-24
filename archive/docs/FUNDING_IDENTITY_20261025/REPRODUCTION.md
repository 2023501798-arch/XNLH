# 本地副本复核入口

输入是既有只读SQLite backup，摘要见inventory.json；不连接生产。

```sql
SELECT source,payload,receipt FROM account_evidence_batches;
SELECT COUNT(*) FROM account_evidence_events;
SELECT source,revision,query_end_ms,needs_revalidation
FROM account_evidence_checkpoints ORDER BY source;
```

逐行JSON解析payload：按source计数batches、records长度、pages长度与各page.body数组是否非空；按traversal原值分别计数。仅当body实际为[]才计空，不能用len(records)==0代替原始响应为空。读取前后源文件SHA256一致；不导出账户地址和原始私有payload。inventory的零行结论仅属于此副本和已有请求窗口，不证明历史总资金费为零。

旧真实Rust模型/HTTP/SQLite定向输出沿用已合入的FUNDING_RISK_EVIDENCE_20261024，不另写替代解析器或重复全量门禁。当前资金费相关业务源码与旧证据受测源一致性另外用git diff检查；本轮不是新增回归运行。既有完整性摘要是防意外损坏，不是签名认证或远端来源证明。
