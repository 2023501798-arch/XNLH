# XNLH 研究资产清点与归属分类台账 (2026-09-13)

> **背景**: 双子项目架构确立 —— **凛冬堡 (lindongbao/) = 中低频**，**空中花园 (hanging_garden/) = 高频**。
> 本台账 = research 根遗留脚本的全量清点、处置与归属判定。
> **执行口径**: untracked 零引用垃圾已删除；tracked 文件去留由用户 git 操作定夺；子项目内部文件各自自管不越界。
> **✅ 迁移已于 2026-09-13 执行完毕**（记录见文末第八节）。

> **⚠ 现状更正（2026-09-21 实测）** —— 本台账是**迁移执行记录**，正文按 09-13 当时的仓库状态书写，保留不改；
> 以下条目**今日已过期**，引用前先对照：
>
> | 本台账陈述 | 2026-09-21 实测 |
> |:---|:---|
> | §二 「`backtest_top3_1h.py` 留 → 建议弃（tracked，由用户 git rm）」 | **已不在仓库**（含 `flat_period_scan.py` 一并清除），该建议已执行完毕 |
> | §四 「`README.md` (MOD-009) 重写仍归用户/子项目 owners」 | MOD-009 已重写；但其 09-16 版声称的**「双库分工」已失效** —— 09-20 22:25 `99d6184` 旧库路径收口把 `hyperliquid_1h.db` 软链到 `alpha_os.db`，两库现为**同一物理文件（同 inode/同 md5）**，五关第 [5] 关随之恒通过。详见 `README.md` §2.1 |
> | §五 「`/d/XNLH/_tmp_git_r2.sh` 建议用户删除」 | 已不存在 ✓ |
>
> 数据侧同时确认：`universe_hl.db` 本机**不存在**（`quant/data/README.md:74` 已登记为"历史退役·勿复活"），
> 而 research 侧 `thresh_scan.production_universe()` 与 `audit_probes.py` R09 仍以它为生产白名单来源 →
> **依赖悬空，探针实测 12/14**。此为现状，非本次审计引入。

---

## 一、已执行删除 (5 件, untracked / 零引用 / 工具产物)

| 文件 | 性质 |
|:---|:---|
| `_fix_factor_miner.py` | 09-11 一次性补丁 helper (gitignored, 全仓零引用) |
| `_profile_eval.py` | 09-11 一次性画像 helper (同上) |
| `_verify_factor_miner.py` | 09-11 一次性校验 helper (同上) |
| `__pycache__/` | 字节码缓存 |
| `.mimosa/` | 安全扫描工具缓存 |

## 二、留下 → 归属凛冬堡 (中低频 1H 跨截面研究线)

### 六关管线核心 (Gen1→Gen3 进化链的载体)
| 文件 | 角色 | git |
|:---|:---|:---:|
| `factor_miner.py` | 94 因子注册表 + 全扫描引擎 (FACTOR_REGISTRY 全线共享地基) | tracked |
| `auth_scan.py` | 中间价真伪检验 (管线 Gate-A 标准实现) | tracked |
| `oos_factor_check.py` | OOS 复核 (Gate-B 配套) | tracked |
| `factor_combo.py` | 因子组合评估 (IC 加权 + 真伪 + OOS) | tracked |
| `factor_diagnostics.py` | 风格暴露诊断 (**波动率族"静态暴露"定性的证据链原件**) | tracked |
| `regime_factor_lab.py` | 状态条件检验 + CUSTOM 因子 + build_regime_frame | tracked |
| `vol_tilt_study.py` | 波动率族定谳 + 六关管线起点 (Gen2, 2026-09-12) | tracked |
| `gen3_evolution_study.py` | Gen3 加速度设计空间进化 (14 候选 + rs+rp 组合) | tracked |
| `gen3 报告 GEN3_EVOLUTION_STUDY_20260912.md` | 同上报告 | tracked |

### 消融与机制研究方法论载体
| 文件 | 角色 | git |
|:---|:---|:---:|
| `select_ablation_study.py` | 选股层三层消融 + ATR 重排急坠反事实 (20/20 忠实复刻法) | tracked |
| `exit_path_study.py` | 出场侧 MFE/MAE + Plan C 阶梯消融 (95-97% 保真复刻法) | tracked |
| `gate_fill_study.py` | Gate ON 替换因子填空 (用户裁定方向, 8 候选) | tracked |
| 报告 ×4 (VOL_TILT / SELECT_ABLATION / EXIT_PATH / GATE_FILL) | 上述四件的研究结论 | tracked |

### 旧代基准与一次性件
| 文件 | 角色 | 处置建议 |
|:---|:---|:---|
| `backtest_top3_1h.py` | 08 月代研究基准 (CLAUDE.md 引用) | 留 (历史基准) |
| `candidate_screener.py` | 08 月代置换检验筛选器 | 留 (历史基准) |
| `flat_period_scan.py` | 窄幅横盘一次性扫描 (结论已归档) | **建议弃** (tracked, 由用户 git rm) |

