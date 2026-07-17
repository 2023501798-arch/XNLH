# 部署指南

> 最后更新: 2026-07-01

## 服务器信息

| 项目 | 值 |
|------|------|
| IP | 43.160.193.84 |
| 系统 | Ubuntu |
| Python | 3.11 |
| DCA 路径 | /opt/xnlh/dca/ |
| SMC 路径 | /opt/xnlh/smc/（旧，待迁移） |

## 服务状态

| 服务 | 状态 | 端口 |
|------|------|------|
| DCA | ✅ 运行中 | 5001 |
| SMC Dashboard | ❌ 已停止 | 5002 |
| BTCTrend Shadow | 待部署 | — |

## SSH 连接

```bash
ssh root@43.160.193.84
```

## 部署流程

1. 本地修改代码
2. 通过 SCP/rsync 上传到服务器
3. 重启 systemd 服务
4. 检查日志确认运行正常

## 服务管理

```bash
# 查看状态
systemctl status dca

# 重启
systemctl restart dca

# 查看日志
tail -f /opt/xnlh/dca/logs/dca.log
```

## 注意事项

- 服务器目录名 `/opt/xnlh/smc/` 是历史遗留，不要在本地重命名
- API Key 存储在 `.env` 文件中，不要提交到代码库
- 修改前先在本地验证，再部署到服务器
