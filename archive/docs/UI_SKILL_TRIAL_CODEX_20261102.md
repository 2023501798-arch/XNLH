# frontend-design / webapp-testing 本地试用 — codex / 2026-11-02

按user“新增的六个技能…所以试一试”，选择与面板最相关的两项试用；未把六项全部套用到项目。正式UI重做尚未开工，原面板及前后端源码、业务与生产均未改动。

本地小样：D:/XNLH/scratch/skills-ui-trial-20261102/preview.html；对应desktop.png/mobile.png/narrow.png和desktop-detail.png。页面显式标注演示数据，未接实时账户、行情、生产或交易所。保留现有壁纸，以浅色、较清晰文字重排账户、交易时钟与成交记录；没有新增运行服务信息区。

设计先记录色板、字体、布局与约束，浏览器截图自查后增大表格文字并分开账户标签/数值。预览支持盈亏筛选、标的搜索、无结果提示、原生dialog详情、Escape和焦点返回。小样的时窗说明仅作本地示范，既有面板说明仍随未来UI重做发布，不单独上线。

验证遵循webapp-testing的真实浏览器路径：WSL基线Python调用隔离安装的Playwright，通过CDP控制独立profile的本机Windows Chrome headless。1440/390/360三种宽度下初始8行、盈利5行、亏损3行；大小写搜索、空结果、详情数值、Escape/焦点恢复与键盘导航通过；无横向溢出、无控制台错误、页面无外部HTTP请求。第一轮截图后文字微调，最终轮仍通过；结果仅代表此静态小样，不代替现有面板或生产回归。

本机测试工具隔离在scratch/skills-ui-trial-tools，没有修改XNLH虚拟环境或依赖清单。浏览器已关闭；独立profile及用完的临时测试脚本清理，原样测试源码和页面源码作为文本保存在本目录，用户可继续打开本地HTML看效果。不跑代码合入全量门禁，不合main、不发布、不启用子代理。
