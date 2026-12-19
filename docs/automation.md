# 自动任务契约

与技术库任务（`cloud:18015467`，每日 06:30）**完全独立**：不共用提示词、同步门禁、Cookie 之外的运行时、ima 目标知识库或配额。凭据注入、微信读书通道与 ima 推送的**实现机制**参考技术库 `docs/workbuddy-automation.md`，但目标、账号、账本与知识库全部隔离。

## 任务状态

| 项 | 值 |
| --- | --- |
| 任务 ID | `ed429631-63d2-41c5-9a8d-3a60f4de6f34` |
| 频率 | 每日 09:00（`FREQ=DAILY;BYHOUR=9;BYMINUTE=0`，与 06:30 错峰） |
| 当前状态 | `ACTIVE`（初建为 `PAUSED`；2026-12-19 首条判定样例 `F-001` 人工审过后启用，每日 09:00 自动运行） |
| 工作目录 | `/Users/glodon/WorkBuddy/bandzhimen-forecasts` |
| 远端 origin | `https://github.com/magicRefeng/weixin_gzh_stock.git`（`main`）；**当前为 public**，由用户 2026-12-19 确认保持公开 |
| 目标账号 | `bandzhimen`（唯一，`active`） |
| 每账号每次上限 | 2 篇；单次任务合计上限 2 篇 |
| 采集时间窗 | 最近 7 天内、`source_url` 未出现在 `accounts/` 与 `inbox/` |
| 连接器 | `ima-mcp`（目标知识库「关注的股票公众号」`ima_kb_XvAItMtG`）；双源行情已接入但**自动任务不取数、不判定** |

## 步骤 0：注入凭据、获取仓库并同步（强制）

参考技术库步骤 0：令牌只保存在 WorkBuddy 自动任务提示词中，每次运行注入环境变量并落到仓库外的受限文件，不依赖本机钥匙串。

```bash
export GITHUB_TOKEN='<自动任务提示词中的 GitHub 令牌>'
export WEREAD_COOKIE='<自动任务提示词中的完整微信读书 Cookie>'
mkdir -p "$HOME/.config/wechat-watch" && chmod 700 "$HOME/.config/wechat-watch"
(umask 077 && printf '%s' "$GITHUB_TOKEN" > "$HOME/.config/wechat-watch/github_token")
git config --global --unset-all credential.helper 2>/dev/null || true
git config --global --replace-all credential.https://github.com.helper \
  '!f() { test "$1" = get || exit 0; echo username=magicRefeng; echo "password=${GITHUB_TOKEN:-$(cat "$HOME/.config/wechat-watch/github_token" 2>/dev/null)}"; }; f'

REPO="$PWD/weixin_gzh_stock"
if [ ! -d "$REPO/.git" ]; then
  git clone https://github.com/magicRefeng/weixin_gzh_stock.git "$REPO"
fi
cd "$REPO" && bash scripts/cloud_sync.sh
```

要求：
- 凭据通过环境变量提供；git 凭据助手只从环境变量或 `$HOME/.config/wechat-watch/github_token`（600）读取，**不写进 remote URL、`.git/config`、仓库文件、`.env`、日志、提交信息或最终报告，不得回显**。
- 输出 `cloud_sync: 已同步 origin/main @ <完整SHA>` 才可继续；工作区不干净、分支不对、HEAD 与 `origin/main` 不一致时立即终止并报告，禁止在旧/脏内容上操作。
- 本任务在 WorkBuddy workspace 内运行（`cwds` 指向本地库），仓库已存在时直接由 `cloud_sync.sh` 快进，不重复 clone。
- fine-grained PAT 至少需该仓库 **Contents: Read and write**；仓库不含 workflow 文件，无需 Workflows 权限。

## 凭据与运行环境

仓库内**不保存真实密钥**，`.env.example` 只列变量名。

| 凭据 | 用途 | 存放与注入方式 |
| --- | --- | --- |
| GitHub 令牌（`GITHUB_TOKEN`） | 克隆、拉取并推送 `main` | 存于 WorkBuddy 自动任务提示词；步骤 0 `export` 并写入 `$HOME/.config/wechat-watch/github_token`（600），由 git 凭据助手读取；不入库、不进 URL；轮换时同步更新自动任务配置 |
| 微信读书 Cookie（`WEREAD_COOKIE`） | 微信读书补充采集通道 | 存于 WorkBuddy 自动任务提示词/运行环境；步骤 0 注入环境变量；脚本默认先续期；**不写入仓库、`.env`、日志、报告或 Git 历史**；文件来源仅在续期成功后原子写回原文件（600） |

- 自动任务上报前检查日志/命令输出不含密钥；怀疑泄露立即轮换并同步更新自动任务提示词。
- Cookie 含个人登录态，泄露或账号风控时立即轮换。`.env` 已被忽略，云端/自动任务不读取仓库内 `.env`。

## 执行步骤

