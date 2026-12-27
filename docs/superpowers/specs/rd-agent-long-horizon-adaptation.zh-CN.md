# RD-Agent 因子挖掘研究与 20–40 日中长线适配方案

> 本文档整理对 `microsoft/RD-Agent`（量化场景 `fin_factor` / `fin_quant`）源码机制的拆解结论，以及面向 **20–40 个交易日（1–2 个月）中长线选股**（如 `docs/us-tech-20d-plan.zh-CN.md` 美股科技股 T+2 入场、T+22 退出场景）的定向引导 Prompt、Alpha158/101 融合方案与架构改造清单。

---

## 1. RD-Agent 核心机制速览

### 1.1 双环进化流程（R & D）
1. **外环 Research（假设与公式生成）**：
   - `QlibFactorHypothesisGen` 读取历史实验轨迹 `Trace`（历轮因子、回测 IC/ARR/MDD、SOTA 决策），由 LLM 总结成败并提出下一轮研究假设。
   - `QlibFactorHypothesis2Experiment` 将假设拆解为 1–5 个 `FactorTask`（JSON 输出：`factor_name`、`description`、LaTeX `formulation`、`variables`），并做同名去重。
   - `fin_quant` 模式下由 `LinearThompsonTwoArm`（8 维指标向量的线性汤普森采样 Bandit）在“挖新因子 (`factor`)”与“改 PyTorch 模型 (`model`)”之间动态切换。
2. **内环 Development（`CoSTEER` 代码自进化）**：
   - 多进程并发将公式写成独立的 `factor.py` 并在调试样本上运行产出 `result.h5`。
   - **三路记忆召回（`CoSTEERRAGStrategyV2`）**：
     1. 自身历史轨迹（改坏自动回退到上一版可用 Checkpoint）；
     2. 相似因子的成功代码模板（基于因子描述文本 + LaTeX 公式算通用文本 Embedding 余弦相似度）；
     3. 同类报错修复对（正则提取报错类型，在本地无向图 `graph.pkl` 中检索“历史报错代码 $\rightarrow$ 修复后代码”）。
   - **四重校验门禁（`FactorEvaluatorForCoder`）**：沙箱执行检查 $\rightarrow$ 数值格式硬检（单列、无 `±inf`、日频 `MultiIndex(datetime, instrument)`）$\rightarrow$ Critic LLM 对照公式审查代码 $\rightarrow$ 终审拍板。
3. **回测、数值去重与增量入库（`QlibFactorRunner`）**：
   - 新因子与当前 SOTA 因子库逐日算截面相关性，**`IC >= 0.99` 直接剔除**。
   - 在底仓特征（默认 `ALPHA20`）+ 历代 SOTA 因子基础上拼接新因子（`combined_factors_df.parquet`），进 Qlib 跑 `LGBModel`（或 SOTA 深度模型）与组合回测；若指标优于上一代 SOTA 则永久并入因子库。

### 1.2 本地大模型接入配置（LiteLLM）
RD-Agent 默认通过 `LiteLLMAPIBackend` 调用大模型，支持本地 vLLM / SGLang / Ollama / MLX Server 等 OpenAI 兼容服务（建议 Chat 模型 $\ge$ 32B，并务必配好本地 Embedding 模型供 CoSTEER 使用）：

```ini
BACKEND=rdagent.oai.backend.LiteLLMAPIBackend

# 本地主模型（建议 Qwen2.5-Coder-32B / Qwen3-32B / DeepSeek-R1-Distill-32B 及以上）
CHAT_MODEL=openai/Qwen2.5-72B-Instruct
OPENAI_API_BASE=http://127.0.0.1:8000/v1
OPENAI_API_KEY=EMPTY
REASONING_THINK_RM=True

# 本地 Embedding 模型（供 CoSTEER 检索代码与报错图谱使用）
EMBEDDING_MODEL=litellm_proxy/BAAI/bge-m3
LITELLM_PROXY_API_BASE=http://127.0.0.1:8001/v1
LITELLM_PROXY_API_KEY=EMPTY
```

---

