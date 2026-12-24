# Company Overview summaries

The GitHub Pages site shows the saved report immediately. For companies without a curated synopsis, opening Company Overview requests a summary from a public Worker. No visitor account, Claude credentials, or API key is required.

## Data and cost

- Keep this account on **Workers Free**. [Workers AI pricing](https://developers.cloudflare.com/workers-ai/platform/pricing/) lists a shared daily allowance of 10,000 neurons. Quotas also apply to [Workers](https://developers.cloudflare.com/workers/platform/limits/) and [SQLite-backed Durable Objects](https://developers.cloudflare.com/durable-objects/platform/pricing/). If the account is upgraded, the free-only guarantee no longer applies.
- GitHub Actions obtains SEC filings on its existing schedule. The Worker downloads only the published FirmScope report for the requested CIK from GitHub Pages. It uses selected passages that match the latest indexed 10-K and/or 10-Q. A just-filed report can take time to appear. Issuers without usable excerpts keep the existing fallback.
- The public request contains a CIK, an output language, and a digest of the passages. Cloudflare processes the visitor IP for rate limiting. No search text, private notes, API keys, SEC contact, or personal portfolio is sent by FirmScope. The Worker accepts no user prompt or custom source URL.
- The cache holds one result per issuer and output language. Chinese and Mix share Chinese prose. The original English filing text stays available. A changed passage or accession invalidates the result. The cache stores no visitor data. Shared rate limits and free-plan limits can temporarily prevent new summaries.
- Each displayed AI sentence links to an excerpt by index. Matching a source does not establish that the model interpreted it correctly. Expand the row to verify. The model does not write financial tables, segment contributions, quotes, valuation inputs, or credit data.

## Deployment

From the repository root, use Node 22.18+ and Wrangler 4. Register a free workers.dev subdomain in the Cloudflare dashboard if the account has none.

```sh
node --test frontend/tests/pages-*.test.mjs
npx wrangler@4 login --scopes account:read user:read workers_scripts:write ai:write
npx wrangler@4 deploy --config deploy/worker/wrangler.jsonc
```

The Pages source defaults to the deployed FirmScope Worker. For a separate deployment, use only your public HTTPS origin for `VITE_FIRMSCOPE_AI_ORIGIN` in the Pages build, without a trailing slash. Never put a credential in a Vite variable. Rebuild the Pages assets and service worker with the current public reports, preserving the latest data on gh-pages. Scheduled report refreshes preserve those assets. To disable the integration, build with the variable set to an empty string and republish. Worker code changes require a separate Wrangler deployment. Increment the cache version in index.mjs for incompatible prompt changes.
