# T-OPS-32 Go 配置与同步落点修复

- 执行人：codex；基线c2c7fd37d13099a9d4e80ffcf7e066f4c4b368d4。
- 用户明确“按这两文件范围修”，授权a817832两业务文件与回归；不含合main、生产同步、部署、读生产数据库或路径角色扩展。
- 拟合入候选包含此前计划a817832的自身cherry-pick文档，不再单独合旧计划分支。

## 改动与生命周期

真实CLI先LoadConfigWithOptions，再传Config给诊断/面板/同步。
paths.go将所选目录解析放在原.env映射加载后，环境变量（存在性）>配置文件>未配置自动发现；显式值拒绝空白、NUL、已有非目录，规范化为当前工作目录下绝对路径，但不创建目录。显式目录交易账本缺失不再回退旧B；未配置兼容与universe项目优先/既有fallback保持。

sync.go仅把trading/alpha本地落点切到Config对应读路径，并在运输前拒绝空白/NUL本地目标。远端来源、SSH逻辑、备份/清理和universe项目canonical路径不改。没有新模块、import路径重写或目录搬迁。

配置/只读取证不造库；只有明确RunSync才创建落点父目录。传输前快照→本地临时下载→远端清理→SQLite完整性校验→按原选项备份→替换选中目标的顺序保留。下载/快照/坏库失败时旧目标保持，正式测试覆盖；不因此声称所有崩溃/备份失败/跨文件系统复制都安全。

## 验证与独立审查

先写正式反向用例，旧实现真实公共LoadConfig与RunSync失败；红日志保留scratch/go-config-batch2-red.log。RunSync测试PATH中仅有私有ssh/scp脚本，脚本不转发原命令，scp仅/bin/cp私有SQLite；无真实SSH/生产/凭据读取。配置测试在独立子进程user/mount namespace，用空文件隐藏绝对宿主.env、私有目录隐藏自动发现数据目录、空HOME。测试自动临时文件按Go t.TempDir清理。

第一轮绿检查因NUL不能设置OS环境变量在测试夹具处失败，并非产品解析失败；保留go-config-batch2-green.log，修正为通过真实ConfigFile加载NUL后green-v2通过，未放松拒绝NUL断言。

- 配置suite覆盖缺失/0字节/损坏/有效路径标记、file/env优先、相对路径、显式空值、NUL、非目录与未配置/universe兼容。此处有效标记不是数据库有效性证明。
- 同步suite驱动真实RunSync→SSHRunner→exec，覆盖trading/alpha/universe/all/默认、旧目标备份、快照/下载/损坏SQLite失败保持、临时及远端fixture清理、默认布局和非法Config落点。
- 独立审查后补TestConfiguredSyncReadback：真实LoadConfigWithOptions→RunDBDiag前态→RunSync假传输→RunDBDiag后态，覆盖missing/zero/corrupt/valid/config_file五场景；B库及下载fixture前后SHA不变，所选目标与fixtureSHA一致。
- 全Go包go test -race -count=1 ./...、go vet ./...通过（新增读回用例晚于首次全包验证，后续定向race/最终门禁覆盖它）；原始直接退出码记录在scratch/go-config-batch2/go-race.json、go-vet.json。
- go-reviewer与code-reviewer独立只读审查；不重复声明未实际执行的staticcheck（未安装）。

## 保留边界

主干既有sync备份失败仅WARN、跨文件系统复制非原子、SSH来源未统一cfg等没有在本批改变；不把本批目标路径修复称为整个同步系统无风险。同步all仍逐目标执行，不是跨库事务。本批不碰Rust入口/Python导入建目录/软链物理布局、Q1/L3或真实通知送达。

未连接生产，未读生产库，未运行真实同步；没有修改策略/风控/选池职责与规则文件。尚未部署。本文件后续追加最终源码SHA及全量原始收据；未通过的阶段不写成已通过。
