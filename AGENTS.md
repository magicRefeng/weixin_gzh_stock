# AGENTS.md

本仓库用于归档「波段之门」公众号的可证伪观点并预留事后检验接口。任何 AI Agent 在此操作时遵循以下约束。

## 先读规则

- 观点—验证口径与字段定义：`docs/ledger-spec.md`
- 自动任务契约：`docs/automation.md`
- 账号注册表：`accounts.md`
- 分析模板与判定规则：`prompts/`（若存在）或 `inbox/README.md`

## 硬性约束

1. **不要手工编辑自动生成或自动维护的文件**：`accounts/bandzhimen/INDEX.md`、`analysis/README.md`、`analysis/forecasts.yaml`。所有更新只经 `python3 scripts/forecast.py ingest` / `rebuild`。
2. **不要修改或重命名已归档的原文与分析文件**：`accounts/**/articles/**`、`analysis/viewpoints/**` 是档案。需要修正走 `docs/ledger-spec.md` 的修订流程。
3. **原文只能通过 `ingest` 归档**；脚本会拒绝覆盖、重复分析与失效引用。
4. **不编造数据**：`statement`、`evidence`、标的、方向、目标位、时间窗必须来自原文；不得编造点位、指数、引文或来源。原文没有的信息写入「局限与待验证」，而不是 viewpoints。
5. **不输出命中率**：`verification` 未接入可核验行情数据源前，任何状态判定、命中率、校准度都不得产出。宁可留 `pending`，也不要凭印象回填。
6. **全量归档**：不得因为观点看起来会错就跳过；事后偏差会破坏整个库的价值。
7. **广告/软文过滤**：明确标注推广、课程/商品/服务售卖、优惠码、扫码引流、购买链接的文章跳过并报告。文末的投资风险免责声明 ≠ 广告，不据此跳过。
8. **完成后运行** `python3 scripts/forecast.py validate` 与 `python3 -m unittest discover -s tests -v`。校验失败时修复根因，不要改校验器或生成文件来「通过」。
9. **独立运行**：本库不读写技术库目录，不共用账本、专题注册表、ima 目标知识库或自动任务提示词。
10. **凭据**：Cookie / Token 只在运行环境或系统凭据存储，不写入仓库、日志、提交信息或报告。`.gitignore` 已忽略 `.env` 与 `output/`。

## 采集通道状态（待核实）

微信读书补充通道需要该号的 `__biz`（base64 形式），而目前只掌握微信号 `gh_af03b68c227a`，且未确认该财经号是否被微信读书收录。在补齐 `__biz` 并确认收录前，采集以公众号原文/可用搜索抓取为主；不得把 `gh_` 当作 `__biz` 使用。
