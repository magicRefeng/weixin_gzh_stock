# 自动任务契约

与技术库任务（`cloud:18015467`，每日 06:30）**完全独立**，不共用提示词、同步门禁、Cookie 之外的运行时、ima 目标知识库或配额。

## 任务状态

| 项 | 值 |
| --- | --- |
| 任务 ID | `ed429631-63d2-41c5-9a8d-3a60f4de6f34` |
| 频率 | 每日 09:00（`FREQ=DAILY;BYHOUR=9;BYMINUTE=0`，与 06:30 错峰） |
| 初始状态 | `PAUSED`，待人工审过首篇入库样例后再切 `ACTIVE` |
| 工作目录 | `/Users/glodon/WorkBuddy/bandzhimen-forecasts` |
| 目标账号 | `bandzhimen`（唯一，`active`） |
| 每账号每次上限 | 2 篇；单次任务合计上限 2 篇 |
| 采集时间窗 | 最近 7 天内、`source_url` 未出现在 `accounts/` 与 `inbox/` |
| 连接器 | **空**（创建时被自动带上 `ima-mcp`，已显式清空；行情数据源未接入、ima 未确认独立知识库） |

## 执行步骤

1. **同步门禁**：`git status` 必须干净、分支正确；有远端时先快进到 `origin/main`。工作区不干净立即终止。
2. **采集**：用可用搜索/抓取工具获取最近 7 天新文章，必须取得完整正文、原标题、原文链接、带时区发布时间才写入 `inbox/bandzhimen/`；只有摘要或网页打不开就跳过并记录原因，**绝不编造正文、点位、数据或引文**。
3. **广告过滤**：明确推广、课程/商品/服务售卖、优惠码、扫码引流、购买链接、外部表单转化的文章跳过并记录。文末投资风险免责声明不是广告，不据此跳过。无法确定时保守跳过并标注待人工复核。
4. **归档原文**：`python3 scripts/forecast.py ingest inbox/bandzhimen/<file>.md`。
5. **写观点分析**：按 `docs/ledger-spec.md` 把原文拆成原子可证伪预测，写 `inbox/bandzhimen/<file>.viewpoint.md`。每条必须有 `statement`、`evidence`、`subject`、`direction`；`target`/`window`/`hedge` 按口径填写，原文没给就写 `null`，不得推算。
6. **入库**：`python3 scripts/forecast.py ingest <原文> --viewpoint <分析> --cleanup`。
7. **校验**：`python3 scripts/forecast.py validate` 与 `python3 -m unittest discover -s tests -v`。失败则修复根因，不改校验器或生成文件。
8. **提交推送**：校验通过后以仓库作者身份提交并推送 `main`；禁止强推。
9. **报告**：同步 SHA、采集/归档/分析/跳过数量及原因、新增 `F-xxx` 编号、校验与测试结果、提交 SHA 与推送状态。

## 明确禁止

- 不接行情数据源、不做状态迁移、不产出命中率或校准度（见 `ledger-spec.md` §5）。
- 不把 `gh_af03b68c227a` 当作 `__biz`；`__biz` 与微信读书收录状态未核实前不启用该通道。
- 不读写技术库目录，不修改技术库的 `accounts.md`、`taxonomy/topics.yaml`、`claims.yaml` 或自动任务提示词。
- 不把 Cookie / Token / 上传签名写入仓库、日志、报告或提交信息。

## 报告中的人工复核项

新入库的 `F-xxx`、`window` 归一化结果、`hedge` 保留情况、广告跳过项，均需在最终报告列明供人工复核。
