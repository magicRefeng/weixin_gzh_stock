# archive/ · 离线档案通道

> 2026-12-19 用户确认新增的第二采集通道。用于承接 `波段.zip` 与 `市场等37个文件.zip` 中**无法取得可核实 `mp.weixin.qq.com/s` 原文链接**的本地导出档案，以及**其他公众号**的外部参考文章。**不改** `normalize_url`、校验器、`analysis/forecasts.yaml` 或任何既有契约。

## 为什么另起通道

`forecast.py ingest` 的 `source_url` 必须是公网 `mp.weixin.qq.com/s` 链接（`scripts/fxlib/utils.py::normalize_url` 硬性约束），且 `article_uid` 由账号+日期+URL 派生。两个压缩包里 37 个 docx、6 篇纯图 PDF 没有原文链接，9 篇 PDF 的链接已删除/触发验证页，3 篇 PDF 的注释 URI 其实是正文引用的历史文章链接——**不能编造 URL 塞进正式账本**。用户确认按「新建离线档案通道」处理，与正式原文并列、字段口径明确标注。

## 三类归属（共 80 篇）

| 类别 | 数量 | 去向 | 口径 |
| --- | --- | --- | --- |
| `formal` | 22 | `accounts/bandzhimen/articles/` + `analysis/viewpoints/` → `forecasts.yaml` | 注释 URI 核实为本文原文链接、nickname 为「波段之门」、抓到准确 `var ct` 与正文；按仓库既有契约走 `ingest` |
| `offline` | 54 | `archive/offline/` | 无可用/可核实原文链接的本地导出档；不进入预测账本、不占 F-xxx 编号 |
| `external` | 4 | `archive/external/` | nickname 为「陶博士2006」(3) 或「君莫愁」(1)；用户确认作为外部参考，做图文教学分析但不并入本号方法论 |

完整字段见 [`archive/manifest.json`](./manifest.json)（`schema_version: 1`，`items[].id` 为 `A-001`~`A-080`）。

## 字段口径（严格标注，不推算）

`published_at` 有四种来源，`date_basis` 逐篇标明：

| 口径 | 篇数 | 说明 |
| --- | --- | --- |
| 公众号原文 `var ct`（准确发布时间） | 28 | 由真实原文链接抓取，可靠 |
| 金山收藏助手收藏时间（非发布时间，仅作近似） | 9 | 收藏日可能晚于发布日最多 137 天，**不可当作发布时间** |
| 文件名日期（推定，未核实） | 6 | 6 篇 2026 年纯图 PDF，取 `YYYYMMDD` 文件名 |
| 不可考 | 37 | 37 个 docx 无日期信息 |

`url_verified` 取值：`self`（25，注释 URI 即本文链接）/ `deleted`（5）/ `captcha`（3）/ `citation`（3，实为正文引用链接）/ `unavailable`（1）/ 无链接（43）。只有 `self` 且 nickname 为「波段之门」的 22 篇进入 `formal`。

## 图文资产

| 目录 | 内容 |
| --- | --- |
| `assets/sheets/` | 79 张联系表 JPG，每篇一张，每页/每图带编号，用于定位含走势图的页面 |
| `assets/pages/` | 6 篇纯图 PDF 的全部 50 张页面图（无文字层，正文只能靠页面图读取），按 `<tag>/pNN.png` |

原始压缩包位于工作区 `/Users/glodon/WorkBuddy/2026-12-19-18-08-50/`，渲染产物临时落在 `/tmp/wxpack/render/`。纯图 PDF 的页面图已入仓库，故这 6 篇可长期复核；其余档案有文字层 + 联系表可复核。

## 与教学内容体系的关系

`analysis/teachings/` 把 80 篇中**文字与对应图片所表达的教学内容**按 7 个主题 + 图文案例索引结构化沉淀，摘录逐字引用、跨同文多版本去重；`archive/offline|external/*.md` 则逐篇记录来源口径、图文配对、走势分析与教学要点。含时点/方向/点位判断的正式原文另按 `docs/ledger-spec.md` 拆成 F-xxx，其 viewpoint 的 `body` 设「图文对应」小节说明该篇走势图与文字的关系。

## 已识别的口径问题（供人工复核）

1. **注释 URI 不总是本文链接**：3 篇 PDF 的注释 URI 指向正文引用的历史文章（如《这篇文章，等了太久》指向《后市怎么走？5月11日，我写了什么？》），已标 `citation` 并排除出 `formal`。
2. **收藏时间 ≠ 发布时间**：最大差 137 天（《240901 蓝色钻石公式》），一律以抓取到的 `ct` 为准；无 `ct` 的标明近似/推定口径。
3. **同文多版本 docx**：5 组共 13 个文件正文开头完全相同、图片数递增（如《2025年有没有春季行情》/3/4/5）。manifest 的 `notes` 已标注，教学体系按组去重引用。
4. **docx 内嵌图 CRC 字段有误**：218 张图的 CRC 校验失败但压缩数据完好，已绕过 CRC 读出并导出；数据本身为有效 PNG。
5. **外部参考边界**：4 篇别号文章只在 `archive/external/` 与教学体系中作对照，不代表「波段之门」观点，不纳入单账号口径统计。
6. **纯图 PDF 无文字层**：6 篇 2026 年文章共 50 页，正文由页面图逐页审读，档案中的走势分析即来自该审读，不据图补写未见于文字的数据。
