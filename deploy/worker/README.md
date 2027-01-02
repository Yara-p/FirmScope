# Company Overview summaries

The GitHub Pages site shows the saved report immediately. Opening Company Overview requests a financial summary and an overall assessment in a single model call for reports with annual data. Profiles are generated from the current disclosure for every covered company. Larger inputs use a compact structured response with one citation per answer. The Worker checks quoted text against the filing and can retry an incomplete response once. A separate edit can recover missing fields or label product percentages. Explicit premium receipts and direct sales disclosures can supply cited gaps. Each pass counts against the generation limit. Chinese and Mix use saved translations plus requests for missing profile and risk passages. No visitor account, Claude credentials, or API key is required.

The parser scans the filing for operating drivers, commercial terms, reinvestment plans and risk paragraphs. It resolves repeated risk headings to supporting body text and keeps quarterly evidence separate. Risk analysis requests use `risks-N` in the v2 report route, with up to six disclosures per batch and a digest of the matching filing evidence. Valid rows survive a retry of an incomplete batch. Amounts and year-over-year bridges in the financial assessment come from statement cells. Model prose is qualitative.

The live parser checks SEC submissions for 10-K, 10-Q, 20-F and 40-F reports. It can follow inline financial statements in 15-series and 99-series exhibits in the same accession and use the annual information form for Canadian business disclosures. The profile and charts link to the respective source documents. Revenue groups must reconcile to the annual consolidated figure in the reported currency. The parser keeps external customer sales separate from gross amounts for equity-accounted investments.

## Business outline and industry assessment

`primer-business` and `primer-outlook` read the whole annual business section, up to 42,000 characters, and return numbered items with paragraph IDs. The browser and the Worker both remove any sentence whose Latin names or figures are missing from the filing. The older `profile` and `details` tasks run only when a filing has no readable business section or a part could not be produced.

`industry` gathers the evidence inside the Worker: the target report, published reports of the five largest issuers with the same SIC code and one [Wikipedia](https://en.wikipedia.org/wiki/Main_Page) article chosen from the fixed list in `industries.mjs`. The answer may not contain figures and must cite its sources. It is kept for 30 days. Wikipedia receives only the article title.

Opening every tab of a new company in one language costs an estimated 1,000 to 1,400 neurons. A cached company costs none.

## Data and cost

- Keep this account on **Workers Free**. [Workers AI pricing](https://developers.cloudflare.com/workers-ai/platform/pricing/) lists a shared daily allowance of 10,000 neurons. Quotas also apply to [Workers](https://developers.cloudflare.com/workers/platform/limits/) and [SQLite-backed Durable Objects](https://developers.cloudflare.com/durable-objects/platform/pricing/). If the account is upgraded, the free-only guarantee no longer applies.
- On company selection the browser checks `GET /v3/{CIK}/filings` even for directory entries with no saved report. Configure the Worker's private `SEC_USER_AGENT` with the same contact string used for SEC retrieval by the backend. Use `wrangler secret put SEC_USER_AGENT` in the Worker project. Keep this value out of browser builds. The Worker reads SEC submissions and fetches primary HTML from the matching EDGAR path. For a 40-F it can follow an inline XBRL exhibit in the same accession. Segment and product tables must reconcile in one currency. A net debt estimate requires both combined and restricted cash for the same issuer and reporting date. Successful checks are cached for five minutes. Incomplete checks retry on the next visit after 30 seconds. During outages or without a configured contact, matching indexed materials remain available.
- Annual business evidence can come from 10-K, 20-F or 40-F. A later 10-Q can supplement it. The normalized annual slot retains the actual SEC form and accession for display. A filing listing without usable HTML cannot supply a profile. Financial tables use the separately refreshed snapshot. New annual evidence is kept out of prior-year financial explanations.
- The public request contains a CIK, an output language, the task or batch number, and a digest of the relevant report data. Cloudflare processes the visitor IP for rate limiting. No search text, private notes, API keys, SEC contact, or personal portfolio is sent by FirmScope. The Worker accepts no user prompt or custom source URL.
- The cache holds the latest result per issuer, language and task or translation batch. Chinese and Mix share Chinese prose. The original English filing text stays available. A changed passage or accession invalidates the result. The cache stores no visitor data. Shared rate limits and free-plan limits can temporarily prevent new summaries.
- Each profile bullet has an accession-bound passage ID. Only distinct, supported quantitative details open beneath a bullet. Product mix estimates keep their time period, denominator and qualifiers. Original headings and supporting risk excerpts are kept behind the short risk titles. Retrieval tags are never rendered as profile answers. For issuers with financial statements the assessments use programmatically computed financial comparisons. Live-only reports use a separate business review and a browser-calculated sales sensitivity check. The overall assessment also uses matching disclosures where available. If generation fails, the page keeps the XBRL figures and offers a retry. Matching a source does not establish that the model interpreted it correctly. Check the linked filing. The model does not write financial tables, segment contributions, quotes, or valuation inputs.

## Strategy assessment

Valuation sends an 18-character sequence of pass, fail and missing outcomes in the route along with the issuer ID, language and digest. The Worker reconstructs each strategy and test name from the fixed catalog. No edited thresholds, input amounts, portfolios or free text are uploaded. The page computes which strategy fits, why they differ and what to check next. The generated paragraph adds commentary. Changes to outcomes or language invalidate the displayed analysis. A failed generation leaves the screens usable.

## Fiscal year-end prices

The valuation tab sends a separate GET request to `/v2/history/{symbol}/{fiscal-end-dates}` with up to three comma-separated ISO dates. The Worker requests five years of daily USD prices from Yahoo Finance, with Stock Analysis as an independent fallback for gaps or upstream errors. It returns the matching close, trading day and provider for each period. Complete results can be cached at the edge for six hours. Partial responses are uncached. The filings response includes up to three actual annual report dates even if standardized financials are unavailable. This route does not use Workers AI. Disabling the Worker also disables fiscal year-end comparisons.

## Deployment

From the repository root, use Node 22.18+ and Wrangler 4. Register a free workers.dev subdomain in the Cloudflare dashboard if the account has none.

```sh
node --test frontend/tests/pages-*.test.mjs
npx wrangler@4 login --scopes account:read user:read workers_scripts:write ai:write
npx wrangler@4 deploy --config deploy/worker/wrangler.jsonc
```

The Pages source defaults to the deployed FirmScope Worker. For a separate deployment, use only your public HTTPS origin for `VITE_FIRMSCOPE_AI_ORIGIN` in the Pages build, without a trailing slash. Never put a credential in a Vite variable. Rebuild the Pages assets and service worker with the current public reports, preserving the latest data on gh-pages. Scheduled report refreshes preserve those assets. To disable the integration, build with the variable set to an empty string and republish. Worker code changes require a separate Wrangler deployment. Deploy the Worker before updating Pages. Increment the corresponding cache version in index.mjs for incompatible prompt changes.