## 2. 定向引导 Prompt（面向 20–40 交易日中长线）

可直接填入 RD-Agent Web UI 启动时的 `user_instruction`，或追加至 `rdagent/scenarios/qlib/prompts.yaml` 的 `factor_hypothesis_specification`：

```markdown
### Medium-to-Long Horizon (20–40 Trading Days) Factor Mining Mandate

**1. Target Horizon, Execution Delay & Turnover Constraint (CRITICAL):**
- Your prediction target is the **20-to-40 trading day (1–2 months) forward cross-sectional return** (specifically executable with a 1–2 day research/execution buffer, e.g., T+2 open to T+22 open), NOT 1-day return.
- Factors MUST be slow-moving, structurally persistent, and exhibit high temporal autocorrelation (5-day lag autocorrelation > 0.70) so signals survive a T+2 to T+5 entry delay without severe alpha decay.
- **STRICTLY FORBIDDEN:** Do NOT generate short-term (<10 days) price reversal, single-bar candlestick micro-patterns, or 1–5 day RSI/KDJ oscillators. Their alpha decays to zero within days and incurs excessive turnover costs.

**2. Lookback Window Alignment:**
- Shift all rolling/exponential lookback windows to medium-and-long horizons: **`[20, 40, 60, 120, 250]` trading days** (monthly, bi-monthly, quarterly, semi-annual, and annual regimes).
- Use 10–20 day windows ONLY to measure recent structural shifts relative to a 60–250 day baseline (e.g., `Mean(x, 20) / Mean(x, 120)`).

**3. Fuse Alpha158 Stability with Alpha101 Cross-Sectional Logic:**
- Base time-series features (long-window Alpha158 subset) are already in the baseline library; DO NOT duplicate simple rolling means or standard deviations.
- Adopt **Alpha101-style structural operators** adapted for 20–120 day horizons:
  - **Cross-Sectional Ranking (`groupby('datetime').rank(pct=True)`)** and sub-industry neutralization (if sector/sub-industry fields exist) to isolate stock-specific alpha from market/sector beta.
  - **Regime/Conditional Interaction:** Combine medium-term trend strength with low crowding/volatility (e.g., high 60-day risk-adjusted return paired with declining 20-vs-120 day turnover ratio).
  - **Asymmetry & Tail Risk:** Upside vs. downside semi-volatility, drawdown recovery speed, and idiosyncratic residual volatility/momentum (regressing stock returns against market or peer-group equal-weighted returns over 60–120 days).

**4. Priority Exploration Directions:**
1. **Risk-Adjusted Trend & Path Smoothness (Frog-in-the-Pan):** Continuous, steady information diffusion over 60–120 days outperforms jumpy lottery-like spikes (penalize extreme max daily return `MAX20`, return skewness, and gap risk).
2. **Liquidity & Institutional Accumulation (Turnover Structure):** Shrinking volume during pullbacks, abnormal turnover compression (`VMA20 / VMA120`), volume-weighted price support, and Amihud illiquidity improvements.
3. **Fundamental & Earnings Drift (PEAD / Quality, if available in source data):** Post-earnings announcement drift, marginal QoQ/YoY improvements in margins/ROE/cash flow/RPO, strictly aligned to point-in-time (PIT) disclosure dates.
```

---

## 3. Alpha158 与 Alpha101 的融合适配方案

- **为什么不能直接照搬原版 Alpha101？** 原版 Alpha101 平均持仓仅 0.6–6.4 天，重度依赖隔夜/3–5 日微观反转，在 20–40 日持仓及 T+2 延迟入场下几乎完全衰减。
- **为什么不能只用原版 Alpha158？** 原版 Alpha158 以 `[5, 10, 20, 30, 60]` 单票时序统计为主，5/10 日短线特征占比高，且缺乏横截面相对排位（`Rank`）与跨维度条件交互。
- **正确融合方式**：**用“长周期裁剪版 Alpha158”做静态底仓（`base_factors.json`），让 Agent 用“长周期化的 Alpha101 截面/交互算子”挖增量因子。**

