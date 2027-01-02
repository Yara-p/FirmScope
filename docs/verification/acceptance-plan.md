# 整体验收计划（SPEC §15）

基于 main `f1801b6`，2026-12-08。批准前只做了不耗额度的检查：读文档和数据库、`extract --dry-run`、pytest、`npm run build`。

已跑：pytest **257 passed**（1 条 openpyxl 警告）；`npm run build` **通过**（只有 chunk > 500 kB 的体积警告）。

## 0. 现状（从数据库查到）

| 公司 | 用途 | 最新申报 | LLM 抽取现状 |
|---|---|---|---|
| MSFT | 财年 6 月、多分部 | 10-K 2026-07-29 · 10-Q 2026-10-28 | 画像 / 风险 / MD&A / 言行对照已完成；**Financial Summary、Overall Summary 未生成（pending）** |
| AAPL | 财年 9 月、回购 | 10-K 2026-11-03（之后没有 10-Q） | 同上，两个小结未生成 |
| CHTR | 高杠杆、债券 | 10-K 2026-01-30 · 10-Q 2026-11-06 | 只做了债务条款和契约（债券 tab）；**公司信息 tab 的 LLM 模块都没抽** |
| JPM | 银行，测“暂不支持的行业” | 10-K 2026-02-13 · 10-Q 2026-11-03 | 都没抽 |

核对清单 `*_checks.md`（今天 23:15 生成）：MSFT 1 项需要核对（债券清单面值 vs Total Debt 差 14.5%），CHTR 1 项（FY2021 EPS 勾稽差 $0.36），AAPL 0 项。CHTR 显示“FMP 免费档不覆盖”，符合预期。

## 1. 数字核对（不耗额度）

每家公司对照**最新 10-K 原始 HTML**（`docs/verification` 里的 SEC 链接，本地已有缓存），读三张报表的表格，和页面显示值逐项比较：

- 利润表：Revenue、Gross Profit、Operating Income、Net Income、Diluted EPS、Diluted Shares
- 资产负债表：Total Assets、Total Liabilities、Equity、Cash、Total Debt
- 现金流量表：CFO、Capex、FCF（= CFO − Capex，看公式）、回购、SBC
- 三年核心财务表：当年和前两年，同比按申报值重算
- 公司特有：
  - MSFT：分部收入（3 个分部）和分部附注一致；10-Q 单季和 TTM 抽 2 个指标手算（YTD 做差）
  - AAPL：回购金额、稀释股数 5 年变化、Net Shareholder Yield 公式
  - CHTR：Total Debt、Net Debt / EBITDA、EBITDA / Interest、到期墙各年金额和债务附注到期表一致；债券清单抽 5 只对照附注（票息、到期日、面值）
  - JPM：只看提示，不核对数字
- 估值 tab：股价日期和 Alpha Vantage 一致，P/E、EV/Sales、FCF Yield 用页面上的分子分母手算一遍
- 不一致项：判断是代码问题还是口径差异，记录出处链接

方法：脚本读本地缓存的原始 HTML / XBRL 实例，和 API 返回值对比（只读，不写库）；另在浏览器里打开每家 2–3 个 SEC 链接，确认链接能打开、指向正确的申报。

## 2. 页面检查（浏览器，浅色 + 深色）

启动 `.claude/launch.json` 的 backend + frontend，每家公司逐个 tab 看：

| Tab | 看什么 |
|---|---|
| 主页 | 搜索（代码 / 名称 / 行业）、收藏同步、收藏卡片红旗 |
| 公司信息 | 关键财务卡片和表格、数据复核默认收起且只在不一致时显示 ⚠、红旗、画像 / 板块 / 风险 / 战略 / 言行对照、小结；每条 LLM 输出的出处能点开且指向正确 accession / Item |
| 行业 | Damodaran / QFR 基准带来源和日期，“高于 / 接近 / 低于” |
| 估值与投资 | 估值指标、策略、DCF 情景切换、估值区间、反推增长、投资逻辑、总结 |
| 公司导航 | 两版均仅显示公司信息、行业、估值&投资、AI 对话和我的笔记。原有 `/credit` 链接返回同一公司的信息页，估值继续使用净债务。 |
| AI 对话 / 我的笔记 | 分别打开对话历史和笔记列表 |
| 通用 | 划词菜单、聊天窗口、用量圆环、缺数据显示原因、深色切换 |
| JPM | 每个 tab 都有“银行业不适用通用指标体系”提示，不报错、不出编造的数 |

每个页面看 console 和网络错误；截图存到 scratchpad，报告里只写结论。

## 3. 会消耗 Claude 订阅额度的步骤（需要你批准）

dry-run 结果（输入 token 为粗估；以往实际调用次数比 dry-run 多，例如画像实际用了 4 次、MD&A 每份 2–3 次，所以下面给区间）：

| 选项 | 内容 | 调用次数 | 输入 tokens |
|---|---|---:|---:|
| A. MSFT + AAPL 小结 | summarize_financials + summarize_company，各 2 次 | 4 | ≈ 1 万 |
| B. CHTR 公司信息 tab | 画像、风险、风险对比 ×2、MD&A ×1、小结 ×2（言行对照已删除，2026-12-08） | 7–12 | ≈ 4.5 万 |
| C. JPM 公司信息 tab | 同上；MD&A 每份约 11 万 tokens | 8–18 | ≈ 42 万 |
| D. 交互功能抽查 | 划词解释 1 次、聊天 1 次（MSFT）；估值 AI 解读 1 次（MSFT） | 3 | ≈ 6 万 |
| E. MSFT 债券契约 | 债券 tab 的“抽取条款”按钮（CHTR 已做过） | 1–2 | ≈ 4 万 |

建议：**做 A + B + D**（约 14–19 次、约 12 万输入 tokens）。暂不支持的行业保留银行、保险、REITs、公用事业（用户 2026-12-08 确认保留公用事业）。C 不做：JPM 只需验证“暂不支持”提示，LLM 模块显示“未抽取”正好也能测缺数据提示。E 可选。

不需要大量下载：数字核对用本地缓存；CHTR 抽取所需原文已在库里（dry-run 能算出 token 数）。如果缓存缺某份 HTML，会单独下载 1 份（几 MB）。

## 4. 产出

`docs/verification/acceptance-report.md`：按公司 × tab 列通过 / 不通过 / 存疑，每项附 SEC 链接；最后列问题和修复建议，等你确认再修。不提交 git。
