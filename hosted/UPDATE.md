# 仅本人可见的 F2 研究报告更新

仅通过 Sites 官方私有服务接口访问本项目，不向用户展示凭据。严禁下单或公开转发。
1. GET /status，必须是 F2。下载 /runner.zip，逐字节验证 SHA-256 等于 status.bundle。在临时隔离环境使用 Python 3.13 和包内 requirements.lock。执行 python -m cloud.release check 校验白名单与摘要。美股休市且没有新增收盘时只报告核验状态。
2. 执行 python -m tech.server update 与 python -m forward.run。前者核验基础数据，其中的旧策略对照与排名不能进入简报。后者执行 F2 每行检查。确认输出 version=F2，digest 等于状态中的 code，25 家按代码排序，decisions 的每项均为 null。缺失预测留空，次年营收和 EPS 必须直接等于机构公开原值。不得自行截断、加权、填补或生成交易建议。20% 是回撤目标，不能由此倒推出持仓。新指引变更未经复核时仅标记并附来源。
3. POST /sync，Content-Type 为 application/json，X-Report-SHA256 为 forward/output/report.json 原始字节 SHA-256，直接传同一文件字节。GET /status 与 /report.json 核对 F2、code、day、id、报告摘要、source=archive。失败可重试一次，仍失败须保留旧结果并报告原因。
4. 中文简报只报来源日期、各公司预期变动、披露证据与缺口，重点看 NVDA、GOOGL、TSLA。分析师目标价不能当作合理价值或买点。不得恢复 F1 五股名单、仓位、买点、打分及其衍生决策。
5. 独立 R1 回测附页只在 F2 核验后刷新。执行 python -m cashroa.replay 并检查 cashroa/output/<批次 id>/study.json 的 id 和 day 与 /status 一致。沿用第 3 步的校验方式，将此文件的原始字节与对应 SHA-256 提交到 /study-sync。读回 /study.json 核对摘要。休市无新数据时只需核对是否同批次。R1 失败时保留已核验 F2，报告附页待更新。不得把历史实验变成 F2 结论、简报交易建议或自动订单。
