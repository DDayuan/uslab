# 衡远四族评分 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 用独立历史研究检验受限四族和一项估值交互。

**Architecture:** 离线面板、受限树和本地公式分开开发。由主执行者整合配对诊断与冻结验收。

**Tech Stack:** Python、pandas、LightGBM、llama.cpp、unittest

**Spec:** [设计](../specs/2026-12-28-uslab-four-family-scoring-design.md)

## Global Constraints
原入口不变。五种子 42..46 及关抽样对照，45 日隔离，T+2 至 T+22，单边千一。2025-06-30 前含当日用作发现。2025 下半年内部验一次，2026 仅验通过者。2027 封存。离线单次提案，禁止发布。

## Review Focus
- 300 日篡改、拆股、同日申报、反应日、孤立同行和月末缺数
- 隔离 45 日、混合路径、缺失值、旧版分组及单列交互
- 未来错题、无定义自相关、共享列被绕过与越权公式
- 真实错误与对照分开，缺失指标不允许评审，跨期持有不得混用
- 锁后变更、二次验收及不合格候选禁止访问最终结果

---
### Task 1 按时点建表
Files: alpha/family_inputs.py, alpha/families.py，alpha/test_families.py

Interfaces: load_panel(end) -> (p,u,data,receipts)；data 包含 BASE、REPORTS 和 FAMILY_COLS 全部矩阵。

- [ ] 写失败测试覆盖300 日篡改、拆股、同日申报、反应日、孤立同行和月末缺数。核心断言 `assert_frame_equal(before, after.loc[:cut])`。
- [ ] 运行 `python -m unittest alpha.test_families` 确认缺失实现导致失败。
- [ ] 按设计实现接口，禁止默认替代缺失数据。
- [ ] 重跑同一命令，预期 OK。
- [ ] 只提交本任务路径。

### Task 2 联合模型
Files: alpha/joint_model.py，alpha/test_joint_model.py

Interfaces: predict(p,data,model,seed,control,days,extra=None) -> (score, parts, audit)；days 为验证日整数下标，parts 为同形四族与 bias 贡献。

- [ ] 写失败测试覆盖隔离 45 日、混合路径、缺失值、旧版分组及单列交互。核心断言 `assert abs(bias + sum(parts) - score).max() < 1e-9`。
- [ ] 运行 `python -m unittest alpha.test_joint_model` 确认缺失实现导致失败。
- [ ] 按设计实现接口，禁止默认替代缺失数据。
- [ ] 重跑同一命令，预期 OK。
- [ ] 只提交本任务路径。

### Task 3 本地提案
Files: alpha/evolve_family.py，alpha/test_evolve_family.py

Interfaces: propose(diagnosis,data,support,folder) -> JSON 元数据含公式及门禁；materialize(record,data) 重建一列。

- [ ] 写失败测试覆盖未来错题、无定义自相关、共享列被绕过与越权公式。核心断言 `assert not decision["promoted"]`。
- [ ] 运行 `python -m unittest alpha.test_evolve_family` 确认缺失实现导致失败。
- [ ] 按设计实现接口，禁止默认替代缺失数据。
- [ ] 重跑同一命令，预期 OK。
- [ ] 只提交本任务路径。

### Task 4 历史诊断
Files: alpha/diagnostics.py，alpha/test_diagnostics.py

Interfaces: measure(score,op,days,industry,delay) 输出指标、持仓与每日净值。diagnose 仅接受发现期贡献。

- [ ] 写失败测试覆盖真实错误与对照分开，缺失指标不允许评审，跨期持有不得混用。核心断言 `assert target == "risk"`。
- [ ] 运行 `python -m unittest alpha.test_diagnostics` 确认缺失实现导致失败。
- [ ] 按设计实现接口，禁止默认替代缺失数据。
- [ ] 重跑同一命令，预期 OK。
- [ ] 只提交本任务路径。

### Task 5 分段研究入口
Files: alpha/family_run.py，alpha/test_family_run.py

Interfaces: 按 discovery、internal、final 控制数据上界，写入摘要、配对差、模型清单、验收记录。

- [ ] 写失败测试覆盖锁后变更、二次验收及不合格候选禁止访问最终结果。核心断言 `assert not review["promoted"]`。
- [ ] 运行 `python -m unittest alpha.test_family_run` 确认缺失实现导致失败。
- [ ] 按设计实现接口，禁止默认替代缺失数据。
- [ ] 重跑同一命令，预期 OK。
- [ ] 只提交本任务路径。

最后运行 `python -m unittest discover -s tests` 和 `python -m unittest discover -s alpha -t .`，对本地归档运行一次受控研究。每个阶段保留逐种子记录与净值，未通过则不启动最终验收，独立复核后只报告观察结果。
