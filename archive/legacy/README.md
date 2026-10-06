---
doc_id: ARCHIVE-004
title: 退役 Python 实盘引擎入口归档
type: archive
status: active
owner: quant-team
created_utc: 2026-10-06T00:00:00Z
updated_utc: 2026-10-06T00:00:00Z
supersedes: null
related:
  - T-OPS-18
  - T-OPS-25
---

# XNLH 退役 Python 实盘引擎入口 (legacy)

> 归档时间: 2026-10-06 · 工单: `T-OPS-18` ② · 用户已确认执行

---

## 一、归档了什么

| 文件 | 原路径 | 性质 |
|:---|:---|:---|
| `run_real.py` | `quant/run_real.py` | Python 实盘引擎入口 (1H 开盘突破, Mode B) |

## 二、为什么退役

生产实盘执行已由纯 Rust 引擎承担 — `quant-rs/bins/xnlh-real` (双轨: WS 毫秒级出场 +
REST 1s 兜底、UTC 整点入场), 见 `archive/README.md` 的架构收敛记录
(`DEC-20260917-01` / `DEC-20260917-02`)。

`run_real.py` 是 Rust 化**之前**的 Python 引擎入口。实测它已完全脱离生产链路:

- **import 引用 = 0** — 全仓 7 处命中全部是字符串 (部署清单 / 门禁断言 / 注释 / 测试文件名),
  无任何 `import run_real` 或 `from quant.run_real import`;
- **生产 crontab 无它**, systemd unit 数 = 0;
- 服务器上的残留文件由部署清单 (`deploy.py`) 带上云, 不是调度目标。

## 三、归档时同步处理的引用 (否则 deploy 报缺文件)

| 位置 | 原状 | 改后 |
|:---|:---|:---|
| `quant/scripts/deploy.py:83` | 部署清单含 `('quant/run_real.py', 'quant/')` | 条目已移除 |
| `quant/scripts/deploy.py:342` | 字符串清单含 `run_real.py` | 已移除 |
| `quant/scripts/code_check.py:341` | 断言 `run_real.py` 不出现在 requirements 描述里 | 改为**双向断言** — 归档路径存在且原路径不存在 (**防复活**) |
| `quant/tests/test_run_real_hl.py` | 引用原路径 | 改 import 归档路径 (保留回归覆盖, 不 skip) |
| `quant/tests/test_pool_rotation_roundtrip.py` | 引用原路径 | 同上 |

## 四、防复活约束

`AGENTS.md` Never 第 7 条: **严禁复活已归档的废弃模块。**
`code_check.py` 已有断言兜底 — 若有人把文件搬回 `quant/run_real.py`, 门禁会直接 FAIL。

## 五、关联

- `T-OPS-18` — 本归档是该工单的第 ② 段 (第 ① 段 `hl/__init__.py` 拆分见 commit `d1cf362`)
- `T-OPS-28` — `quant/trading/` 闭包外模块的退役判定 (另立, 依赖 `T-OPS-19` 正名, **未取得
  用户确认前不动代码**)
- `T-OPS-25` — 同批发现的官方基准符号归一化失效 (已修复, 0 笔 → 76 笔)
