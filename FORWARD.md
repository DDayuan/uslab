# F2 · 可核验预期与证据边界

自 2026 年 12 月 16 日起，F1 及此前的选股、估值和仓位结论全部撤回。长期约束见 [AGENTS.md](AGENTS.md)。[本机入口](http://127.0.0.1:8765/forward) 和[私有云端](https://hengyuan-research-82n6.lovablekookaburra256.chatgpt.site)各自显示最近核验日期。双击 [start.cmd](start.cmd) 启动。

## 如何阅读

- [最新报告](forward/output/index.html)列出 25 家，按代码排列。每家公司单独展示收盘价、公司指引、SEC 申报、机构汇总、历史营业收入和核验时间。查看[逐财年 CSV](forward/output/forecast.csv) 或[完整 JSON](forward/output/report.json)。
- 机构数据来自 Stock Analysis 展示的 S&P Global 汇总。首个预计财年直接转录收入、营业利润、净利润、自由现金流和每股收益，次年直接转录公开摘要中的营收和每股收益。第三个财年尚无可靠免费字段。空白代表未取得。调整后的每股收益不能乘股数反推 GAAP 净利润。
- 次年机构营收增长只用次年收入除以本年收入再减 1。历史复合增长单列，避免当作预测。管理层全年区间和 SEC 前九月收入加公司末季指引得到的区间分别注明。财年、申报期不匹配或到已知复核日期时暂停区间衔接。已核对期间仍可能有临时公告。
- 分析师一年目标价的高低、平均及中位数是意见分布。它们无法提供买入条件、内在价值或确定的回报。个人试算只用自己填写的 EPS 和 PE 做乘法，输入留在当前浏览器，切换标的后清空。
- 20% 是用户的美元账户回撤目标。缺少风险模型和交易规则的独立校准，决策字段均为 null，不能解释为 0% 仓位，也不能据此建议清仓、满仓或指定入场日。

## 同批次重算

美东 2026-12-15 收盘，行情批次 20261216T002545-retry，预期批次 20261216T002610。单位为十亿美元。所有 25 家的行情价和机构 HTML 摘要逐一核对一致。[全量对照](forward/audit/F1-to-F2-20261215.csv)和[对照脚本](forward/audit/compare.py)与滚动输出分开保存。

| 公司 | 次财年 | 已撤回增速 | 机构原始增速 | 已撤回营收 | 机构原始营收 |
|---|---:|---:|---:|---:|---:|
| [NVDA](https://stockanalysis.com/stocks/nvda/forecast/) | 2028 | 36.00% | 71.50% | 576.21 | 725.82 |
| [GOOGL](https://stockanalysis.com/stocks/googl/forecast/) | 2027 | 21.66% | 27.76% | 607.84 | 638.31 |
| [TSLA](https://stockanalysis.com/stocks/tsla/forecast/) | 2027 | 10.65% | 14.29% | 118.58 | 122.48 |

英伟达 FY27 的机构汇总是 423.22，FY28 是 725.82。71.50% 由两者直接相除计算。[公司披露](https://investor.nvidia.com/news/press-release-details/2026/NVIDIA-Announces-Financial-Results-for-Third-Quarter-Fiscal-2027/default.aspx)的末季收入指引是 130 上下浮动 3%。加上 [SEC](https://www.sec.gov/Archives/edgar/data/1045810/000104581026000101/0001045810-26-000101-index.htm)前三季 293.681，得到 FY27 的衔接区间 419.781 至 427.581。这个区间独立列示。机构汇总日期为 12 月 14 日，和 12 月 15 日收盘分开标记。

## 旧版问题与处理

| 原有环节 | 处理方式 |
|---|---|
| 历史限幅、60/40 混合、行业封顶和成熟增速收敛 | 从默认预测移除。NVDA、AVGO、ORCL、MU、ANET、NOW、AMD、PANW 共 8 家碰到行业上限，前三年历史增速曾被截断的有 NVDA、AVGO、MU |
| 利润率上限、历史和预期混合、利润留存率、现金流率、负值清零 | 不生成替代数值，保留原始负数 |
| 市盈率、现金流倍数、估值权重、折现率与情景冲击 | 全部撤回。个人输入的情景不能改变默认结果 |
| 下行、波动扣分、覆盖人数和行业数量门槛、折扣、逆波动率、个股及组合上限、首批比例 | 不再生成打分、名单、买入区间与配置。此前 18% 和 30% 两案、96.75% 现金及固定建仓时间都失效 |
| 旧程序和文档 | 保留原始历史以便复核。行情采集仍运行早期策略对照，F2 只读取已核验报价、标识与源文件，不使用其排名或配置 |

本批末日 Nasdaq 历史价格滞后，使用 Yahoo 与 Stock Analysis 交叉核对。价格核对容差、交易日检查、财报期间检查和下载重试属于数据校验，失败时拒绝或标记，不替换金融值。免费源可能共用上游。机构预期来自单一公开汇总，不能保证预测正确。公司指引为已核对摘要，来源 URL 和日期随报告保留，未对所有 IR 文档永久存档。

## 复核

~~~powershell
.\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests
node tests/forward-ui.cjs
node tests/forward-worker.mjs
.\.venv\Scripts\python.exe -X utf8 forward/audit/compare.py
~~~

更新时先执行以下命令。使用已存历史快照回放时应明确日期，不能作为最新报告。

~~~powershell
.\.venv\Scripts\python.exe -X utf8 -m tech.server update
if ($LASTEXITCODE -eq 0) { .\.venv\Scripts\python.exe -X utf8 -m forward.run }
~~~

云端和本机各自更新，可能因抓取时间不同有差异。云端按北京时间周二至周六 07:40 排期，休市无新增交易日跳过。运行流程见 [UPDATE.md](hosted/UPDATE.md)。以站点状态中的 version、code、report、bundle 和实际读回的文件摘要核验版本。旧报告保留作审计，不可用作新交易输入。
