# Parquet 输入身份预审（codex）

- 审阅时点：2026-10-15 16:00:24 UTC（北京时间10月16日）。
- 主干：0a351482c69ab0fc23c29ed7a8aa94a8638edb2d。
- 候选：agy/T-BT-20261015-parquet-input-identity@1a17cc53452e9092ced2c89ce224f837423e88b4。
- 结论：主要缺陷修复方向正确，缺证据处理仍需返工；不是主干合入验收。

## 已验证范围

独立工作树基于主干，只取候选storage.py和新测试；未改候选工作树。新增六项测试独立运行6 passed/10.15s，无跳过。命令：

```bash
PYTHONDONTWRITEBYTECODE=1 /home/man_shan_ji/xnlh-venv/bin/python -m pytest -q -p no:cacheprovider quant/tests/test_parquet_input_identity.py -rs
```

以下探针通过真实引擎、save生成基准，再仅改私有实验库中的审计字段，比较两份同样缺证据的记录。它证明比较器的证据校验漏洞，不证明正常engine会生成这些损坏字段。合成源只在scratch私有目录中创建，未读写生产。

## 必须返工的三项

1. **R1：混合源空帧摘要被SQLite SHA兜底**。storage.py identity跳过catalog；只在没有物理ohlcv源时拒绝空帧。真实基准同时有SQLite和catalog，两份记录删除实际行情帧记录后仍comparable=True。不能拿可能未被消费的SQLite文件签名证明Parquet内容相同。至少catalog存在且帧证据缺失/无效时返回False和具体缺口；补混合源反例。
2. **R2：存在但缺摘要的WAL被等同于无WAL**。wal={'path': ...}两边均被转成None，仍True。区分未记录WAL与记录了WAL但缺签名；后者拒绝比较。保留合法没有WAL的快照和合法WAL签名比较。
3. **R3：非空code字典不等于有效代码证据**。仅code={'installed_quant_rs': None}通过。核对实际Python源摘要是否存在/有效；允许正常code_manifest中installed_quant_rs为None（后端未安装），不得因此拒绝全部纯Python记录。不要求新增构建系统或任意扩大历史格式迁移。

新增六场景仍需保留；场景5补保存后的实际费率不同断言，避免以后退化为同参数自比较。删重复的场景6f末尾断言即可，不做无关重构。

## 非阻塞待明确范围

把整个消费帧字典作为身份，可能保守拒绝改变选池参数后消费标的集合不同的实验。当前未独立动态验证这项，不列为已证实阻塞，也不要求本单扩建全catalog索引。先声明保守比较边界；若要支持此类比较，需可信共同输入证据，不能简单忽略不同key集导致另一次假可比。

## 后续与边界

agy按R1-R3最小返工，定向验证后提交原分支并给出完整SHA/差分。先交codex检查这些修订；通过后再跑最终全量门禁。本轮未跑全量、未合main、未访问生产。原报告写的基线完整SHA与git rev-parse不符，应更正为本报告基线。

## 独立探针源与输出

在候选storage.py与测试文件的精确副本上执行；其他源码来自主干，候选其他业务源码未变。PYTHONPATH需同时包含仓库根与quant，以兼容现有config导入。

```bash
PYTHONPATH=.:quant PYTHONDONTWRITEBYTECODE=1 /home/man_shan_ji/xnlh-venv/bin/python scratch/identity_probe.py
```

