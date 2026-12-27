# A 阶段 · 历史季度预期

本地研究于 2026-12-21 完成。仅研究原 25 家。没有改动交易建议、定时任务或模型。以下价格和盈利口径均不进入实盘。

- [逐期预期](output/quarterly.csv) 来自 [DoltHub](https://www.dolthub.com/repositories/post-no-preference/earnings)。按月取日志中同月有 EPS、销售两张表的最后一对日期，分别用 AS OF 和历史提交哈希读取。2023-02 至 2026-12 共 47 个月，末月只到 12 月 20 日。4,640 行含 10 条缺值。原池每月理论上每股四项，实际缺项见 [覆盖表](output/coverage.csv)。2025-04 和 2026-06 按原提交内两表 MAX(date) 确认观察日期。date 是表内日期，logDay 是提交说明日期，committed 是数据库日志时间，usableFrom 是跳过提交当天后的下一个美股交易日。提交时间不能证明首次公开、原始分析师身份、具体发布时间或数据商从未补录。
- [同财季比较](output/revisions.csv) 按股票、指标和目标期末精确匹配相邻批次，允许 Next Quarter 自然变成 Current Quarter。上年同期参考值变动或不可确认就跳过，非正基值不计算百分比。3,712 对中实际数值变化 2,193 对，覆盖人数变化 1,442 对。记录数不能当成独立期数或上调人数。未证实 EPS 属于 GAAP 或调整后，也没有完整的供应商拆股口径。营收按美国股票原表金额读取。
- [公告前候选](output/event_candidates.csv) 以 SEC 10-Q、10-K 的实际期末月份匹配供应商目标月份。季度结束后至定期报告提交日之间要求唯一 8-K 2.02 标记，报告日与申报日一致；特斯拉四个季度按另核的日期定位。只取 usableFrom 早于标记日的最近一组预期，跨拆股剔除。311 个候选覆盖 25 家，其中 233 个对上 10-Q 单季营收，未用 10-K 全年收入代替第四季。月末标签可能对应不同的财务截止日，8-K 也可能晚于首次公告，须复核后才可做惊喜度研究。没有计算投资回报。
- [Tesla 卖方预期](output/tsla_consensus.csv) 来自 Tesla IR 汇总的四个季度均值，GAAP 与非 GAAP 分列。实际值来自 2026 年第三季度比较表，只作后验对照。[NVIDIA 管理层指引](output/nvda_guidance.csv) 取官网 Outlook 的下一季营收，美元百万。三个已披露季度按 SEC 原财报复核，未披露季度留空。两个官网直连均未取得可归档整页字节，按可访问的网页逐项摘录，来源和日期见 [原文数字记录](issuer.json)。
- 历史整表来自 Hugging Face [EPS](https://huggingface.co/datasets/siddharthmb/stocks-earnings-eps_estimate) 和 [销售](https://huggingface.co/datasets/siddharthmb/stocks-earnings-sales_estimate)。原始 CSV 均通过 LFS SHA-256，提取各 20,810 行，日期共 449 个。2017-10-26 至 2026-01-25，仅作追溯。与 DoltHub 重叠 36 个日期，按股票、日期、相对季度和目标期末比较，3,554 条非空共识及其配套字段一致，10 条均缺共识。[核对结果](output/reconciliation.csv) 不能证明上游独立，不能将早年整表自动视作各日实时版本。

## 复算

在项目目录下按顺序运行。依赖现有本地原件、版本日志、缓存的 DuckDB 和项目虚拟环境。版本日志锁定在本次批次，不能自动滚动到未来。

~~~powershell
.\.venv\Scripts\python.exe -X utf8 -m vintages.build
.\.venv\Scripts\python.exe -X utf8 -m vintages.link
.\.venv\Scripts\python.exe -X utf8 -m vintages.compare
.\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests -p test_vintages.py
~~~

[校验清单](output/manifest.json) 对应本次本地原件收据与输出。原始版本和收据在 cache/public_history/candidateA。
