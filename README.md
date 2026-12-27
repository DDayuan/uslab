# 衡远 · 美股中长期研究室

## 衡远统一入口

双击 [start.cmd](start.cmd)，打开[衡远](http://127.0.0.1:8766/)。点击「更新每日排名」刷新，点公司展开基本面及模型贡献。组合回测和旧版因子检验在同页下方。历史快捷方式均指向本页。

## 每日科技股模拟组合

Windows 双击 `daily-picks.cmd` 更新并打开本地页面。命令行用 `python -X utf8 -m alpha.daily`，附加 `--check` 才重做回测。需原研究环境（包括 LightGBM 和 pypdf）和 2026-12-18 的 `events/output/2026-12-18/industry.csv`、`discovery/output/2026-12-18/coverage.csv`。按最近已收盘交易日复用核验后的数据，跨日重新抓取。输出见 `alpha/output/daily/日期/`，失败不打开旧页面。

个股按 T−1 截止的 20 日收益正负分组。趋势模型用 14 项量价，回调观察模型额外使用 5 项财务。每年扩展训练，留出 45 个交易日，目标为 T+2 开盘至其后 20 日开盘收益在各组内的标准分。每日刷新仅供观察。历史模拟每 20 日换仓，买卖各千一，现金收益为零。每日版按实际输入判缺，不要求旧实验中未采用的其他因子完整。选股池固定，历史结果含幸存者偏差。报告按空仓起步，不读取券商账户。

## 从源码恢复

本仓库保存研究代码、测试、网页模板、研究文档及人工核验的输入。行情、运行结果、个人配置、本地模型和虚拟环境均未提交。历史文档中的持仓和估值仅供回溯。

- 主程序依赖见 [requirements.txt](requirements.txt)。研究模块还需按各目录说明准备依赖和数据。
- Alpha101 复现需要将[原论文 PDF](https://arxiv.org/pdf/1601.00991) 保存为 `docs/superpowers/specs/1601.00991.pdf`，文件摘要须与 [alpha/factors.py](alpha/factors.py) 的 `PAPER_HASH` 一致。中文计划原文已随源码保存。
- `hosted/` 保存站点源码。构建前需单独准备私有部署配置 `.openai/hosting.json`、`runner.zip` 以及同批次的 `initial.json` 和 `study.json`。更新流程见 [hosted/UPDATE.md](hosted/UPDATE.md)。
- 定时研究使用[独立部署包](cloud/README.md)。源码仓库的定时计算默认关闭。

### 完整回归测试的前置数据

两套测试包含对历史批次的复核。仅克隆代码后，有些测试会跳过，有些会因找不到文件报错。请从同一份本地归档恢复 `cache/` 和各模块的历史输出，保留原始日期目录。尤其要检查以下路径。

| 测试 | 需要的归档 |
| --- | --- |
| 日度复评 | `vintages/daily/` |
| 关系图 | `factorlab/output/20261216T002545-retry/` |
| 外部数据 | `sources_lab/output/` |
| 因子验证 | `validation/output/20261219T120508111705/` |
| Alpha 目录 | `discovery/output/2026-12-18/coverage.csv` 和上文的论文 |

在项目根目录运行 `python -X utf8 -m unittest discover -s tests` 和 `python -X utf8 -m unittest discover -s alpha -t .`。新抓取的数据不能替代指定历史批次。

<details>
<summary>旧版研究与历史操作记录（旧入口及端口已停用）</summary>

## A · 量化基本面投资

双击 [start-research.cmd](start-research.cmd)，即可打开[基本面研究台](http://127.0.0.1:8766/)。这是独立的只读本机服务，页面下方可以打开 R1 到 R5 的存档。重启电脑后需要再次启动。原有 start.cmd 仍用于其他研究流程。

[打开本地交互研究台](fundamentals/output/index.html) · [流程和复跑说明](fundamentals/README.md) · [实验方案](fundamentals/PROTOCOL.md)

原 25 家公司研究与 8 家扩池观察，逐项检验 15 个指标，比较持有 4 至 6 家的历史路径。机构预期与管理层披露单列。实验结果只用于研究。

## R5 · 历史预期来源调查

[打开离线核验台](sources_lab/output/index.html) · [样本口径、时间与限制](sources_lab/README.md) · [公开数据表与版本](sources_lab/output/stats.csv)

涵盖特斯拉 FY2026 的四次卖方汇总、25 家公司的 90 天 EPS 回看、两套开放数据库及 BroadInvestor 英伟达财报抽查。各来源分开呈现，未回填到历史策略。

## R4 · 同财年一致预期对照

[打开离线对照页](revisions/output/index.html) · [逐项变化](revisions/output/changes.csv) · [采集与复核](revisions/README.md)

按美东实际观察日期比较同一预测财年的营收和调整后 EPS，冲突暂停计算。R4 仅本地手动运行，未并入选股或交易。

## R3 · 风险解释与公司关系

[打开离线关系图与逐股风险诊断](relab/output/index.html) · [说明及复算](relab/README.md) · [披露记录](relab/evidence.json)

本地研究样本按公开日期展示，区分采购、承诺、采用、计划、竞争与新闻共现。关系材料只用于核对，未加入收益模型。

## R2 · 多因子与图网络实验

[离线交互报告](factorlab/output/20261216T002545-retry/index.html) · [完整数字](factorlab/output/20261216T002545-retry/report.md) · [研究规则与复现命令](factorlab/PROTOCOL.md) · [申报与月度指标](factorlab/output/20261216T002545-retry/panel.csv)

行情核验至美东 2026-12-15。16 个因子中 11 个参与联合模型。先从五分组看单因子关系，再比较模型排序及控制行业和风格后的表现。半年测试窗口最多只有 3 段互不重叠，无法验证可持续超额收益或 20% 回撤目标。此实验仅本地手动回放，未接入 F2、R1 或定时任务。

## R1 · 现金流选股与入场回放

[云端回测页](https://hengyuan-research-82n6.lovablekookaburra256.chatgpt.site/study) · [12 月 15 日的本机快照](cashroa/output/20261216T002545-retry/index.html) · [规则](cashroa/PROTOCOL.md) · [本次结果与复核步骤](cashroa/README.md)

R1 是独立研究附页。F2 的机构数据与决策字段不受影响。未扣除近期必用资金时，请勿将全账户金额直接代入。

## 当前版本 · F2 公开预期与证据核对
双击 [start.cmd](start.cmd) 打开[本机研究页](http://127.0.0.1:8765/forward)，或查看[私有云研究台](https://hengyuan-research-82n6.lovablekookaburra256.chatgpt.site)。公司指引、机构预期和个人试算相互独立。没有依据的估值、选股与仓位已经撤回。20% 是用户的美元回撤目标。

[持续约束](AGENTS.md) · [F2 方法与测试](FORWARD.md) · [前后对照](forward/audit/F1-to-F2-20261215.csv) · [本机快照](forward/output/index.html) · [财年数据](forward/output/forecast.csv) · [完整报告](forward/output/report.json)

以下内容均为早期实验记录，其中的默认参数和结论不得用于 F2 或实际交易。
## 原策略对照 · 美元科技股

本机启动后可显式进入[历史对照](http://127.0.0.1:8765/?legacy=1)，仅供研究旧模型的行为。旧程序中的参数、默认仓位和日期均已撤回。

[月底配置、三项估值检验和特斯拉期权](MONTH-END.md) · [25 家公司配置表](月底组合与估值-2026-12-14.csv) · [近 60 个月末估值](估值历史-2026-12-14.csv) · [机构与开源研究](RESEARCH.md)

在本目录使用 PowerShell。已有服务无需重复启动。下面是互相独立的操作。

~~~powershell
.\.venv\Scripts\python.exe -X utf8 -m tech.server serve --open
.\.venv\Scripts\python.exe -X utf8 -m tech.server status
.\.venv\Scripts\python.exe -X utf8 -m tech.server update
.\.venv\Scripts\python.exe -X utf8 -m tech.server replay 20261215T144326-focus
.\.venv\Scripts\python.exe -X utf8 tools\export_tech.py
.\.venv\Scripts\python.exe -X utf8 tools\value_history.py
.\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests -v
~~~

服务运行时每两分钟检查收盘交易日。跨日后自动拉取数据、核验、重跑规则和滚动模型。更新失败暂停试算，自动重试间隔半小时，手动间隔 90 秒。睡眠或退出服务时不能采集。数据位于 cache/tech/ 下，每批约 127 MB，不自动清理。中文查询识别公司别名与代码。网页不记账，刷新后请重新填入实际持仓、峰值及建仓进度。广告、新闻及通用大模型不参与打分。

## 以下为第一版人民币研究档案

下文的参数、app.py、tools/forward.py 和谷歌示例仅适用于保留的旧版。当前 start.cmd 已切换至上面的美元科技股模块，旧版独立运行请另选端口。

[专业任务书](PROJECT.md) · [本次 10 万元与谷歌分析](SNAPSHOT-2026-12-14.md) · [机构原文、开源项目与方法选择](RESEARCH.md)

## 打开与使用

双击 [start.cmd](start.cmd) 即可使用 [本机研究台](http://127.0.0.1:8765/)。已有服务时复用。首次在新机器使用请先按文末安装依赖。现有父目录的 Conda、vn.py 和示例不需要改动。

1. 在“投资研究”中查询“我想买一些谷歌股票”、微软、苹果等，也可点击研究池。一次选择一个标的。中文输入仅识别公司别名或代码，金额、期限和风险必须在资金设置中输入。输入 GOOG 会提示未覆盖，避免与 GOOGL 混淆。
2. 预算按人民币填写，包含该独立账户现有持仓的人民币市值。预设 100,000 元、空仓、用款时间和风险未知。长期情景按钮只修改期限和风险，保留当前金额与持仓。点“恢复我的条件”回到初始状态。刷新浏览器会清空后续修改。
3. “策略检验”比较透明规则、滚动模型与 SPY，悬停曲线查看各日累计收益。“数据审计”提供来源清单、时间、价差、币种换算和 SHA-256。默认 1 年指 252 个交易日，半年为 126 日，3 年为 756 日。
4. 研究服务仅监听 127.0.0.1。运行期间每两分钟检查交易日，跨入新收盘日后自动下载、校验、重算。上次尝试后约 30 分钟才会自动重试，手动“更新数据”间隔至少一分钟。旧行情失效或原始数据受损时先暂停方案，核实后再更新。浏览器每分钟重新读取状态。未设置开机启动、Windows 计划任务或券商连接。机器休眠、关机、服务退出时不会采集。
5. 首次交付时服务已在后台运行。重新启动电脑后双击启动脚本即可。在前台命令行启动时可用 Ctrl+C 停止。若需停止后台实例，先用下方命令核对进程路径和命令行，再在任务管理器结束对应进程。关闭网页不会停止运行中的服务。

~~~powershell
Get-NetTCPConnection -LocalPort 8765 -State Listen | ForEach-Object {
    Get-CimInstance Win32_Process -Filter "ProcessId = $($_.OwningProcess)" | Select-Object ProcessId, ExecutablePath, CommandLine
}
~~~

## 可重复操作

在 PowerShell 中进入本目录。以下各行是独立操作，页面已有服务时不必再运行 serve。命令行更新与页面手工更新选一种，避免重复下载。

~~~powershell
Set-Location D:\projects\quant\uslab
.\.venv\Scripts\python.exe -X utf8 app.py status
.\.venv\Scripts\python.exe -X utf8 app.py serve --open
.\.venv\Scripts\python.exe -X utf8 app.py update
.\.venv\Scripts\python.exe -X utf8 app.py replay
.\.venv\Scripts\python.exe -X utf8 app.py replay 20261215T132728-6ba902
.\.venv\Scripts\python.exe -X utf8 tools\forward.py
.\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests -v
~~~

- update 联网归档并重算。replay 用原始文件和当前代码重新计算，省略批次时使用当前发布记录，不写入配置。publish 可重新计算并发布同一个最新收盘日的批次，会改写对应衍生文件，旧日不能重发为今天。改动研究代码后重启服务并更新。真实月末留档请保留原始批次。
- tools/forward.py 单独统计提前留档的模型。仅接受月末收盘后、下一交易日开盘前下载且保存的首个有效预测，每个信号月最多一笔，三个月结果到期后对比零超额假设。按当前行情复核，输出 cache/forward.json。首次运行没有真实前瞻样本。若错过采集，日后重算的历史预测也不补入。文件时间和摘要属于本地审计辅助，不能防止有意修改或系统时钟错误。
- 所有数据保存在 cache/批次名 下，manifest.json 记录链接、时间及哈希，research.json 为研究结论，models.json 为滚动权重与预测。current.json 指向发布批次，failed.json 如存在，按时间决定是否暂停。每批约 51 MB，不自动清理，长期使用注意磁盘容量。原始行情、个人参数不上传外部模型。本项目默认预算写在本地代码和说明里，共享文件前请留意隐私。
- 生产数据仅来自公开接口。单元测试中的小型构造序列只用于验证计算时序和异常分支，绝不会进入行情、图表、模型或组合。无已发布快照时集成测试跳过，先运行 update 再做全量验证。

## 研究规则

| 项目 | 实现 |
|---|---|
| 范围 | SPY 作为宽基基准。GOOGL、MSFT、AAPL、AMZN、NVDA、JPM、JNJ、XOM 为手选研究池。长期持有和月度复核，不做杠杆、期货及实盘。 |
| 数据 | 约十年日线，使用当月首日向前 117 个月至最新完整交易日。XNYS 处理夏令时、假期和提前收盘。仅按美东常规收盘，不展示盘中成交。 |
| 日线核对 | Nasdaq 与 Yahoo 逐日核对未计分红的历史收盘，两者可能已做拆股调整。最新相差超过 0.011 美元或 Nasdaq 量异常停止。历史差异超 0.1% 或 Nasdaq 量异常时，要求 Stock Analysis 与 Yahoo 相差小于 0.01%。价格日期、币种、非正值、OHLC、重复及缺失均检查。 |
| 复权 | 收益用 Yahoo 复权收盘，不重复加分红。对照原收盘加除息日现金分红重算，单日差异超过 0.1 个百分点或复权日变动超过 40% 则中止。第三来源可用时同时检查覆盖期的复权日收益。历史公司行动仍依赖供应商，未逐笔查验交易所除权文件。 |
| 汇率 | 每日用 ECB 的 CNY/EUR 除以 USD/EUR。欧元区休市时按此前最近公布值估值，最长 5 天。最新引用日最多落后 4 个自然日，与同日 Yahoo 汇率差异须不超过 1%。只复核最新汇率，汇率、税费、点差和银行执行价均有风险。 |
| 透明规则 | 美元复权价计算 12−1 月相对动量、半年超额收益和偏离 200 日均线，三者均为正才合格。按第一项降序最多两家，不足时空缺留现金。SEC 净利润按同一报告比较，仅作为当前展示和可比性检查，财报未纳入历史因子。 |
| 滚动模型 | 学习相对 SPY 的约三个月美元超额收益。另加 63 日年化波动和过去 252 日高点回撤。岭回归使用标准化特征，惩罚系数固定 40，训练窗取最近 36 至 60 个已兑现月份，每月 8 条样本，只有训练集决定均值和标准差。新结果出现才会改变训练集。观察组在相同过滤条件下按预测排序。 |
| 交易与检验 | 月末收盘决策，下个交易日收盘模拟换仓。新权重不享受成交日涨跌。目标期末为第三个后续月末之后的首个交易日。按日估值，按漂移后的实际仓位扣换手成本。单边 0.15%，另测 0.50%。现金收益设零，不计个人税款、期末卖出与实际换汇摩擦。 |
| 资金约束 | 五年以内或未确定、亏损预算未确认，新增为零。长期假设的股票额度比例为 min(80%, 亏损比例 ÷ 56.8%)。股票部分 SPY 90%，每个个股名额 5%，有仓位时扣除现有市值。超目标暂停新增，人工复核。 |
| 分批 | 对当前可新增额给出首批 1/3 和约可买整股数，后续每个月重新核对条件和持仓，不能重复按原总额买入。试算不保存订单进度，账户记录须以券商为准。现金含为未通过条件的标的保留的额度。 |

**适用边界**　56.8% 由假设宽基跌 50%、个股跌 70%、美元兑人民币跌 10% 联合计算。该压力参数、五年门槛、90/5/5 和三批均为研究选择，未证明最优。未穿透宽基成分股重叠，单股直接配置上限不等于总风险上限。手选大盘股有幸存者偏差，回填供应商修订后的数据无法还原历史当时全部信息。重叠月份非独立样本。历史模拟未加入个人预算、分批、整股约束和今日财报核验。勿把历史年化套用到 10 万元或理解为收益承诺。免费数据无法保证绝对准确。涉及真实资金时应复核原始来源、券商报价、账户适用性、税费与合规渠道。

## 重建环境

当前目录已安装独立 Python 3.12 虚拟环境。新机器使用 Python 3.12 与 uv，可执行以下命令。已有环境不必重建。

~~~powershell
uv venv --python 3.12 .venv
uv pip install --python .venv\Scripts\python.exe -r requirements.lock
.\.venv\Scripts\python.exe -X utf8 app.py update
.\start.cmd
~~~

代码按职能分为 feeds.py（公开源与归档）、sessions.py（日历）、audit.py（核验）、research.py（指标与滚动检验）、portfolio.py（资金情景）、app.py（本地服务）、web/（交互页面）、tools/（启动和前瞻统计）、tests/（验证）。采用个人研究用途，未提供行情再分发许可。

</details>
