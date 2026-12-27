# 月度因子验证

[打开结果](output/20261219T120508111705/index.html) · [统计量](output/20261219T120508111705/summary.csv) · [查重](output/20261219T120508111705/screen.csv)

在 uslab 目录运行 .\.venv\Scripts\python.exe -X utf8 -m validation.run 。指定 --batch 可读取另一份完整 risklab 存档。双击 open-validation.cmd 打开首批本机快照。不会重跑线性选股或发布结果。

~~~python
from validation.api import evaluate_factor
metrics = evaluate_factor(factor_df)
print(metrics["summary"].query("key=='candidate'"))
~~~

输入为 signal（月末交易日）、t（股票代码）、value（因子数值），每公司每月唯一。仅提交该时点已知信息，外部因子需调用者另外核实发布时间。缺值不填，候选需要足够连续的截面供十组回放。不足十家、分组空缺或调仓缺月时可能拒绝评估。以“越大越好”固定方向报告，负值不自动反转。

- 截至 2026-12-18 的已核验存档。用 Yahoo 开盘乘复权收盘与原收盘之比，开盘仅单源，核对交易日、成交量、最高最低价和至少 60 个前置交易日。异常时整个批次停止，无逐笔成交或全日停牌数据库。美股不套用 A 股 ST、涨跌停规则。月末计算，下一交易日开盘至 h 个月后对应开盘，不用信号日收盘买入。
- 原值 raw、MAD 处理 mad、行业残差 industry、行业与对数稀释市值代理残差 neutral 使用相同样本。每个截面去除行业单例。MAD 非零时仅在副本裁至中位数 ± 3×1.4826×MAD，残差按截面样本标准差标准化。控制只应用于因子，未强制组合行业权重相同。matched 与 increment 在同一可用子样本比较加入旧三项质量、成长、估值后的正交残差。没有控制所有风险或验证可实盘性。
- monthly.csv 逐月 Pearson IC 和 Spearman Rank IC，summary.csv 各自汇总。ICIR 用均值除以样本标准差，月末信号每月滚动，年化按 √(12/h)，近似 t 乘 √(N/h)，另报 Bartlett 权重、h−1 阶的 Newey–West t 和首个起点的非重叠均值。未校正多重检验。长周期和短样本谨慎解读。
- 十组按中性化因子中间秩分箱，同值同组，基准为当期有效公司等权。groups.csv 的 G1 至 G10 为每日毛超额均值乘252，mono 为组序号同年化超额的秩相关，longShare 为 G10 超额除以高低组差，分母很小时不稳定。paths.csv 各组是日超额算术累加，net 和 benchmark 为复合净值。高低组差不含借券费。G10 每月按实际漂移后仓位再平衡，turnover.csv 记录成交额除以调仓前净值。买卖各千一为指南举例的往返千二情景，含首次建仓、不做末日清盘。日收益年化均值乘252、波动乘√252，sharpe0 以零利率计，IR 相对未扣费等权基准。cagr 单列按日历复合，回撤取开盘净值峰谷。
- duplicates.csv 为成对月均截面秩相关、各期限 Rank IC 序列相关和 G10 日毛超额相关。screen.csv 按最大绝对月均秩相关与 0.5 比较，仅提示重复。未将探索结果接入实盘，不设主观组合权重。
