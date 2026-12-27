# 美股研究 · 私有定时任务

这份部署包只准备了工作流和可复核源码。生成 ZIP 不会创建仓库、推送代码、开通计费、启动定时任务或同步回本机。任务启用后由 GitHub 托管的 Linux 运行器计算，个人电脑可以关机。此包不会启动网页服务器，不提供公网地址，不读取持仓，也没有下单功能。

## 生成与部署

源码仓库用于版本管理。仅在按下文生成并部署独立的私有包、手动验证成功后，才在部署仓库的 Actions 变量中设置 `USLAB_SCHEDULE_ENABLED=true` 启用定时计算。未设置时定时触发会跳过计算。

在本机 uslab 根目录执行以下命令。部署包本身不含本地打包程序和测试。

~~~powershell
.\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests -p test_cloud.py -v
.\.venv\Scripts\python.exe -X utf8 -m cloud.package
Get-FileHash -Algorithm SHA256 .\cloud\build\uslab.zip
~~~

可在本机源码目录运行 `python -m cloud.rehearse --consensus <已核验的机构预期批次名>`。它重新构建 ZIP，在临时目录按原始批次编号复制当前已收盘行情与指定预期，重新发布精简策略并运行前瞻、归档、摘要校验。结果保留在 cloud/build/rehearsal.json。预演完成后临时副本自动清理。预演只验证本机解释器、缓存和计算路径，无法检验 GitHub 运行器能否访问行情网站。

程序按白名单读源码，检查 JSON、编译 Python、回读 ZIP 并打印 SHA-256。只分发行情采集、核验、研究计算及命令行入口，前瞻模块限 forward 目录顶层 Python、template.html 和 inputs 目录顶层 JSON。这里应只放公开研究输入。打包时移除桌面服务、个人建仓时间和指定股票加仓设置，原策略的偏好列沿用基础组合权重。资金计算、本机页面、缓存、旧报告、日志、个人仓位和 Python 虚拟环境均未打包。文件名筛查不能代替发布前对新增研究源码与输入的审阅。

1. 将检查过的 ZIP 内容解压到一个独立的 GitHub 私有仓库根目录。保留隐藏的 .github 文件夹和 .gitignore，确保工作流位于 .github/workflows/research.yml。避免直接发布本机工程或提交压缩文件本身。部署包已忽略云端运行目录 cache/、forward/output/。
2. 在仓库中允许 Actions 运行 GitHub 官方 actions，保留只读仓库权限。建议在仓库 Actions secrets 设置 SEC_USER_AGENT，仅供抓取步骤使用。按 [SEC 官方说明](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data) 使用真实的应用名称和运维联系地址。未配置时沿用抓取器默认标识，可能被拒绝。勿在代码、页面或日志中写入联系信息或券商资料。
3. 手动运行 US equity research。首次验证要确认最新交易日、来源校验和两份产物全部成功。随后每周一至周五美东 18 点 37 分排队，自动处理夏令时和美股假日，手动任务核验最近已完成的交易日。[定时任务](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule) 读取默认分支，可能延迟或遗漏。
4. 任务使用 Ubuntu 24.04 和 Python 3.13，按 requirements.lock 安装预编译包。源码或指引更新后，从本机重新生成完整部署包并同步变更。清单不匹配时任务会中止。打包采用 UTF-8 和 LF，部署应保留原文件字节。

工作流依次执行以下步骤，均在解压的独立目录运行。手动测试归档时请使用新的目录，避免覆盖已有 cloud/artifacts/。

~~~text
python -m pip install --only-binary=:all: -r requirements.lock
python -m cloud.release check
python -m tech.server update
python -m forward.run
python -m cloud.release archive
~~~

前瞻模块可读取新行情、财报及其自身实现的外部数据源。静态 inputs 文件需要重新核验更新。每次从头建立快照并重算滚动窗口。此任务不自动编辑估值假设，不保证历史指引一直有效，也不在两次任务间保留训练进程。第三方接口可能因共享出口、频率限制、数据更新延迟而拒绝或缺少数据。失败时检查 Actions 日志和运行摘要，调整来源或等待其恢复后手动重跑。若需失败提醒可在 GitHub 通知设置中选择 Actions 失败通知。

## 归档与复核

每次运行只打包最新通过验证的一批原始响应，要求全部来源和同交易日报告齐全。未通过时不发布新报告。报告保留 14 天，压缩数据保留 2 天。每次压缩数据超过 65 MiB 或报告四项合计超过 6 MiB 时停止上传。频繁手动运行或与其他项目共用存储仍可能达到额度，详见 [GitHub Actions 计费](https://docs.github.com/en/billing/concepts/product-billing/github-actions)。未开通额外付费项目。运行前检查可用额度及预算限制。

- report 文件内打开 index.html 可离线查看报告，forecast.csv 含逐股情景和三年预测，report.json 与 ready.json 供程序核验。audit.json 记录源码提交、Python 版本、输入及文件摘要。manifest.json 和 consensus-manifest.json 记录原始来源、抓取时间与摘要。
- snapshot 文件含 cache/tech/current.json、对应批次的 manifest、research、models、清单里的原始文件及 cache/consensus 的预期数据批次。对照报告中 snapshotSha256，再将原始数据解压到采用同一提交的独立部署目录。通过以下命令离线重算历史行情、财报因子和策略并解析预期。命令不覆盖当前批次。

~~~text
python -c "from tech.strategy import build; from tech.server import CACHE, POINTER, read; r, models=build(CACHE/read(POINTER)['id']); print(r['date'], r['picks'], len(models))"
python -c "from tech.server import CACHE, POINTER, read; from forward.consensus import load; d=read(CACHE/read(POINTER)['id']/'manifest.json')['session']; print(len(load(next((CACHE.parent/'consensus').iterdir()),d)))"
~~~

过期行情不能作为当日新报告发布。前瞻计算还依赖运行时对应提交中的源码与指引。重新联网会得到不同的分析师预期，请保留对应报告和来源清单作对照。不要将原始行情重新公开分发。

工作流固定到 GitHub 官方发布的 [checkout v7.0.1](https://github.com/actions/checkout/releases/tag/v7.0.1)、[setup-python v7.1.0](https://github.com/actions/setup-python/releases/tag/v7.1.0) 和 [upload-artifact v7.0.2](https://github.com/actions/upload-artifact/releases/tag/v7.0.2) 对应提交。
