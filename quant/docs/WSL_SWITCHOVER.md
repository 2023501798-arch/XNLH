# WSL 切换手册 — 主力 agent 执行环境迁入 (2026-08-24)

> 决策背景: 用户裁定本地执行环境迁入 WSL2 (生产服务器迁移 08-29 前提下,
> 本地侧变更零服务器风险)。本手册记录已完成装填项与切换日剩余步骤。

## 一、今日已完成装填

| 项 | 状态 |
|----|------|
| WSL2 Ubuntu 24.04 + mirrored 网络 | ✅ (另一会话完成) |
| git core.autocrlf 两端统一 (=true) | ✅ 已修 ~400 文件假脏幻影 |
| node/npm 符号链接 → /usr/local/bin | ✅ (源: ~/.hermes/node/bin, v26.7.0) |
| dsh harness 安装 | ✅ v0.1.1-rc.2 (npmmirror + --allow-scripts 原生件 koffi/node-pty 已构建; 教训: npm11 全局装默认拦 lifecycle 脚本, 必须显式放行) |
| Python venv 预建 ~/xnlh-venv | ✅ 清华源构建, ccxt/pandas/flask/pytest 冒烟 WSL_OK |
| 网络经验 | 官方源直连不通且依赖 Clash 在线 → **国内镜像为正解** (npm: npmmirror / pip: tuna -i) |

## 二、切换日步骤 (09-08 首轮换平稳后)

0. **记忆迁移 (2026-08-24 勘察)**: harness 会话数据是本机本地文件
   C:\Users\<user>\.dsh\ (sessions/storages/skills/profiles 全套),
   整目录拷入 WSL 即带全部历史过河:
   cp -r "/mnt/c/Users/Man Shan Ji/.dsh" ~/.dsh
   注: 历史会话内的工具调用路径仍是 Windows 形态 (D:\XNLH), 属正常化石;
   新工作一律用 /mnt/d/XNLH; dsh-win32 平台件由 Linux 侧首启自建。
1. WSL 终端启动 harness 并完成登录认证 (交互式, 只能用户做)
2. 新会话冷启动: 读 CLAUDE.md → BUG_AUDIT → DECISIONS → 本手册
3. 私钥就位: `cp /mnt/c/Users/<user>/.ssh/xnlh-new ~/.ssh/ && chmod 600`
4. 门禁对照 (必须全绿才切换):
   ```bash
   cd /mnt/d/XNLH
   source ~/xnlh-venv/bin/activate
   python quant/scripts/code_check.py        # 期望 6/6
   python quant/scripts/fresh_start_audit.py # 期望 G1-G6 PASS
   ```
5. 全绿后 Windows 侧 harness 退役; 仓库路径不变 (/mnt/d/XNLH), GUI 代理零感知

## 三、注意事项

- **sqlite 双开禁令**: 同一 .db 不要两侧进程同时写 (本地库以测试用途隔离)
- **/mnt/d IO 偏慢**: 重 pip/编译类操作用 ~/xnlh-venv (ext4), 不要在仓库内建 venv
- **临时脚本卫生**: D:\XNLH\_wsl\ 下脚本含 sudo 密码明文, 装填验证完成后整目录删除
- **node PATH**: 已链接系统级; 若 Hermes 升级 node 版本, 链接需重打
- 回滚 = 零成本: Windows 侧全程未动任何配置, 弃用 WSL 即回到现状
