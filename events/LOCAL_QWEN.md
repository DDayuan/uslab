# 本地 Qwen 与 RD-Agent

在 D:\projects\quant\uslab 执行。使用已有的 .venv 与 .test/rdlab 环境，默认不联网取行情。

~~~powershell
.\.venv\Scripts\python.exe -X utf8 -m events.run_qwen
~~~

本地权重和 llama.cpp 位于 .test/localq。入口先检查 GGUF 哈希，临时在 127.0.0.1 的 18089 端口启动服务，使用 Vulkan0。运行结束后关闭本次服务。复跑会更新 vintages/local_trials 目录。

FactorRDLoop 调度两轮实验。每轮由本地模型选择一个月度字段和方向，并解释理由与失效风险。仅执行审核过的比较，禁止把生成文本当代码运行。候选池是科技股同财季 EPS 预期上调记录。每月在有该字段的股票里取高于或低于中位数的一组，其余为对照，持有两个月，组内等权，未扣费。只有两组都存在时才计入。模型可见第一轮探索期汇总，第二轮必须选不同字段。2024 年底前退出的记录用于探索，2025 年起买入的记录在两轮锁定后统一计算。项目以往已分析过这段市场，结果用于检验本机流程，无法作为独立盲测。

- call1.json、call2.json 保存完整请求和模型响应。
- locked.json 保存第二阶段计算之前锁定的规则和探索结果。
- result.json 包含两阶段统计、输入和模型摘要。mae 是组内个股从买入到持有期内最低复权收盘或退出开盘的平均不利变动，取负数。不是组合最大回撤。
- .test/localq/server.log 和 rd.log 为推理端和调度端日志。

## 每日事件复核

~~~powershell
.\.venv\Scripts\python.exe -X utf8 -m vintages.daily
.\.venv\Scripts\python.exe -X utf8 -m vintages.review
.\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests -p test_daily_review.py
~~~

历史行情固定为 2026-12-18 的归档。reviews.csv 逐日记录收盘能确认的事件和当时已归档的最近一次当季预测，预期数据可能滞后。未接入实时行情、定时任务或交易。trials.csv 则冻结月末 EPS 上调池，从当日收盘起逐日找首次触发，下一交易日开盘须早于下一次月度调仓。未触发的资金收益记零，等待和立即买入按相同日期退出。事件期间不重新分配闲置资金。两个月持有期重叠，不可直接连乘。