### 3.1 中长线底仓 `base_factors.json`（替代默认短线 `ALPHA20`）
通过 `--base_features_path` 传入自定义目录，放入以下剔除 5 日噪音、拉长至 20–120 日的基准特征：

```json
{
  "ROC20": "Ref($close, 20)/$close",
  "ROC60": "Ref($close, 60)/$close",
  "ROC120": "Ref($close, 120)/$close",
  "MA20_120": "Mean($close, 20)/Mean($close, 120)",
  "STD60": "Std($close, 60)/$close",
  "BETA60": "Slope($close, 60)/$close",
  "RSQR60": "Rsquare($close, 60)",
  "RESI60": "Resi($close, 60)/$close",
  "RSV60": "($close-Min($low, 60))/(Max($high, 60)-Min($low, 60)+1e-12)",
  "MAX20": "Max($high/$close - 1, 20)",
  "VMA20_120": "Mean($volume, 20)/(Mean($volume, 120)+1e-12)",
  "VSTD60": "Std($volume, 60)/(Mean($volume, 60)+1e-12)",
  "CORR60": "Corr($close, Log($volume+1), 60)",
  "WVMA60": "Std(Abs($close/Ref($close, 1)-1)*$volume, 60)/(Mean(Abs($close/Ref($close, 1)-1)*$volume, 60)+1e-12)"
}
```

### 3.2 补充给 Coder 的截面算子代码规范
在 `rdagent/scenarios/qlib/experiment/prompts.yaml` 的 `qlib_factor_strategy` 中补充标准 Pandas 截面范式，降低本地模型写 `MultiIndex` 截面交互时的报错率：
- **日内横截面百分位排位（Cross-Sectional Rank）**：
  ```python
  df['cs_rank'] = df.groupby(level='datetime')['raw_metric'].rank(pct=True)
  ```
- **行业/板块内中性化（Sector Neutralization，若有行业字段）**：
  ```python
  df['sector_neutral'] = df.groupby(['datetime', 'sector'])['raw_metric'].transform(
      lambda x: (x - x.mean()) / (x.std() + 1e-12)
  )
  ```

---

## 4. RD-Agent 架构与目标必改清单（6 处源码硬编码）

原版 RD-Agent 默认写死了预测 **1 日收益** 与 **高频日换仓**，若不修改以下 6 处，长线好因子会被系统误判淘汰：

### 4.1 修改预测目标 Label（从 1 日改为 20 日 / T+2 至 T+22）
- **文件**：`rdagent/scenarios/qlib/experiment/factor_template/` 下的 `conf_baseline.yaml`、`conf_combined_factors.yaml`、`conf_combined_factors_sota_model.yaml`
- **原版硬编码**：`Ref($close, -2)/Ref($close, -1) - 1`（隔夜 1 日收益）
- **修改方案**：
  - 标准未来 20 交易日收盘收益：`Ref($close, -21)/Ref($close, -1) - 1`（40 日则改 `-41`）
  - 若严格对齐“T 日收盘出信号、T+2 开盘买、T+22 开盘卖”：`Ref($open, -22)/Ref($open, -2) - 1`
  - `learn_processors` 中的 `CSZScoreNorm` 保留（或改为截面百分位 Rank 标签，抗极端财报跳空异常值更稳）。

### 4.2 修改组合回测调仓频率与换手约束
- **文件**：上述三个 YAML 中的 `port_analysis_config`
- **原版硬编码**：`TopkDropoutStrategy(topk=50, n_drop=5)`，每日调仓 10%（年化换手过高，且預設 `limit_threshold: 0.095`、A 股千一印花税为 `cn_data` 参数）。
- **修改方案**：
  - 将日换手压低至 `n_drop: 1`（若 `topk: 20`），或直接改为按周/每 20 个交易日定期调仓（匹配四份轮动资金池或月度换仓）。
  - 若跑美股（`region: us`），同步去掉 `limit_threshold: 0.095` 涨跌停限制，按美股实际点差与滑点设置 `open_cost` / `close_cost`，并将交易价格设为 `open`（对应开盘执行）。

