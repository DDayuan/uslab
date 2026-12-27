# A · 美股基本面研究

[离线研究台](output/index.html) · [预先写下的实验方案](PROTOCOL.md) · [公司表](output/companies.csv) · [因子回测](output/validation.csv) · [资金曲线](output/nav.csv) · [数据来源](output/manifest.json)

本地独立研究，用浏览器打开 index.html 即可。现行估值、原有云端报告、定时任务与交易接口都不会读取本目录。研究台没有券商接口。持仓比例、报价和前瞻预期都有各自的时点，页面内的个人情景不保存。无需模型训练。

## 怎么看

1. 选公司，先看最弱的名次，回到原始财报核对分子和分母。原 25 家有业务说明、风险假设、管理层披露和公开预期。新增 8 家用于覆盖率与敏感性检验。原池和扩池独立计算。季度和年度同比的观察跨度不同，财报季错开会影响横向比较。
2. 用历史数据检验单个指标。Rank IC 衡量指标与后续收益的排序关系。先算月度值再等权平均，不足两个有效样本或没有排名差异时不计。每个持有期只从已结算月份取样。行业对照只消除各组平均排名，未控制规模、贝塔和交易特征。非重叠均值从首个有效月顺次取下一段，不代表统计独立。每个结论都要看扩池、后段和缺口。原始高低方向从不按事后结果翻转。
3. 组合以当时能看到的申报重新排名。清单由当前样本反推，存在幸存者偏差。现金流在两项中重复出现。年化按实际经过天数复利，最大回撤按美元复权净值的收盘高点和之后低点计算。交易额包含首次投入。SPY 是补充参照，同池等权更方便观察选股效果。表内未考虑税费、滑点、换汇和实际成交限制。
4. 个人试算仅按自行输入的股票占比每月再平衡，现金部分零利息。20% 只作为用户给定的回撤目标。账户仓位、买入价、未来回报及合理价值都不从实验排名自动生成。假设发生变化时要重新审阅。

## 重跑

从 uslab 目录执行。默认选最新有 manifest.json 的批次，源文件不全或者摘要异常会报错。第二行精确复现首次分析，第三行重新采集再分析，按需选择一行。

~~~powershell
.\.venv\Scripts\python.exe -X utf8 -m fundamentals.run
.\.venv\Scripts\python.exe -X utf8 -m fundamentals.run --batch 20261218T131205155439
.\.venv\Scripts\python.exe -X utf8 -m fundamentals.run --collect
~~~

运行新批次前准备好 SEC_USER_AGENT，使用可联系的真实身份信息。原件在 cache/fundamentals 下按批次保留，输出在 fundamentals/output。重新运行会更新本地报告。当前研究依赖已核验的 cache/tech/20261216T002545-retry 和 sources_lab/output 中的 R5 文件。首次运行日期为 2026-12-18。R5 的 90 天 EPS 回看截至源页面标示日期，重抓行情不会改变旧的 R5 快照。管理层资料来自 forward/inputs，需单独核对新公告。美光 12 月 17 日的[公告](https://investors.micron.com/news/press-release/2026/Micron-Technology-Inc--Reports-Record-Results-for-the-First-Quarter-of-Fiscal-2027/default.aspx)只补作人工复核注记。首批核验后没有承诺自动更新指引。

## 数据核对

- [SEC Companyfacts](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) 按 accession、会计标签和日期匹配。沿用项目中 160 天的财报时效核验规则和年季报期间匹配规则，超期单列。月末只用该日前申报。当前下载的历史申报可能受上游事后更正影响，无法还原每个交易日当时的原始数据服务。
- 验证两份行情的交易日和正值。沿用原项目核对容差，收盘相对价差与日复权收益差均不超过 0.001，末日两份收盘价绝对差不超过 0.011 美元。历史批次复核比较重合日收益。此为异常检查，无法证明源数据绝对正确。若已超出免费五年窗口，需先归档核对重合区间，当前脚本会中止。不会自动改用短样本。
- [Stock Analysis](https://stockanalysis.com/stocks/nvda/forecast/) 的当期和次期预期按页面日期与接收日期分开记录。营收增长直接相除，未封顶。跟踪现金流、利润、营收和 EPS 的口径差，不能把调整后 EPS 当成 GAAP 结果。[GNG 回看资料](../sources_lab/README.md)单列，未用于历史选择。经营现金流不等于自由现金流。固定资产支出缺失时不以其他科目填充。
- factors.csv 为逐公司月末输入和已实现收益，monthly.csv 为逐月相关性，weights.csv 为交易目标比例，annual.csv 为一年窗口，seasonal.csv 为营收预测误差。另有看到首次结果后追加的单公司剔除检查 exclusions.csv。它重算整个历史，不是某只股票直接贡献的分解。所有敏感性结果都不参与排序。

## 回归测试

~~~powershell
.\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests
node tests/fundamentals-ui.cjs
~~~

测试根据原始行情和权重逐日独立重建全部净值，核验财报可用时点、预期原值、缺失值、同分处理、机构增速变化、页面数据一致性以及个人输入隔离。