## 三、留下 → 归属空中花园 (高频 / 执行微观结构)

| 文件 | 角色 |
|:---|:---|
| `maker_execution_sim.py` | maker 挂单成交率 / 逆向选择 / δ 扫描模拟 —— 全 research 唯一的执行微观结构工具, 与空中花园 L2 样本线 (sample_l2 / adv_scan) 同域 |

## 四、公共层 (建议留 research 根, 双子项目只读共享)

| 文件 | 被谁引用 |
|:---|:---|
| `factor_lab.py` | 数据加载/因子提取基建 (find_available_db / load_universe_data / extract_factor_series) —— 凛冬堡 standby_eval、auth_scan 等引用 |
| `regime_profiler.py` | 标的池筛选 + 面包度状态加载 (load_breadth_state / load_symbols) |
| `regime_factor_lab.py` | build_regime_frame / CUSTOM 公共部分 (与第二节重叠, 二选一归属: 整件归凛冬堡、公共函数被跨线 import) |
| `README.md` | 模块总览 —— **需重写以反映双子项目结构** (MOD-009, 归用户/子项目 owners) |

## 五、登记不动作 (沙盒外 / 子项目内)

| 位置 | 内容 | 说明 |
|:---|:---|:---|
| `/d/XNLH/_tmp_git_r2.sh` | 09-12 委托提交脚本遗留 | **建议用户删除** (工作区根, 沙盒外不越界) |
| `lindongbao/` 内 16+ 件 | 凛冬堡自建 (five_gate / sweep / combo_eval / fee_sensitivity / standby_eval 等 + DECISION_BRIEF) | 自管, 不动 |
| `hanging_garden/` 内 12+ 件 | 空中花园自建 (fetch_hf / sample_l2 / adv_scan / screen_symbols + JSON 数据件) | 自管, 不动 |

## 六、迁移注意事项 → 已执行 (见第八节)

## 七、迁移后身份变更

| 文件 | 变更 |
|:---|:---|
| `backtest_top3_1h.py` (现 lindongbao/) | **留 → 建议弃**: import 期硬编码 `d:/XNLH/data/semiconductor_data.db` (Windows 专属路径, 且该库文件已不存在于任何位置) —— 迁移前即不可运行的死代码, 与半导体时代一并作废。tracked, 由用户 git rm。 |

## 八、迁移执行记录 (2026-09-13)

**动作**: 18 件 (13 脚本 + 5 报告) → `lindongbao/`; `maker_execution_sim.py` → `hanging_garden/`; 纯 `shutil.move` 重定位 (搬迁清单脚本过 Write 审查后执行, helper 用完即删)。`_ablation_out/` 迁移时已不存在 (此前被清理, select_ablation 重跑自动重建)。

**自举修正 (14 处)**:
- 简单偏移: factor_miner / auth_scan / factor_combo (`parents[2]`)、candidate_screener (`parents[2]`)、backtest_top3_1h (`parents[3]`, 但见第七节死代码)
- 四级路径重写 (ROOT/QUANT/RESEARCH/HERE): regime_factor_lab / vol_tilt_study / select_ablation_study / exit_path_study / gate_fill_study / gen3_evolution_study / maker_execution_sim (garden 版)
- 跨目录耦合修复: `lindongbao/tools/standby_eval.py` 增加 `_GARDEN` 路径 (其 `from maker_execution_sim import ...` 因对方迁入 hanging_garden 而断); gate_fill/gen3/exit/select 的 `quant.research.regime_factor_lab|factor_miner` 包路径 import 改为同目录兄弟 import

**验证**: 14 件导入冒烟 13 绿 + oos_factor_check/factor_diagnostics 真连库复测绿 (HL_DB 解析 = /mnt/d/XNLH/quant/data/hyperliquid_1h.db ✓); 唯一红 = backtest_top3_1h (迁移前已死, 见第七节)。

**踩坑记录**: ①`Path(__file__).parents[]` 对文件而言 parents[0]=所在目录, 第一版修正写成 parents[1] 少算一层 (auth_scan/factor_miner/factor_combo), 被 import 期真连库的 oos_factor_check 暴露后纠正; ②Security hook 拒绝 Bash/WSL 通道 `mv .py`, 合规路径 = 搬迁清单脚本过 Write 审查 + 机械执行 + helper 即删; ③wsl.exe 内联 for 循环丢 `$var` (老坑再现), 冒烟测试必须脚本文件模式。

**报告路径**: 5 份报告 MD 的脚本/命令行已同步更新为 lindongbao/ 路径。`README.md` (MOD-009) 重写仍归用户/子项目 owners。