### 4.3 数据集切分必须加入 Embargo（防跨期标签泄漏）
- **原因**：当 Label 跨度为 20–40 个交易日时，训练集末尾最后 20–40 天的样本标签实际使用了验证集期初的价格数据，会造成严重的边界泄漏。
- **修改方案**：在 `.env` 配置 `TRAIN / VALID / TEST` 起止日期时，**相邻两段之间必须留出至少 1–2 个月（$\ge$ Label 跨度）的空白隔离带（Embargo）**：
  ```ini
  QLIB_FACTOR_TRAIN_START=2012-01-01
  QLIB_FACTOR_TRAIN_END=2020-10-31
  # 留出 2 个月隔离带，防止 20-40 日远期收益标签跨入验证集
  QLIB_FACTOR_VALID_START=2021-01-01
  QLIB_FACTOR_VALID_END=2022-10-31
  # 再留出 2 个月隔离带
  QLIB_FACTOR_TEST_START=2023-01-01
  QLIB_FACTOR_TEST_END=2025-12-31
  ```
- **更严谨做法**：外环演进筛选 SOTA 时只允许看 **Validation 段**的指标，将 **Test 段**彻底封存作为最终样本外检验（原版 RD-Agent 直接把 Test 回测结果喂给 Summarizer 做每轮 SOTA 晋级判断，长线样本少时极易对测试集过拟合）。

### 4.4 修改 Summarizer 与 Bandit 的晋级裁判标准
- **文件**：`rdagent/scenarios/qlib/developer/feedback.py`（`IMPORTANT_METRICS`）与 `rdagent/scenarios/qlib/prompts.yaml`（`factor_feedback_generation`）
- **原版隐患**：只要 `annualized_return` 微增就替换 SOTA，容忍最大回撤恶化。
- **修改方案**：
  1. 在 `IMPORTANT_METRICS` 中加入 `Rank IC`、`Rank ICIR` 和扣费后 `information_ratio`；
  2. 修改 `factor_feedback_generation` 判据：要求 **20 日 `Rank IC` 与扣费后 `Information Ratio` 综合改善**，且最大回撤不得显著恶化；若能额外计算 T+2 与 T+5 延迟入场的收益留存率，将其纳入晋级门槛。

### 4.5 在 CoSTEER 中增加“因子自相关性（低换手）”硬门禁
- **文件**：`rdagent/components/coder/factor_coder/eva_utils.py`（`FactorValueEvaluator`）
- **做法**：在校验 `result.h5` 时增加 `FactorAutocorrEvaluator`，计算每只股票因子值滞后 5 个交易日的自相关系数均值：
  ```python
  autocorr_5d = gen_df.iloc[:, 0].groupby(level="instrument").apply(lambda s: s.autocorr(lag=5)).mean()
  ```
- **判定**：若 `autocorr_5d < 0.70`，直接返回 `False` 并提示 Coder：*“Factor is too noisy/fast-decaying (5d autocorr < 0.70) for a 20–40 day holding horizon; apply longer lookback windows or smoothing.”* 从物理层面杜绝短线噪音混入回测。

### 4.6 压浅 LightGBM 超参数以适配重叠长周期标签
- **文件**：`conf_combined_factors.yaml` 中 `LGBModel` 的 `kwargs`
- **原因**：日频采样的 20 日远期收益存在连续 19 天的高度重叠，有效独立样本数仅为日频的约 $1/20$。原版 `max_depth: 8, num_leaves: 210, learning_rate: 0.2` 极易过拟合单一年度行情。
- **推荐参数**：
  ```yaml
  learning_rate: 0.03
  max_depth: 4
  num_leaves: 15
  colsample_bytree: 0.7
  subsample: 0.7
  lambda_l1: 50.0
  lambda_l2: 200.0
  ```

---

## 5. 突破“浅层公式”瓶颈：下一代深度因子挖掘 Harness 蓝图

