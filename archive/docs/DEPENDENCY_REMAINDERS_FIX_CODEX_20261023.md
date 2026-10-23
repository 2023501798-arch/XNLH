# Rust剩余依赖安全修复 — codex — 2026-10-23

## 结果与范围

用户“继续下一个修复”，从最新origin/main4139887建立独立分支；不包含EF-02候选dc39f8a。仅更新quant-pyo3依赖声明及Cargo.lock，增加无数据依赖的Python边界回归；Rust业务源码、策略/风控、公开函数声明与参数未改。现有研究环境扩展不覆盖；新wheel在隔离目录测试。

| 原告警 | 原版本 | 本次版本 |
|---|---|---|
| RUSTSEC-2025-0020 / 2026-0177（PyO3） | 0.22.6 | 0.29.3 |
| RUSTSEC-2026-0340 / 0338 / 0343（quinn-proto） | 0.11.17 | 0.11.18 |

用同一份新获取并固定commit的官方RustSec库、cargo-audit0.22.2，主干原锁5项/退出1，修后漏洞列表0项/退出0。保留--no-fetch/--no-yanked：结论为该固定公告库的漏洞检查，不含注册表yanked检查，亦非所有生态零风险；工具/库/锁完整摘要与原始JSON见同名证据文件。没有增加ignore或修改审计断言。

## 依据与可达性

- [PyO3字符串边界公告](https://rustsec.org/advisories/RUSTSEC-2025-0020.html)修复门槛0.24.1；[线程安全公告](https://rustsec.org/advisories/RUSTSEC-2026-0177.html)修复门槛0.29.0。因此不以0.24.x冒充两项均修，采用已发布[0.29.3](https://github.com/PyO3/pyo3/releases/tag/v0.29.3)；对照[官方迁移指南](https://pyo3.rs/v0.29.0/migration.html)，现有Bound/pyfunction入口无需业务适配。
- 三项QUIC公告[0340](https://rustsec.org/advisories/RUSTSEC-2026-0340.html)、[0338](https://rustsec.org/advisories/RUSTSEC-2026-0338.html)、[0343](https://rustsec.org/advisories/RUSTSEC-2026-0343.html)均由0.11.18覆盖。默认及全workspace本地feature树未激活quinn-proto；仍修锁文件，不把未激活当已修。
- PyO3只由quant-pyo3依赖，xnlh-real不使用。升级前/后真实cargo tree -p xnlh-real归一工作树根路径后逐字相同。没有项目特定漏洞利用实测，不能根据未见直接调用断言旧库安全。

## 锁文件与构建

PyO3五包及target-lexicon更新、删除其不再需要的indoc/memoffset/unindent，quinn-proto补丁更新。解析器曾改写tempfile的getrandom依赖边；检查原crate声明范围>=0.3,<0.5后恢复旧边，cargo metadata --locked --offline验证有效，最终无该无关差异。

同版本编译器/CPython3.12构建新wheel并安装到私有candidate-site；最终锁重新构建并核对wheel内.so与测试文件摘要一致。初轮因未缓存quinn包而离线metadata失败，显式下载后通过，保留失败记录。未修改venv已安装扩展；新.so为cbcfffb182475bf23fd9532ad3eddefe54fa0a7fa25cb46a66ad1dfc33a2fb85。wheel与摘要交付，不代表当前研究环境已切换。

## 验证与证据边界

- workspace cargo check、quant-pyo3 clippy(-D warnings)、fmt检查通过；quant-pyo3自身Rust单测/文档测试均0项，不把它当行为证明。
- 新增8项无历史数据依赖回归：多空/单分辨率/双分辨率有真实成交的正控、权限关闭无成交，以及非有限价、坏时间、长度不匹配、损坏JSON必须抛明确Python错误；与已有PyO3加速测试合计13通过。
- 两个独立进程加载原扩展和隔离新扩展，10组JSON输出直接相等，没有数值舍入或字段白名单：8组单/双分辨率多空/权限开关（交易及完整净值曲线）、1组滚动无门禁汇总、1组原始滚动接口缺运行门禁窗口的显式拒绝。滚动汇总不是逐交易/完整曲线的高精度证明；已有Python桥门禁测试提供另一路兼容覆盖。
- 原扩展SHA前后不变；网络隔离的对照不连接交易所。只在WSL CPython3.12验证，不声称Windows或free-threaded Python兼容已验收。
- 本批不改当前实盘编译依赖树，故门禁复用此前已绑定源码/摘要的real7cb907e3、opsd8df08e5及backtest742dd774；全量Python流程明确将新candidate-site放在PYTHONPATH，并先硬核验实际加载.so摘要。不能用旧扩展版本标签1.0.0证明已加载新构建。
- 固定6ff4c0b全量13/13，直接收据见末节；所有临时运行器、失败输出、模块摘要及输入来源归档同名JSON。codex自审，无独立子Agent。

## 交付限制

未合main、未部署/重启、未连接生产或读取生产库、未替换现有venv扩展，不改Go/Python系统CA/nginx等独立事项。合入后若要让本地研究环境实际使用补丁，仍需安装本次wheel；仅改锁不会替换已安装.so。EF-02仍为独立核心引擎候选，不在本批重复合入。


## 最终直接收据与本地切换边界

- 受测业务6ff4c0b606a96593ca3fba90157a6455c10abc4f；2026-10-23 04:46:23–04:49:07 UTC，全量13/13 PASS、直接proc_returncode=0，外部164.083s（门禁163.77s），TESTS504通过/5跳过。跳过部分不标通过。
- 原始log SHA256：5dba473550575536ce866df96d4d074758a014ca1113ecee6c86c10815d938b4；完整输出及直接收据已归档。全量入口硬核验加载cbcfffb1新扩展，原三库/私有行情以及现用旧扩展摘要前后不变。
- wheel保存在 /mnt/d/XNLH/scratch/dependency-remainders-20261023/wheels/quant_pyo3-1.0.0-cp312-cp312-manylinux_2_34_x86_64.whl ，SHA256为5bc5c6eebe3b16f57fb128dc69f1c7ba5a248d46348ff72019bbfa69c116ebf0。
- **尚未执行**：合入后的本地研究环境切换。届时先留存当前quant_rs包及distribution元数据，再使用WSL解释器安装本wheel（禁访问索引/依赖漂移），新Python进程核对已安装.so为cbcfffb182475bf23fd9532ad3eddefe54fa0a7fa25cb46a66ad1dfc33a2fb85并运行上述13项定向回归；仍不是服务器部署。
- 本分支不包含EF-02。若先合EF-02，需将本依赖候选接到新主干并复核最终组合，不能将本次门禁当成未执行的组合验证。本轮没有合入/生产操作或现用环境替换。
