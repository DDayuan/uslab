# 1～2 个月相对低估研究

[规则](PLAN.md) · [配对比较](output/comparison.csv) · [双引擎核对](output/verified.csv)

在 uslab 目录运行。固定研究批次 20261219T120508111705。先计算信号与独立复权净值，再用隔离环境调用 [FinRL-X 上游回测引擎](https://github.com/AI4Finance-Foundation/FinRL-Trading/blob/4409abe925c904e570be78ebfb5e77ac3491dff8/src/backtest/backtest_engine.py)。沿用本地行情，禁用上游行情请求，替换调仓日算法以避免每日再平衡。未引入券商模块、强化学习或 RD-Agent。持仓按月更新，配对研究则独立观察每条信号之后的一个月和两个月。没有修改现行页面。

~~~powershell
.\.venv\Scripts\python.exe -X utf8 -m mispricing.prepare
.\.test\finrlx\Scripts\python.exe -I mispricing\finrlx.py
~~~

重建隔离环境时从 uslab 操作。脚本校验固定源文件 SHA-256。

~~~powershell
.\.venv\Scripts\python.exe -m venv .test\finrlx
.\.test\finrlx\Scripts\python.exe -m pip install -r mispricing\requirements.txt
New-Item -ItemType Directory -Force cache\finrlx
Invoke-WebRequest -Uri https://raw.githubusercontent.com/AI4Finance-Foundation/FinRL-Trading/4409abe925c904e570be78ebfb5e77ac3491dff8/src/backtest/backtest_engine.py -OutFile cache\finrlx\backtest_engine.py
~~~

仅统计有同行对照的事件，每月先对候选平均再跨月平均。信号稀少、两个月窗口重叠、当前名单选择偏差、季报滞后和未扣费用均可能影响结果。便宜采用历史经营现金收益率参照，不能证明内在价值没有下降。
