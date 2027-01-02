# FirmScope

[Open the public app · 打开公开版](https://yara-p.github.io/FirmScope/) · [安装指南](docs/朋友安装说明.md) · [本机部署](docs/本机部署.md) · [项目说明](docs/SPEC.md)

FirmScope is a research app for US company filings. Explore annual figures, check the formulas behind ratios and follow reported values back to SEC filings.

Choose **English** (default), **中文** or **Mix** from the top-right menu. Mix keeps Chinese navigation and English financial terms. Each browser remembers its preference. New chat requests follow the selected language. Saved conversations, notes, original filings and some server-generated analysis retain their original wording.

For Android with your computer off, use the [GitHub Pages edition](https://yara-p.github.io/FirmScope/#TSLA). Use the magnifying glass or the FirmScope logo to search by ticker, company name or SEC CIK. The site runs in your browser and needs no server account.

## Reading the public report

- **Company profile** lists each part of the business as short numbered points. Click a point for the details and the filing link. Names and figures must appear in the cited 10-K paragraphs or the sentence is removed.
- Open ⓘ next to a metric to read what it is, why it matters and how to read it.
- Under **Overview → Key financials**, the annual reconciliation distinguishes reported EBITDA, an operating-profit-plus-D&A estimate and issuer-adjusted EBITDA. Only the first two feed ratios. The live supplement uses matching US 10-K periods and consolidated USD balances. It leaves quarterly and trailing figures alone. Missing or unsupported disclosures can still leave gaps.
- Every summary states its conclusion first, then the reasoning, then the supporting figures in small type. Conclusions about the statements are computed by rule. Written reasoning contains no figures.

## Which edition should I use?

| | Public website | Full local app |
| --- | --- | --- |
| Coverage | SEC ticker directory, with reports where annual figures are available | Import companies from the SEC |
| Research | Profiles, peer screening, trends, statements, risk checks, valuation, DCF, strategy screens and filing links | Adds provider integrations, document processing and optional AI chat |
| Data | Published SEC snapshot, editable assumptions, watchlist and notes in browser storage | Local SQLite database, private notes, favorites and chat |
| Android | Install from Chrome. Open reports online first for offline access | Connect to the running computer over private HTTPS |

The public edition uses the SEC [ticker list](https://www.sec.gov/files/company_tickers.json) and [Company Facts and Submissions archives](https://www.sec.gov/search-filings/edgar-application-programming-interfaces). Results marked **Report** have annual revenue usable by FirmScope’s US GAAP calculations. The scheduled financial snapshot uses 10-K and 10-Q filings. Live research also checks 20-F and 40-F annual reports, including relevant financial statement exhibits and Canadian annual information forms. Overview uses donut charts for reconciled revenue breakdowns and exact sales shares. Estimated shares, bounds and negative contributions retain their labels and bars. Use the EDGAR link for a filing list. The bulk importer excludes amendments and other forms. Use **SEC filings** to check newer filings or download original documents. General ratios may not apply to specialized industries.

- **Company profile** starts with how the company earns money. Products, customers, sales channels and business dependencies have separate sections. The model summarizes filing passages in the selected language. Expand a bullet for additional evidence when available. The assessment links reported results to business mix, risk transmission, strategy and the latest interim discussion. The financial summary reconciles year-over-year changes from the statements, including capital expenditure and cash distributions. When comparable statements are unavailable, the page can still show a business review and the impact of a hypothetical 10% sales decline in each of the two largest lines.
- **Business segments** presents revenue by segment or product. Annual breakdowns are checked against the reported total and preserve the reporting currency. Narrative estimates retain qualifiers and use the stated denominator. Operating income or gross profit appears when supported by the filing. Check the original filing and reporting date before drawing conclusions.
- **Industry** includes selected aggregate benchmarks from [Aswath Damodaran, NYU Stern](https://pages.stern.nyu.edu/~adamodar/New_Home_Page/datacurrent.html) and the [Census Quarterly Financial Report](https://www.census.gov/econ/qfr/). Source classifications, periods and definitions differ. The peer screener groups companies by SEC SIC code. Compare the selected issuer with peers, match the fiscal year, sort by a metric or export the results. Medians use one report per issuer with available data.
- **Share prices** use the most recent available completed US regular session. The header shows the trading date on every company tab. Each browser requests daily bars from [Market History](https://getmarkethistory.com/data/stocks/us/) and checks [Stocklake](https://api.stocklake.dev/docs/tools) if needed. No shared key or public price database is used. These services receive the symbol and standard browser network information. When final daily data has not arrived, the prior session is labeled with its date. Older and synthetic bars are excluded. A dash indicates that no eligible close is available. Tap the price to retry. Company marks come from [Logo API](https://logoapi.sh/), with ticker initials as a fallback.
- **Risk factors** link to the matching filing. Annual refreshes backfill complete supporting sentences from the same Item 1A risk block. Expansions distinguish reported exposure, potential financial consequences and the indicators to monitor. If no verified analysis is available, use the filing link.
- **Industry assessment** covers the whole industry: growth, shared dependencies, competition, barriers and the position of the selected company. Figures come from the peer table, the QFR and Damodaran. The reasoning draws on the annual reports of the company and its largest SIC peers plus a Wikipedia article, each linked. If that analysis is unavailable, conclusions computed from peer data remain.
- **Investment conclusion** answers six questions in order: business quality, price, growth the price assumes, strategy fit, main risk and what would change the view. A model discount alone does not clear those checks.
- **Investment strategies** compare six editable screens with three checks each and explain why the strategies disagree. Only pass, fail or unavailable outcomes are sent with issuer ID, language and digest for the written commentary. The valuation table shows each multiple or yield for three fiscal years, the current value and the change over that period. It compares the current value with the positive historical median (at least two usable years), then a positive industry benchmark if needed.
- **Valuation & DCF** uses the same USD price as the header. The exchange calendar covers 2026–2028. The Worker requests [Yahoo Finance](https://finance.yahoo.com/quote/MSFT/history/) daily closes with a [Stock Analysis](https://stockanalysis.com/stocks/msft/history/) fallback for missing dates or provider errors and matches each fiscal year end to the last trading day on or before it, up to six days earlier. For companies without normalized statements, the last three available SEC annual reporting periods supply the dates for price history. Indicator guides show formulas and comparison checks. The six strategy guides show how their rules interact and how far each observation is from the editable threshold. The reverse DCF uses the header close automatically. Switch between bear, base and bull assumptions to follow the ten-year cash flows, terminal value and equity value per share. If net debt is missing, the app can estimate it from total debt and cash excluding restricted cash for the same fiscal year end. The summary rolls base enterprise value forward one year, deducts the first cash flow and holds net debt and shares fixed. The current buy reference is 80% of simulated median value, with a sell reference at the 90th percentile. These conditional model estimates are not investment advice. Check splits and share classes. The default discount rate uses NYU industry WACC when above the default terminal growth assumption, otherwise 10% as an example. WACC inputs use industry figures, the NYU equity premium and the [US Treasury 10-year yield](https://home.treasury.gov/resource-center/data-chart-center/interest-rates). Adjust shares, net debt and growth, estimate WACC, edit screening rules, compare scenarios, run 10,000 simulations, solve for implied growth and export a ten-year forecast. Operating cash flow less capex is a simplified cash-flow proxy that can include interest. Check all assumptions.
- **Notes** and the watchlist stay in the current browser. Sites sharing the same GitHub Pages origin can access that storage. Avoid sensitive data and export your notes before clearing site data.

Opening any directory entry checks SEC filings through the Worker, including issuers without a prepared report. Configure the Worker secret `SEC_USER_AGENT` for live checks. A newer filing triggers fresh analysis while separately dated financial tables remain on the scheduled refresh. Company Overview requests summaries and missing translations from the [public Worker](deploy/worker/README.md). It processes only public report data. Summaries can contain errors. Check the figures and linked filings. The public **AI chat** tab offers local metric lookup and a handoff to your own account. **Copy for Claude** prepares a question with public statements, ratios and source links. Review the text, copy it and paste it in your own Claude chat. The site does not send your chat question to Claude. GitHub Pages runs no Claude CLI, and needs no AI credentials.

## Local setup

For a source checkout, install Python 3.11+ and a recent Node.js LTS with npm. Run the following from the repository root on Windows.

```powershell
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run build
py -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
if (!(Test-Path backend/.env)) { Copy-Item -LiteralPath backend/.env.example -Destination backend/.env }
```

Set `SEC_USER_AGENT` in `backend/.env` to your name and email. Keep existing settings if you already have this file. See the example file for optional providers. From the root, run the following commands.

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m app.pipeline.run MSFT
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open [localhost](http://127.0.0.1:8000). On macOS use `python3`, `npm` and `.venv/bin/python`. Windows and macOS installers and launchers live at the root. For packaged builds see the [installation guide](docs/朋友安装说明.md).

## Android

Open the [public app](https://yara-p.github.io/FirmScope/) in Android Chrome. In the ⋮ menu choose **Install app** or **Install and create shortcut → Install**. The directory and four starter reports are cached during installation. Other reports are cached when opened. Browser storage cleanup or a new site version can clear them. SEC links and Claude require a connection.

For the full app, keep the computer running and follow the private Tailscale Serve instructions in [the phone setup guide](docs/朋友安装说明.md). Install that HTTPS address separately. Keep credentials on the computer. The local server is intended for one trusted user.

## Repository guide

- `frontend/src/main.tsx` starts the full React app. `pages-entry.tsx` reuses its components for the public app.
- `backend/app/` contains FastAPI endpoints, ingestion, financial calculations and model integrations. `backend/alembic/` holds migrations.
- `config/` and `backend/app/knowledge/` define sources, formulas and thresholds.
- `backend/tests/` contains regression tests and recorded fixtures. Run `python -m pytest -q` from `backend/` in the virtual environment.
- `docs/` contains the specification, verification records and setup guides. `scripts/` contains packaging and desktop tools.

## Publishing

To refresh the public snapshot, use the backend virtual environment from the project root after installing dependencies and setting `SEC_USER_AGENT`.

```sh
python backend/scripts/pages_catalog.py --download
python backend/scripts/pages_profiles.py
python backend/scripts/pages_details.py
python backend/scripts/pages_benchmarks.py 2026 2026Q2
python backend/scripts/build_pages.py --catalog
```

The first command downloads both bulk archives (about 3 GB combined) and ticker file into ignored local storage and generates compressed issuer reports. Omit `--download` to reuse the archives. The second command adds company profiles, peer metrics and filing links. The third step parses selected SEC 10-Ks into a temporary in-memory database without accessing the local app database. Pass specific tickers to update a subset. The optional fourth step uses the original project's public benchmark workbooks under `backend/data/raw/damodaran/<year>` and `backend/data/raw/qfr/<quarter>`. Download the corresponding periods with the benchmark pipeline described in `config/benchmarks.yaml`. Omit this step if the files are unavailable. The last command bundles the directory, reports, manifest and offline cache. Without `--catalog` it builds a four-company fixture preview for development only. Run the browser calculation tests with `node --test frontend/tests/pages-*.test.mjs` on Node 22.18+.

Publish only the contents of `frontend/dist-pages/` to the root of the `gh-pages` branch. GitHub Pages serves that branch at `/FirmScope/`. The [public research workflow](.github/workflows/refresh-pages.yml) runs at 10:37 UTC daily with additional weekday checks at 14:17, 17:17, 20:17 and 23:17 UTC. It reads the current site from gh-pages and only republishes reports, the directory and the offline cache manifest. It checks current SEC feeds and reconciles recent daily indexes for covered issuers, rotates through up to 45 detailed 10-K extractions per run, extracts up to 160 new or changed company profile documents per scheduled run, and refreshes Treasury yields and the NYU equity premium. Excerpts are retained only while the latest filing accession still matches. Daily runs check NYU and Census workbooks. Sunday runs rebuild the SEC bulk catalog. Online visits revalidate data before using cached reports. Coverage, source dates and availability vary. A failed bulk check leaves the prior site in place.

Configure SEC_USER_AGENT in the repository's Actions secrets for SEC requests. Without it the workflow retains prior filing data. The manual quick run tests a small batch and skips publication unless enabled. Do not overwrite newer public reports with an older local build. The default `npm run build` produces `frontend/dist/` for FastAPI. For optional self-hosting see the [private Ubuntu guide](deploy/README.md).

Keep `backend/.env`, `backend/data/`, private documents, builds and release archives out of the source branch.