```python
import copy
import json
import os
import runpy
import sqlite3
import tempfile
from pathlib import Path

with tempfile.TemporaryDirectory(dir='scratch', prefix='identity-') as temp:
    root = Path(temp).resolve()
    os.environ['XNLH_DATA_DIR'] = str(root)
    os.environ['PYTHON_DOTENV_DISABLED'] = '1'
    with sqlite3.connect(root / 'hyperliquid_1h.db') as conn:
        conn.execute('CREATE TABLE sentinel (x INTEGER)')
    helpers = runpy.run_path('quant/tests/test_parquet_input_identity.py')
    helpers['_create_synthetic_parquet'](str(root / 'catalog'), 'CRWV', 100.0)
    result = helpers['_run_single_symbol_backtest'](str(root / 'catalog'), 'CRWV')
    store = helpers['ExperimentStore'](str(root / 'experiments.db'))
    base_id = store.save(result, name='private-base')
    original = json.loads(store.get(base_id)['config_json'])
    outputs = []
    mutations = {
        'mixed_catalog_empty_frames': lambda p: p['data_manifest'].__setitem__('ohlcv', {}),
        'wal_present_without_digest': lambda p: p['data_manifest']['sources']['ohlcv'].__setitem__('wal', {'path': 'unknown-wal'}),
        'code_all_digests_missing': lambda p: p['data_manifest'].__setitem__('code', {'installed_quant_rs': None}),
    }
    for name, mutate in mutations.items():
        payload = copy.deepcopy(original)
        mutate(payload)
        for suffix in ('a', 'b'):
            helpers['_insert_raw_experiment'](store.db_path, name + suffix, json.dumps(payload))
        comp = store.compare(name + 'a', name + 'b')
        outputs.append({'case': name, 'comparable': comp['comparable'], 'note': comp['comparison_note']})
    print(json.dumps({'sources': list(original['data_manifest']['sources']), 'base_self_comparable': store.compare(base_id, base_id)['comparable'], 'probes': outputs}, ensure_ascii=False, indent=2))

```

```json
{
  "sources": [
    "ohlcv",
    "catalog"
  ],
  "base_self_comparable": true,
  "probes": [
    {
      "case": "mixed_catalog_empty_frames",
      "comparable": true,
      "note": "输入快照、代码与回放时间口径一致；策略参数差异见配置。"
    },
    {
      "case": "wal_present_without_digest",
      "comparable": true,
      "note": "输入快照、代码与回放时间口径一致；策略参数差异见配置。"
    },
    {
      "case": "code_all_digests_missing",
      "comparable": true,
      "note": "输入快照、代码与回放时间口径一致；策略参数差异见配置。"
    }
  ]
}

```


## 返工复核通过（codex；2026-10-15 16:27:21 UTC）

- 对象：agy@ef06eb9；基线仍0a351482c69ab0fc23c29ed7a8aa94a8638edb2d。
- 独立工作树取候选storage.py及新增测试精确副本；重跑本文原探针，基准自比较True，R1/R2/R3均False且原因准确。新增六项独立测试6 passed/8.96s、无跳过；包括落库费率0.0005与0.01的差异断言。
- 静态交叉复核确认限定三项已修。本轮未重跑agy所报54项，不将其当独立复测。
- 非阻塞文案校准：实现对源码摘要只校验字符串类型与64字符长度，不校验十六进制字符集。agy报告应改成“64字符摘要字符串”，勿声称已做十六进制格式校验。
- 下一步：agy先校正文案，再在最终候选跑一次全量code_check.py --full，保留完整输出、退出码、候选SHA与跳过原因，交codex最终验收。尚未满足主干合入门禁，不自行合main，不操作生产。保守选池比较边界继续保留，不增加新平台。

独立探针输出：

```json
{
  "sources": [
    "ohlcv",
    "catalog"
  ],
  "base_self_comparable": true,
  "probes": [
    {
      "case": "mixed_catalog_empty_frames",
      "comparable": false,
      "note": "输入、代码或时间口径不同/缺少签名（缺口: 列存行情缺少标的帧摘要）；差值仅供查看，不能直接归因于策略改进。"
    },
    {
      "case": "wal_present_without_digest",
      "comparable": false,
      "note": "输入、代码或时间口径不同/缺少签名（缺口: 物理数据源 ohlcv 的 WAL 记录缺少 sha256 摘要）；差值仅供查看，不能直接归因于策略改进。"
    },
    {
      "case": "code_all_digests_missing",
      "comparable": false,
      "note": "输入、代码或时间口径不同/缺少签名（缺口: 代码签名缺少 Python 源码文件摘要）；差值仅供查看，不能直接归因于策略改进。"
    }
  ]
}

```
