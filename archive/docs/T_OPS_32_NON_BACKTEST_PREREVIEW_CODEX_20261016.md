# T-OPS-32 非回测路径报告预审（codex；2026-10-16）

- 对象agy@a5d8ab9f6682a64f2293d39b50f70866fd5c9582，基线main@4244367。
- 结论：不接受“所有非回测路径全局控制、无串库风险、总项证据完整可关闭”。保持不搬目录、不拔软链，但路径事实与结论需校准；本轮只返工核查材料，不授权业务修复或生产动作。

## R1：路径矩阵必须与真实分支一致

1. `quant/universe/config.py:30-39`：环境目录内hyperliquid库不满足_valid_db时，只要quant/data候选有效仍会跨目录回退。下面真实解析函数+模拟文件存在性探针复现。是解析分支证据，未查询库数据、未证明生产串库事故。
2. `quant/dashboard/app.py:1459-1463`：先_data_dir/hyperliquid_1h，再模块相对quant/data/hyperliquid_1h，再stock_perp。报告写成_data_dir/stock_perp漏掉回退链。不能以交易库/alpha受环境控制推断所有消费方严格隔离。
3. `quant-go/pkg/ops/db_diag.go:72-76`：hl路径固定cfg.ProjectRoot/quant/data/hyperliquid_1h.db，不走cfg数据目录。配置解析器不能代表所有Go命令消费者。
4. `quant-go/pkg/config/paths.go:105-107`的universe有dataDir/universe.db回退；`xnlh-ops main.rs`多个子命令默认绝对/opt/xnlh/quant/universe/universe.db，其他分支才查相对路径或dataDir。分开按子命令/override说明，不能笼统写始终同一物理契约。
5. `xnlh-ops detect_data_dir:356+`只有已存在的ENV目录才生效，再按data/quant/data有效库探测；不是报告所写ENV>/opt默认>data。修正Rust实际文件路径bins/xnlh-real、bins/xnlh-ops及行号。feed_watch真实路径quant/hl/feed_watch.py。

## R2：证据与探针

- 原报告JSON包含省略路径，未提供完整脚本/原始输出/退出码。归档实际执行脚本与结果，并注明哪些只是静态推导、哪些未验证。
- Python存在config.paths与quant.config.paths两套模块名及导入期常量；同进程reload一套模块不能证明另一套消费者重新读取了环境。用独立子进程在首次import前设置ENV核查正常/缺角色场景，不要求做全仓测试或全量门禁。
- 上述例外留作已确认路径行为；是否属于应改的缺陷按入口契约/实际消费者分别判断。没有生产访问证据时，不推断生产正在串库或绝无风险。

## R3：保持现状与结项范围

- 不搬目录、不拔软链仍有效；理由是本轮范围与兼容成本，不是“数学上唯一最优”或“拔链必然双库同步”的证明。生产历史副本是两个不同行情实体，本地别名为一个实体，不能把本地单库双名描述成生产单写共享。
- universe.db含选池/评分/状态等持久业务事实，不能仅凭4.6MB称可丢弃缓存；库大小与运行状态均需来源时点，勿拿历史大小推当前。
- T-OPS-32总项先不打勾。可在把路径行为和保留例外列清后，以“核查结束、保持布局、已知回退/诊断路径另留状态”结束限定核查；不要求本单解决所有历史例外，也不因报告返工无限扩工程。

## 独立限定探针

主审只用私有scratch环境；真实quant/universe/config.py运行，mock只模拟旧目录候选存在且2048字节，无物理库写入或SQL。不是实盘/生产复现。

```bash
PYTHONDONTWRITEBYTECODE=1 /home/man_shan_ji/xnlh-venv/bin/python scratch/path_probe.py
```

```python
import json
import os
import runpy
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path[:0] = ['.', 'quant']
with tempfile.TemporaryDirectory(dir='scratch', prefix='selected-') as temp:
    chosen = str(Path(temp).resolve())
    os.environ['XNLH_DATA_DIR'] = chosen
    os.environ['PYTHON_DOTENV_DISABLED'] = '1'
    fallback = str(Path('quant/data/hyperliquid_1h.db').resolve())
    real_exists, real_size = os.path.exists, os.path.getsize
    def exists(path):
        return True if os.fspath(path) == fallback else real_exists(path)
    def size(path):
        return 2048 if os.fspath(path) == fallback else real_size(path)
    # 只模拟旧目录候选文件存在且>1KB；运行真实config.py路径选择，不打开任何行情库。
    with patch('os.path.exists', side_effect=exists), patch('os.path.getsize', side_effect=size):
        config = runpy.run_path('quant/universe/config.py')
    selected = config['_HL_1H_DB_PATH']
    assert selected == fallback
    print(json.dumps({'explicit_data_dir': chosen, 'selected_history_path': selected,
                      'outside_explicit_directory': not selected.startswith(chosen + os.sep),
                      'verification': 'real config.py; fallback filesystem presence mocked; no DB opened'}, ensure_ascii=False, indent=2))

```

```json
{
  "explicit_data_dir": "/mnt/d/XNLH-wt/codex-T-OPS-path-prereview/scratch/selected-5qcjvs8g",
  "selected_history_path": "/mnt/d/XNLH-wt/codex-T-OPS-path-prereview/quant/data/hyperliquid_1h.db",
  "outside_explicit_directory": true,
  "verification": "real config.py; fallback filesystem presence mocked; no DB opened"
}

```
