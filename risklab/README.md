# 多因子风险与相对收益研究

双击 [check-alpaca.cmd](../check-alpaca.cmd) 只核对本机最近一批行情。对应命令为 `.\.venv\Scripts\python.exe -X utf8 -m risklab.run --check-only`。输入时屏幕不会回显，成功会显示 `Alpaca SIP OK`、日期范围和标的数量。该入口不跑模型。常规风险入口也已移除选股训练，结果另存到批次的 risk 子目录。下文排名实验为历史记录。

[实验约定](PLAN.md) · [持仓风险贡献](output/20261219T120508111705/base/contribution.csv) · [波动预测检验](output/20261219T120508111705/base/scores.csv) · [排序检验](output/20261219T120508111705/base/rank_summary.csv)

这是独立的本地研究。没有发布到云，没有改动三条件排序、仓位或自动任务。首次批次截至美东 2026-12-18，不含 Alpaca。运行目录为 uslab。

~~~powershell
.\.venv\Scripts\python.exe -X utf8 -m risklab.run --batch 20261219T120508111705
.\.venv\Scripts\python.exe -X utf8 -m risklab.run --collect
.\.venv\Scripts\python.exe -X utf8 -m risklab.run --alpaca
.\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests -p test_risklab.py -v
~~~

第一行复算指定批次，第二行更新公开原件和研究。第三行在最近本地风险批次追加 SIP 核对，也可双击 [check-alpaca.cmd](../check-alpaca.cmd)。更新同时核对请把 --collect 和 --alpaca 放在一起。已配置 APCA_API_KEY_ID 和 APCA_API_SECRET_KEY 的本地进程会自动做额外校验。其他情况下 --alpaca 会在本机终端隐藏输入，不在代码、历史命令或聊天中填写密钥。只使用自己在 [Paper 账户](https://docs.alpaca.markets/us/docs/paper-trading) 创建的 API Key ID 和 Secret Key，不要输入账号登录信息。两种密钥由用户在本地选取，程序不访问账户接口确认类型。没有云端凭证同步或密钥保存。

## 数据边界

- cache/risklab 保存新的公开来源原件。33 家及 SPY 的每个收盘价和复权日收益均执行原项目双源核验。若 Stock Analysis 的本批起点偏晚，使用 cache/fundamentals/20261218T131205155439 起点前段，必须有重合、交易日连续、两批价差和收益差通过原校验。具体覆盖见 sources.csv。重合期用新批次，期间缺口不插值。
- 额外验证只访问 [Alpaca 历史日线](https://docs.alpaca.markets/us/reference/stockbars)，使用 feed=sip、adjustment=split，逐页比较三个月的拆股调整收盘，复权收益仍以原双源核对为准。不会用 IEX 代替 SIP。SIP 免费档要求查询结束日时刻落后至少 15 分钟。凭证未配置时按原双源执行并记录状态。已启用而访问失败或数据冲突时停止本次输出。摘要和公开日线数据分别存于输出 manifest.json 与 cache/risklab_alpaca。上游数据仍可能出错。
- 估算风格和行业只用 33 家，受当前选股池、存续公司偏差与历史分类变化影响。市场项代表这个池子的共同涨跌。单家公司行业不估单独行业项，其他行业偏离按公司数加权和为零。三个月涨跌、日波动、SPY beta 按当时截面标准化，暴露月末更新，从下一日开始做逐日横截面最小二乘拟合。因子收益与残差以过去 3 个月、12 个月两种窗口各算一遍，没有按成绩挑窗口。
- 股票日协方差为 X F Xᵀ + D。F 为因子日收益的样本协方差，D 为个股残差样本方差对角阵。小样本拟合可能压低特有风险，残差之间的相关性未纳入。这是公开方法的简化实现，未调用 MSCI 商业数据。行业、风格和池子间的协方差按各自边际贡献归因，贡献可能为负。个股总贡献为 wᵢ(Σw)ᵢ / (wᵀΣw)，包含共同与特有风险。ownShare 只列其中的特有部分。
- 复核在下个交易日收盘开始。对比固定权重下未来 1 和 3 个月内的日波动标准差，误差用日标准差的绝对差，直接历史协方差是对照。回撤则使用期初买入持有至窗口终点、不在中途调仓的净值。三个月窗口重叠。风险模型不能保证最大回撤。
- 另一个实验从共同八项数据齐全的公司中预测三个月相对排名，目标和输入均为当期中心化名次。每个历史月权重相同，旧三条件规则保留，比较三个变量、八个变量、加入 8 个平方和 28 个交互项的 44 列模型。只用已结算的持有期重新估计，不训练未来股价百分比。三个月排名检验与每月重选前五、等权持有到下一调仓日的毛收益回放是两个口径。此处使用从 2022 年起的行情和共同样本，与早期回测不同，不能将结果拼接。历史已见，不代表盲测，不生成实盘建议。
