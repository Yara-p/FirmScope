# CHARTER COMMUNICATIONS, INC. /MO/（CHTR）数据复核报告

复核时间 2026-12-08T23:15:39 · 基于 [10-Q 2026-11-06](https://www.sec.gov/Archives/edgar/data/1091667/000109166726000073/chtr-20260930.htm)

一致 26 · 口径不同 0 · 需要核对 1 · 暂无 0 · 过期数据源 0

规则：与 FMP 相对差 ≤ 2% 算一致，EPS 用绝对差 ≤ $0.01；超出时先换口径重算，能对上算“口径不同”。内部勾稽容差 0.1%。全部为规则判断，未使用 LLM。

## 需要核对

| 项目 | 期间 | 主来源 | 比较来源 | 差异 | 结果 | 说明 |
|---|---|---:|---:|---:|---|---|
| Net Income / Diluted Shares ≈ EPS | FY2021 | $24.47 | $24.11 | -0.36 | ⚠ 需要核对 | 可能：优先股股利、两类股法、稀释分子加回可交换单位损益、非持续经营损益 |

## 1. XBRL vs FMP

FMP 免费档不覆盖 CHTR

暂无。

## 2. 股价（Alpha Vantage vs FMP，实际收盘价）

| 项目 | 期间 | 主来源 | 比较来源 | 差异 | 结果 | 说明 |
|---|---|---:|---:|---:|---|---|
| Close Price |  | — | — |  | — 不覆盖 | FMP 免费档不覆盖 CHTR |

## 3. 内部勾稽（SEC XBRL）

| 项目 | 期间 | 数值 | 对照 | 差异 | 结果 | 说明 |
|---|---|---:|---:|---:|---|---|
| Assets = Liabilities + Equity | FY2021 | $142,491M | $142,491M | +0.00% | ✓ |  |
| Assets = Liabilities + Equity | FY2022 | $144,523M | $144,523M | +0.00% | ✓ |  |
| Assets = Liabilities + Equity | FY2023 | $147,193M | $147,193M | +0.00% | ✓ |  |
| Assets = Liabilities + Equity | FY2024 | $150,020M | $150,020M | +0.00% | ✓ |  |
| Assets = Liabilities + Equity | FY2025 | $154,213M | $154,213M | +0.00% | ✓ |  |
| Bond List ≈ Total Debt | 2025-12-31 | $94,756M | $94,617M | -0.15% | ✓ |  |
| Maturities ≈ Bond List | 2025-12-31 | $94,617M | $94,617M | +0.00% | ✓ |  |
| Net Income / Diluted Shares ≈ EPS | FY2021 | $24.47 | $24.11 | -0.36 | ⚠ 需要核对 | 可能：优先股股利、两类股法、稀释分子加回可交换单位损益、非持续经营损益 |
| Net Income / Diluted Shares ≈ EPS | FY2022 | $30.74 | $30.74 | +0.00 | ✓ |  |
| Net Income / Diluted Shares ≈ EPS | FY2023 | $29.99 | $29.99 | -0.00 | ✓ |  |
| Net Income / Diluted Shares ≈ EPS | FY2024 | $34.97 | $34.97 | -0.00 | ✓ |  |
| Net Income / Diluted Shares ≈ EPS | FY2025 | $36.21 | $36.20 | -0.01 | ✓ |  |
| Quarters Sum · Net Income | FY2021 | $4,654M | $4,654M | +0.00% | ✓ |  |
| Quarters Sum · Net Income | FY2022 | $5,055M | $5,055M | +0.00% | ✓ |  |
| Quarters Sum · Net Income | FY2023 | $4,557M | $4,557M | +0.00% | ✓ |  |
| Quarters Sum · Net Income | FY2024 | $5,083M | $5,083M | +0.00% | ✓ |  |
| Quarters Sum · Net Income | FY2025 | $4,987M | $4,987M | +0.00% | ✓ |  |
| Quarters Sum · Operating Income | FY2021 | $10,526M | $10,526M | +0.00% | ✓ |  |
| Quarters Sum · Operating Income | FY2022 | $11,962M | $11,962M | +0.00% | ✓ |  |
| Quarters Sum · Operating Income | FY2023 | $12,559M | $12,559M | +0.00% | ✓ |  |
| Quarters Sum · Operating Income | FY2024 | $13,118M | $13,118M | +0.00% | ✓ |  |
| Quarters Sum · Operating Income | FY2025 | $12,908M | $12,908M | +0.00% | ✓ |  |
| Quarters Sum · Revenue | FY2021 | $51,682M | $51,682M | +0.00% | ✓ |  |
| Quarters Sum · Revenue | FY2022 | $54,022M | $54,022M | +0.00% | ✓ |  |
| Quarters Sum · Revenue | FY2023 | $54,607M | $54,607M | +0.00% | ✓ |  |
| Quarters Sum · Revenue | FY2024 | $55,085M | $55,085M | +0.00% | ✓ |  |
| Quarters Sum · Revenue | FY2025 | $54,774M | $54,774M | +0.00% | ✓ |  |

## 4. 数据新鲜度

| 数据 | 数据日期 | 状态 | 规则 |
|---|---|---|---|
| Stock Price · Alpha Vantage | 2026-12-08 | 最新 | 超过 3 个交易日算过期 |
| 10Y Treasury · U.S. Treasury | 2026-12-08 | 最新 | 超过 5 个交易日算过期 |
| Damodaran · Aggregate Dollar Values by Industry (US) | 2026-01-05 | 最新 | 发布超过 13 个月算过期 |
| Damodaran · Capital Expenditures by Industry (US) | 2026-01-05 | 最新 | 发布超过 13 个月算过期 |
| Damodaran · Cost of Equity and Capital by Industry (US) | 2026-01-05 | 最新 | 发布超过 13 个月算过期 |
| Damodaran · Debt Fundamentals by Industry (US) | 2026-01-05 | 最新 | 发布超过 13 个月算过期 |
| Damodaran · Dividend Fundamentals by Industry (US) | 2026-01-05 | 最新 | 发布超过 13 个月算过期 |
| Damodaran · EV/EBITDA Multiples by Industry (US) | 2026-01-05 | 最新 | 发布超过 13 个月算过期 |
| Damodaran · Historical and Expected Growth by Industry (US) | 2026-01-05 | 最新 | 发布超过 13 个月算过期 |
| Damodaran · Industry ↔ Company list (US) | 2026-01-08 | 最新 | 发布超过 13 个月算过期 |
| Damodaran · Margins by Industry (US) | 2026-01-05 | 最新 | 发布超过 13 个月算过期 |
| Damodaran · PE Ratios by Industry (US) | 2026-01-05 | 最新 | 发布超过 13 个月算过期 |
| Damodaran · Price and Enterprise Value to Sales Ratios by Industry (US) | 2026-01-05 | 最新 | 发布超过 13 个月算过期 |
| Damodaran · Price and Value to Book Ratios by Industry (US) | 2026-01-05 | 最新 | 发布超过 13 个月算过期 |
| Damodaran · Return on Capital and EVA by Industry (US) | 2026-01-05 | 最新 | 发布超过 13 个月算过期 |
| Damodaran · Return on Equity by Industry (US) | 2026-01-05 | 最新 | 发布超过 13 个月算过期 |
| Damodaran · Tax Rates by Industry (US) | 2026-01-05 | 最新 | 发布超过 13 个月算过期 |
| Damodaran · Volatility (Standard Deviation) by Industry (US) | 2026-01-05 | 最新 | 发布超过 13 个月算过期 |
| Damodaran · Working Capital Ratios by Industry (US) | 2026-01-05 | 最新 | 发布超过 13 个月算过期 |
| Census QFR · 2026Q2 | 2026-09-08 | 最新 | 落后最近已结束季度 ≥ 2 季算过期 |