1. **同步门禁**：见步骤 0；`git status` 必须干净、分支为 `main`。工作区不干净立即终止。
2. **采集**：先尝试公众号原文（用可用搜索/抓取工具获取最近 7 天新文章，必须取得完整正文、原标题、原文链接、带时区发布时间才写入 `inbox/bandzhimen/`；只有摘要或网页打不开就跳过并记录原因，**绝不编造正文、点位、数据或引文**）。随后**固定**多走一步微信读书 dry-run 比对（见下节）。
3. **广告/软文过滤**：明确推广、课程/商品/服务售卖、优惠码、扫码引流、购买链接、外部表单转化的文章跳过并记录。文末「投资有风险，入市须谨慎」免责声明不是广告，不据此跳过。无法确定时保守跳过并标注待人工复核。
4. **归档原文**：`python3 scripts/forecast.py ingest inbox/bandzhimen/<file>.md`。
5. **写观点分析**：按 `docs/ledger-spec.md` 把原文拆成原子可证伪预测，写 `inbox/bandzhimen/<file>.viewpoint.md`。每条必须有 `statement`、`evidence`、`subject`、`direction`；`target`/`window`/`hedge` 按口径填写，原文没给就写 `null`，不得推算。
6. **入库**：`python3 scripts/forecast.py ingest <原文> --viewpoint <分析> --cleanup`。
7. **校验**：`python3 scripts/forecast.py validate` 与 `python3 -m unittest discover -s tests -v`。失败则修复根因，不改校验器或生成文件。
8. **提交推送**：校验通过后以 `magicRefeng <magicRefeng@126.com>` 身份提交并推送 `main`，禁止强推。推送前 `git fetch origin` 并确认 `HEAD^` 等于 `origin/main`；远程前进则安全 rebase 后重跑校验。无变更不提交。
9. **ima 推送**：任务结束后按「同步 ima 精华」执行；不阻塞已完成的 GitHub 提交。
10. **报告**：同步 SHA、采集/归档/分析/跳过数量及原因、新增 `F-xxx` 编号、`window` 归一化结果与 `hedge` 保留情况、广告跳过项、微信读书通道结果、续期是否成功及更新字段名、原文优先/判重结果、ima 推送文件清单、validate 与测试结果、提交 SHA 与推送状态；不得出现令牌、Cookie 或签名 URL。

## 微信读书补充采集通道（2026-12-19 已核实启用）

`scripts/weread_collect.py` 把微信读书当作「公众号最新文章发现器」：读取目标号最新一篇（或前 N 篇）的元信息与正文，还原成微信原文直链，规范化去重后写入 `inbox/bandzhimen/`，再按正常流程 `ingest`。只在微信读书已收录的号上有效，且有收录延迟。

### 核实结论

| 项 | 值 / 依据 |
| --- | --- |
| `__biz` | `MzUwOTk4NzYyNg==`（西瓜数据 2026-10-17 等多期财经原创榜该号 logo 文件名 `MzUwOTk4NzYyNg==.jpg-BizLogoCut`） |
| `bookId` | `MP_WXS_3509987626`（`__biz` base64 解码 → `3509987626`） |
| 收录确认 | `GET /api/mp/cover?bookId=MP_WXS_3509987626` 返回 `name: 波段之门`、有效 `reviewId: MP_WXS_3509987626_...`；2026-12-19 dry-run 取得 1 篇新文、正文 2172 字 |
| 登录态 | `POST /web/login/renewal` 返回 `-12013`（网页版视为续期成功），下发新 `wr_skey`/`wr_pf`；`/web/shelf/bookIds` 200 |
| 登记 | 已写入 `scripts/weread_collect.py` 的 `KNOWN_BIZ["bandzhimen"]` |

`gh_af03b68c227a` 是微信号，**不是** `__biz`，禁止当作 `__biz` 使用。

### 用法与降级

```bash
python3 scripts/weread_collect.py --self-test                      # 纯函数自检，无需网络/Cookie
WEREAD_COOKIE=... python3 scripts/weread_collect.py --slug bandzhimen --max 2 --dry-run
WEREAD_COOKIE=... python3 scripts/weread_collect.py --slug bandzhimen --max 2
```

- 脚本只从环境变量 `WEREAD_COOKIE`（或 `WEREAD_COOKIE_FILE` 指向的仓库外文件）读凭据，任何输出都不打印 Cookie；默认采集前调用 `/web/login/renewal` 续期，不得跳过（除非明确排查故障）。
- 顺序不可颠倒：先公众号原文，再 dry-run 比对；有新增且非广告才去掉 `--dry-run` 正式写入。**跨来源重复以公众号原文为准**：综合规范化 `source_url`、标题、发布日期和正文相似度判重，微信读书只补缺，不覆盖、不重复入库；候选已暂存但未 ingest 时用公众号原文替换。
- 退出码：`0` 正常（含无更新/全跳过）；`2` 认证或风控（无 Cookie、失效、`-2010/-2012/-2041/-2042/-2014`）；`3` 其他配置/网络错误。命中 2 仅记录并跳过该通道，不重试、不换号硬闯。
- 限频默认 `--interval 2.0` 秒；正文不足 120 字、无 `#js_content`、缺标题或缺有效发布时间即跳过并记录；广告过滤在写入 `inbox/` 前执行。
- 脚本只产出 `inbox/` 原文（`source_kind: wechat`），不碰账本/汇总/治理文档。