### 5.1 为什么原版 RD-Agent（及直接调强模型）容易产出浅层因子？
1. **底层裸写 Pandas 消耗算力**：原版仅提供裸 `daily_pv.h5`（6 列基础量价），Agent 每次从零手写 `pandas`/`numpy` 处理 `MultiIndex`；复杂想法一旦报错，模型会在重试中本能退化为单行简单均线/动量公式。
2. **反馈信息极度贫瘠**：每轮仅返回 `IC / ARR / MDD` 三个汇总标量，缺少失败案例与失灵环境解剖，Agent 只能盲目试错。
3. **缺少反讨好（Anti-Sycophancy）证伪机制**：大模型默认顺从用户前提（例如在强动量的美股科技股中无条件执行高危的“单纯跌多低估抄底”），缺少先验基准率（Base Rate）与红队挑刺。

### 5.2 战略方向修正：美股科技股 20–40 日“三桶半约束”狩猎框架
避开 1–5 日机构高频绞肉机，同时规避美股科技股“单纯买暴跌低市盈率 = 接飞刀/价值陷阱”的死穴，将“价格低于实际内在价值”拆解为三个风险互补的策略桶（**人定战略边界，桶内由 Agent 自由变异 PK**）：

| 策略桶 | 核心金融逻辑（广义价值未充分定价） | 适用环境 | 核心排雷约束 |
|---|---|---|---|
| **桶 1：基本面超预期未涨完（PEAD / 反应不足）** | **价值跃升、价格慢半拍**：季报营收/毛利/RPO/现金流边际改善或指引超预期，但受大盘拖累股价尚未充分反映 | 财报季及财报后 20–60 日 | 严格按 PIT 实际披露日对齐；剔除已连续暴涨透支的标的 |
| **桶 2：大盘恐慌下的“抗跌韧性错杀”** | **被板块 Beta 连坐但主力惜售**：纳指/XLK 回调时跟随微跌，但个股独立残差不跌、回调极度缩量、隔夜（盘前盘后）资金率先托底 | 市场震荡回调与恐慌修复期 | **严禁买自身放量破位领跌的飞刀**；只买中期相对强度（RS）尚存、经营质量未恶化的回踩龙头 |
| **桶 3：温水煮青蛙式的隐形建仓** | **机构持续吸筹**：剥离行业 Beta 后，60–120 日内小步连续推升（高信息连续性 ID）、下行波动率收敛、换手率温和不拥挤 | 常态化机构调仓与慢牛期 | 惩罚单日极端暴涨（彩票股 `MAX20`）与散户高换手拥挤票 |

### 5.3 四大工程抓手 + 防讨好红队机制

#### 抓手 1：预制高阶算子原语库（`ops.py`）—— 填平 LightGBM 的横截面盲区
- **分工定位**：第一层为裁剪版长周期 Alpha158 底仓（名词/基础体征）；第二层由 Agent 调用 `ops.py` 组合深度因子；第三层由固定裁判 **LightGBM** 将多列特征非线性拟合为 20 日预测分（弥补树模型按行分裂、看不见横截面同行排位的天生盲区）。
- **`ops.py` 预制积木清单（零 Bug、防未来函数单元测试封死）**：
  - **Alpha101 横截面与平滑标准件**：`cs_rank(x)`、`subindustry_neutralize(x, subind)`、`cs_regress_residual(y, controls)`、`decay_linear(x, d)`、`ts_rank(x, d)`、`ts_argmax_age(x, d)`。
  - **美股中长线机构级专属算子**：
    - `rolling_residual(ret, bench_ret, d)`：剥离市场与子行业 Beta 后的纯特质收益序列；
    - `info_discreteness(ret, d)`：温水煮青蛙信息连续性指标，区分稳步建仓与消息脉冲；
    - `overnight_intraday_spread(open, close, d)`：隔夜跳空（机构/财报定价）与日内交易（散户噪音）剪刀差；
    - `upside_downside_vol_ratio(ret, d)`：上下行半波动率不对称性；
    - `amihud_illiquidity_ratio(ret, dollar_vol, short_w, long_w)`：缩量惜售与流动性冲击变化。

