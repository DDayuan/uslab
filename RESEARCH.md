# 机构研究与本项目的取舍

查阅日期为 2026-12-15。下表区分机构公开发表的工作和此处自行设计的实现。披露材料没有提供其真实交易信号、组合权重或可复刻的实盘收益。部分材料来自招聘文章或供应商案例，不应按独立验证论文解读。

| 原文 | 可借鉴的研究问题 | 本地落地与边界 |
|---|---|---|
| [桥水 AIA Labs · Learning to Replicate Expert Judgment in Financial Tasks](https://www.bridgewater.com/aia-labs/learning-to-replicate-expert-judgment-in-financial-tasks) | 判断金融文档相关性需要哪些高质量标签？ | 把数据核对、排序与资金约束拆开。缺少专家标注集，暂不训练新闻或研报判断器。 |
| [高盛对 Ken Griffin 的访谈](https://www.goldmansachs.com/insights/goldman-sachs-exchanges/citadels-ken-griffin-on-ai-us-china-tensions-and-us-data-centers) | AI 可能改变企业竞争力，投资者怎样识别自己承担不起的结果？ | 先看资金期限和亏损预算。下跌幅度、仓位比例均为这里的情景假设。 |
| [Citadel · AI Across the Investment Lifecycle](https://www.citadel.com/careers/career-perspectives/ai-across-the-investment-lifecycle/) | 评估 AI 在不同研究环节中的实际用途。 | Python 负责行情和算术，岭回归仅尝试排序，中文查询调用确定性规则。没有通用大模型授权下单的接口。 |
| [Citadel · Inside EQR](https://www.citadel.com/careers/career-perspectives/inside-eqr-alpha-research/) | 如何把想法转成可重复、可检验的收益假设？ | 固定因子、成本、基准和执行时序。每期保存模型系数、数据截止日与预测。 |
| [Man Group · AlphaTrend and Agentic Research Workflows](https://www.man.com/insights/alphatrend-agentic-research-workflows) | 专门的研究任务可以采用预定义流程。 | 下载、审计、生成信号、历史检验与发布各自独立。新模型可比较，不能自动替代主规则。 |
| [Man Group · How to Stop LLMs Hallucinating](https://www.man.com/insights/llms-hallucinating) |怎样避免把流畅却缺乏证据的说法当作研究结果？ | 指标和财务数值由程序生成。来源不全时说明缺项。未引入自由生成的新闻或目标价。 |
| [Man Group · Beyond Factor Investing](https://www.man.com/insights/data-are-reshaping-quant-strategies) | 另类数据是否能提供独立于已有因子的增量？ | 先建立价格与风险基线。没有历史可见时间和合法来源的另类数据不进入模型。 |
| [Balyasny 与 OpenAI · AI 研究引擎案例](https://openai.com/index/balyasny-asset-management/) | 如何把研究流程、工具与可重复评估组合起来？ | 用回放、回归测试和真实月末留档分开评价。当前没有机构内部研究库或代理系统。 |
| [Morgan Stanley AlphaLab 论文](https://arxiv.org/abs/2604.08590) 与 [MSML 源代码](https://github.com/morganstanley/MSML/tree/main/projects/alpha-lab) | 可度量的实验如何形成反馈？ | 预测误差与组合收益分别检验。论文中的跨领域优化结果不能证明股票投资存在超额收益。 |

## 开源路线与数据依据

- [Microsoft Qlib](https://github.com/microsoft/qlib) 的在线管理和滚动训练提供了实现思路。本项目用 NumPy 实现岭回归，在单机上重建每个月的训练集。没有依赖 Qlib 的预制行情。
- [yfinance](https://github.com/ranaroussi/yfinance) 展示了 Yahoo Finance 的研究用途与个人使用限制。这里直接归档 Yahoo 的日线 JSON，使用 Nasdaq 历史收盘交叉核对，辅以 [Stock Analysis](https://stockanalysis.com/stocks/googl/history/) 近五年数据。免费访问的非正式接口可能限流、改变、失效或共享上游。个人研究使用，不转售、分发或绕过访问限制。
- [exchange_calendars](https://github.com/gerrymanoim/exchange_calendars) 提供 XNYS 交易时刻，对照 [NYSE 日历](https://www.nyse.com/trade/hours-calendars)。美股常规交易时段假设适用于本池。临时停市或个股停牌可能造成缺日，遇到这种情况先停止发布。
- [SEC EDGAR 官方 API](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) 负责基本面核对。按 CIK、申报表、期间、披露日、单位和 accession number 筛同一份报告中的本期及上年净利润。10-Q 使用单季，10-K 使用全年。报告期结束逾 160 日或无法形成可比数时不展示。访问时遵守 [SEC 开发者规范](https://www.sec.gov/about/developer-resources)，可通过 SEC_USER_AGENT 提供真实研究者标识及联系邮箱，仅传至 SEC。
- [ECB 参考汇率](https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html) 用每欧元的人民币与美元报价相除。参考价不适于直接成交。最新同日汇率用 Yahoo 复核，历史换算仅用央行时间序列。
- [Investor.gov 关于期限与风险](https://www.investor.gov/introduction-investing/investing-basics/save-and-invest/gauge-your-risk-tolerance) 和 [国际投资风险](https://www.investor.gov/introduction-investing/investing-basics/investment-products/international-investing) 说明了短期用款和汇率风险。此处采用保守的五年资金筛选，不能替代对个人负债、收入、应急金、税务和投资渠道的完整评估。

## 何时可能让模型参与配置

先保留观察版本。每个真实月末在下一交易日开盘前完成快照，留存模型、参数和预测。三个月结果兑现后，对比零超额假设、动量规则和宽基。区分模型是否降低预测误差、持仓是否因选股获益、人民币收益是否仅受汇率或风险暴露影响。跟踪样本重叠、行业集中、换手与高成本情景。变更特征或规则前先书面确定评估区间和失败条件。没有独立前瞻证据前，不因一次历史排名改变资金安排。