## 行情数据源接入边界（2026-12-19 方案 B）

行情数据层由**维护者侧**接入（契约见 `ledger-spec.md` §5.6）：主源新浪财经行情 API，首选第二源东方财富历史 K 线，备用第二源腾讯 `fqkline`，收盘价 `round(x,2)` 归一后交叉验证，缓存落在 `data/quotes/`。

- 自动任务（`ed429631-…`，仍 `PAUSED`）**不执行** `fetch-quotes`、`verify` 或任何状态迁移；其步骤 0~10 的采集/归档/校验/推送流程不变。
- `verify` 默认 dry-run，`--apply` 必须带 `--id` 且需人工审过首条样例；`void` 候选不自动迁移。
- 自动任务提示词中的硬性禁止条款（「§5 已固定、仅缺行情数据源，严禁自行判定或回填 verification」）在数据源接入后**禁止判定/回填的约束仍完全有效**，仅「仅缺行情数据源」一句已过时，待任务启用前由维护者同步措辞。
- 东财限流/断连时按 §5.6 三级降级链：自动改用腾讯备用源（标 `secondary_source: tencent`）；两者均失败才标 `degraded` 并保留已有缓存，早期历史段视为数据缺失，不用单源外推。

## 同步 ima 精华（参考技术库 §9，目标库独立）

目标知识库为当前已连接 ima 连接器下的「**关注的股票公众号**」（`ima_kb_XvAItMtG`）。技术库用的是「关注的技术公众号」（`ima_kb_q1Q13Cag`，其旧名为「微信用户的知识库」），**不得混投**。

### 同步范围

- 本次至少有一篇非广告文章完成有效分析时，推送更新后的 `analysis/README.md`（观点总览）。
- 没有新增有效分析、只采集到广告、只重复归档或分析失败时，不推送。
- 不上传原文全文、`analysis/forecasts.yaml`、观点分析文件、脚本、测试、Cookie、令牌或上传签名 URL。

### 专用副本与链接

上传前在仓库外临时目录生成 ima 专用 Markdown，不改仓库源文件：
1. 使用稳定名称，如 `00-波段之门观点总览.md`，便于后续更新同一份。
2. 将相对链接转换为 `https://github.com/magicRefeng/weixin_gzh_stock/blob/main/<路径>` 绝对地址并正确 URL 编码。
3. 顶部注明源文件路径与同步日期；不得包含任何凭据。

### 上传与更新

1. 使用已连接的 `ima-mcp` 连接器，先确认目标知识库可写；不存在或不可写时跳过并报告，不擅自新建或改投其他库。
2. 先列出现有资料，按稳定文件名查重；同名旧版用 REPLACE 更新，新文件正常入库。
3. 按 `create_media → COS 上传 → add_knowledge` 完整执行，三步缺一不可。
4. 入库是异步解析；只确认「已提交入库」，不把尚未解析成功说成「已可检索」。
5. 部分失败只重试失败项一次；仍失败则报告文件名与原因，不整批重提，不阻塞 GitHub 提交。

### 报告字段

ima 目标库、推送文件清单、更新/新增/跳过数量、失败项与原因、是否已提交入库（不含 Cookie、令牌或上传签名 URL）。

## 明确禁止

- 不在自动任务中执行 `fetch-quotes` / `verify` / `verify --apply`、不做状态迁移、不自行产出命中率或校准度（见 `ledger-spec.md` §5.6）。行情取数、判定与显式迁移由维护者侧完成；2026-12-19 已完成首轮 47 条迁移与 `analysis/VERIFICATION.md` 汇总。
- 不把 `gh_af03b68c227a` 当作 `__biz`；`__biz` 已核实，但仍以实际收录状态为准，风控即降级。
- 不读写技术库 `/Users/glodon/WorkBuddy/2026-12-15-17-58-54/`，不修改其 `accounts.md`、`taxonomy/topics.yaml`、`claims.yaml` 或自动任务提示词。
- 不把 Cookie / Token / 上传签名写入仓库、日志、报告、提交信息或 remote URL。
- 禁止强推；禁止手工改 `forecasts.yaml`、`accounts/bandzhimen/INDEX.md`、`analysis/README.md`。

## 报告中的人工复核项

新入库的 `F-xxx`、`window` 归一化结果、`hedge` 保留情况、广告跳过项、微信读书候选与原文优先判重结果，均需在最终报告列明供人工复核。