#### 抓手 2：自动错题解剖台（Error Attribution）—— 数据驱动定向进化
每轮回测后运行自动切片脚本，对比 **Top-10 真赢家** vs **Top-10 假阳性踩雷股（如 MAE < -15%）**，生成结构化“病历报告”喂给下一轮 Proposer：
1. **错杀归因刀**：下跌是板块 Beta 连坐拖累，还是个股自身放量特质暴跌？
2. **估值锚点刀**：静态低估值背后，最新一期毛利率/现金流/增速是在改善还是恶化（识别价值陷阱）？
3. **筹码企稳刀**：入场前 10 日是否已出现缩量止跌与隔夜资金翻红（防止买在半山腰过早消耗 20 日持仓期）？
4. **延迟入场刀**：自动对比 `T+1 / T+2 / T+3 / T+5` 入场超额收益留存率，若 T+2 衰减过半则强制打回重做慢因子。

#### 抓手 3：“LLM 搭结构 + 程序扫网格”解耦 —— 参数高原稳健门禁
- 禁止 LLM 拍脑袋硬编码魔法数字（如 `rolling(37)`），规定因子函数暴露标准参数槽位（如 `short_w=20, long_w=120`）。
- 评测器自动扫描邻近参数网格（如 `(15,90), (20,120), (30,180)`），要求邻近参数组 `Rank IC` 同号且处于平滑“参数高原（Plateau）”方可晋级，杜绝尖峰过拟合。

#### 抓手 4：收紧正交准入 + 多赛道探索树
- 将新老因子截面相关性去重阈值从原版宽松的 `0.99` 收紧至 **`0.70`**（若 `Corr >= 0.70`，除非新因子单因子 `Rank IC` 与延迟留存显著击败旧因子并触发**替换淘汰**，否则拒绝入库），将因子库控制在 15–25 个高正交精品特征。
- 按上述三个策略桶分轨道独立维护进化分支，避免单链条搜索陷入局部最优。

#### 防讨好红队节点（Anti-Sycophancy Red Team）
1. **前置市场基准率底表（Base Rate Table）**：在 System Prompt 顶部固定贴出目标股票池过去 10 年朴素分组实测基准（如纯 20 日超跌反转组、纯 60 日特质动量组、纯静态低估值组的真实扣费超额收益与最大回撤），用客观统计镇住模型幻觉。
2. **独立投委会质询节点（Devil's Advocate）**：在 `Proposer` 与 `Coder` 之间插入红队评审 Prompt，强制质询每个新假设的 **3 个最致命失败模式**（是否接飞刀？T+2 是否已衰减？是否与现有底仓共线？），未通过质询或未补充保护条件的假设直接拦截。

---

## 6. 四阶段落地路线图

| 阶段 | 核心任务 | 交付物与里程碑 |
|---|---|---|
| **Phase 1：数据底座与基准裁判台** | 建立美股科技股无幸存者偏差日频池（含历史子行业、复权 OHLCV、PIT 财务快照）；搭建带 **Embargo 隔离带** 的 `T+2 开盘 -> T+22 开盘` 回测器与先验 Base Rate 底表 | 跑通 14 个长周期 Alpha158 底仓 + LightGBM 基准线，产出逐年 Top-10 净超额与 `T+1/T+2/T+5` 衰减对照表 |
| **Phase 2：`ops.py` 高阶算子库（抓手 1）** | 实现并单元测试 15–20 个横截面、行业中性化与美股中长线慢算子 | 100% 通过“防未来数据篡改测试”与“5 日自相关性 $\ge 0.70$ 检验” |
| **Phase 3：错题病历 + 高原门禁（抓手 2 & 3）** | 实现四把解剖刀自动切片报告、邻近窗口网格扫描器与 `Corr < 0.70` 正交准入/替换机制 | 输入测试因子可自动输出假阳性踩雷归因报告、子行业集中度预警与参数稳健性判定 |
| **Phase 4：三桶多轨 Agent 自动进化（抓手 4 + 红队）** | 接入大模型（Proposer + Red Team + CoSTEER 轻量错题库），在三大策略桶内并行迭代挖掘 | 沉淀 10–15 个跨年份稳健跑赢同类科技股、耐受 T+2 人工研究延迟的精品因子，衔接每周候选研究卡 |

