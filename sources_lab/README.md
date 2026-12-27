# R5 · 历史一致预期来源核验

[交互对照页](output/index.html) · [摘要和数据来源](output/manifest.json) · [特斯拉按发布日期](output/tesla.csv) · [25 家 EPS 回看](output/trends.csv) · [按观察日标签](output/speb.csv) · [按预测期末](output/xia.csv)

这是 2026-12-17 本机完成的一次来源调查。仓库版本、网页快照和公司公告分别保留。未改变 R4、F2、云端、定时任务、投资组合或模型。没有将来源间的数字连成一条曲线。

## 可以回答哪些问题

- [Tesla IR](https://ir.tesla.com/press-release/earnings-consensus-third-quarter-2026) 四期公告都有 FY2026 全年一栏。按公告日期排列。提取年列的均值、中位数、离散度及该字段的有效输入数。不同期及不同指标的覆盖会变化。没有分析师身份级变动记录。财务金额照录表内数字，股东每股收益按美元/股。资本支出保留原表符号，FCF 直接取原表，在样本数不一致时不能用均值强行拼接。各公告为卖方汇总，管理层未为预测背书。可手工核对历史预期变化，缺少原始版本档案和盘中时间，不自动回填历史。
- [GNG Research](https://www.gngresearch.com/stock/NVDA/forecast/) 是公开展示页。按财年截止日匹配 EPS 主表和回看表，核对 25 家公司、两个预测期。30 日修订次数按页面原字段记录，不能解释成净上调人数或修订比例。没有该期统计时留空。90 日变化从可见数字直接相除，基数非正时留空。展示精度与上游内部精度不同，复算与网页百分比可能存在差别。页面只注明日期和一致预期，未核实 GAAP 属性。过去 7/30/60/90 天的值是单个页面回看，不能伪造过去各日抓取记录。
- [speb/financial-data](https://huggingface.co/datasets/speb/financial-data) 取 613d9c1 版，数据卡列 CC BY 4.0。仅在相同代码、日期、相对年度及美元口径下核对趋势表和预期表，0y 与 +1y 各自保留。来源日期不是单独验证的首次公开日期，且滚动标签不能固定到披露财年。stock_earnings_history 是历史季度实际与预期对照，不能充当逐日修正。保留差异，不给无依据的值设容差。
- [Joshua-Xia/yahoo-finance-data](https://huggingface.co/datasets/Joshua-Xia/yahoo-finance-data) 取 43355b8 版，数据卡列 ODC-By。仓库标为从 defeatbeta 复制。report_date 结合年度和季度字段当作目标期末使用。缺少能证明逐行可见日的字段。查询时 [原仓库](https://huggingface.co/datasets/defeatbeta/yahoo-finance-data) 的主分支接口只返回一条压缩历史后的提交，当前目录没有上述两张预期表，不能据此推断此类历史从未存在。仓库声明不代表底层数据拥有相同的再分发授权。保留本地研究，不重新发布数据。
- [不绕得财报](https://www.broadinvestor.cn/) 的 NVDA 案例用于审查二次整理的财务指标。简报日期、原始年报日和采集时间各自独立。营收、净利润和经营现金流取同期 SEC Companyfacts。分部收入按 [10-K](https://www.sec.gov/Archives/edgar/data/1045810/000104581026000021/nvda-20260125.htm) 的 Revenue by specialized markets 表复算。未在所查公开页面验证到带历史可见日的批量分析师预期下载。
- [TickerLake](https://github.com/AndrewFSee/TickerLake) 的分析师采集模块可以参考。代码提供采集方法，不能把经纪商评级历史按盈利预期序列使用。

## 证据与复现

五张 Parquet 表按版本固定到提交 ID，用仓库文件树 LFS SHA-256 和大小逐一核对。哈希只能证明文件一致。缓存原件在 cache/public_history 下。GNG 和 BroadInvestor 保留网页与接收时间。直接下载 Tesla IR 与 SEC 10-K 时服务器返回 403。通过公开网页读取并核对指定表，数值摘记和链接保存在 [evidence.json](evidence.json)，未获得这五份原始网页的全文字节，摘记哈希仅校验本地摘记。SEC Companyfacts 另有已核验本地原件。

本机同批次复核用项目根目录下的以下命令。DuckDB 1.5.6 单独放在 cache/public_history/libs 中，不改生产依赖。历史报告基于本次保存的原件。若另行收集，请使用新的日期目录，不要覆盖当日归档。

~~~powershell
.\.venv\Scripts\python.exe -X utf8 -m sources_lab.run
.\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests -p test_sources_lab.py
node tests/sources-lab-ui.cjs
~~~

sources_lab.public 用于公开目录探查和原件存档，sources_lab.fetch hf 用于固定版下载，sources_lab.repo 记录原始数据项目的版本列表。每份公开输出都仅用于证据核对。任何时间戳不完整或财年无法确认的记录不得进入回测。
