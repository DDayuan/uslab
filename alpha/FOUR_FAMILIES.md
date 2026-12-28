# 四族评分试验 01

> 后续研究更新（2026-12-28）。原验收流程未打开最终段。按用户要求，另用 `python -m alpha.regime_2026` 和 `python -m alpha.regime_offsets` 做了 2026 年风格回顾。该年已查看，不能再作为未知样本。未修改原验收记录、模型或衡远持仓。
>
> [分段汇总](output/regime_2026/analysis/comparison.csv) · [逐期](output/regime_2026/analysis/periods.csv) · [调仓起点敏感性](output/regime_2026/analysis/rotation.csv)。T−1 截至的 20 日涨跌定组，T+2 进场持有 20 日，单边千一。各半年重新起算，全年列连续调仓。行情到 12 月 24 日，尚未结算的持有期不计。20 个起点互有重叠。趋势组等权在上半年 20 个起点均领先，回调组下半年 17 个起点领先。两位专家相应为 20 和 16 个起点。没有据此设置切换规则。

本地研究分支，独立于衡远每日模拟组合。按[设计稿](../docs/superpowers/specs/2026-12-28-uslab-four-family-scoring-design.md)执行。2025 下半年没有候选达到全部条件，2026 年验收未启动。旧版表现只作参考。

## 结果

2025-07-03 至 2025-12-23，103 个已结算信号日、6 个不重叠持有期。下表为 42 至 46 五个种子各列的中位数。净信息比率基于相对当日合格池等权组合的每日主动收益，尾部为单笔净亏损超过 15% 的比例。旧版只用趋势组建仓，排名相关性仅在趋势组计算。所有策略在这里都用前十等权，没有模拟当前页面的风险配仓。

|模型|累计扣费收益|最大回撤|Rank IC|净信息比率|尾部比例|
|---|---:|---:|---:|---:|---:|
|合格池等权|18.16%|9.97%|—|—|—|
|旧双模型趋势组|52.64%|13.15%|0.1221|2.75|5.00%|
|量价 14 项|34.03%|11.57%|0.1095|1.81|6.67%|
|自由四族对照|34.85%|14.49%|0.0626|1.84|8.33%|
|受限四族 B|22.07%|14.54%|0.0703|0.59|10.00%|
|B 加 PE 折价与同行动量交互|23.65%|14.54%|0.0725|0.75|8.33%|
|B 单独替换本地 Qwen 公式|33.09%|13.97%|0.0741|1.74|8.33%|

准入按同种子逐对相减再取中位数，与表格各列直接相减可能不同。人工交互和 Qwen 方案都改善了 B 的配对指标，但比纯量价的排名相关性低、回撤更大、尾部更差。自由四族是事先指定的对照，不能事后改为验收对象。发现段的人工交互组合最大回撤中位数为 37.63%，超过 20% 目标。六期内部验证不能证明未来稳定或回撤达标。

发现段从 2024 年起，信号止于 2025-05-22，收益结算止于 2025-06-30。42 号受限模型有 31 笔真实错题。回调估值和风险两族并列，按预先规定优先研究回调估值。Qwen3-8B 提出 `rank(pullback_vol_ratio)+rank(quality)`，5 日自相关 0.882，与原量比平均绝对秩相关 0.736，故替换量比列。独立质询已记录，仅为风险假设。未继续挖掘。

## 核验与复现

本地结果在 [批次目录](output/families/pe-momentum-01/)，包含 [发现期错题](output/families/pe-momentum-01/discovery/diagnosis.json)、[提案和复核](output/families/pe-momentum-01/proposal/result.json)、[逐次指标](output/families/pe-momentum-01/internal/metrics.csv) 与 [验收差值](output/families/pe-momentum-01/internal/result.json)。归档、权重与输出不纳入 Git。根目录运行以下只读检查。

~~~powershell
.\.venv\Scripts\python.exe -X utf8 -c "from alpha.family_run import *; print([verify(BATCH/s) for s in ('discovery','proposal','internal')]); print(read(BATCH/'result.json'))"
~~~

全新离线复现依赖 2026-12-18 归档、SEC 8-K 提交台账和本机已核验 Qwen3-8B。命令 `python -m alpha.family_run` 依次使用 `discover`、`propose`、`validate` 三个子命令。每段独占写入，已运行目录禁止覆盖。validate 仅在内部通过时打开最终段。固定股票池存在幸存者偏差，历史截面使用同一归档重建，非逐日独立抓取快照。训练样本对缺价的 6 个信号日整日排除，详见 audit.json。估值使用最新已知披露，可能滞后，详见 sources.json 的 max_period_age。交易按 T+2 开盘至 T+22 开盘，漂移后换手和期末平仓均计单边千一。
