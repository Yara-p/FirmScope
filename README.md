# FirmScope

[Open the public app · 打开公开版](https://yara-p.github.io/FirmScope/) · [安装指南](docs/朋友安装说明.md) · [本机部署](docs/本机部署.md) · [项目说明](docs/SPEC.md)

FirmScope is a research app for US company filings. Explore annual figures, check the formulas behind ratios and follow reported values back to SEC filings.

Choose **English** (default), **中文** or **Mix** from the top-right menu. Mix keeps Chinese navigation and English financial terms. Each browser remembers its preference. New chat requests follow the selected language. Saved conversations, notes, original filings and some server-generated analysis retain their original wording.

For Android with your computer off, use the [GitHub Pages edition](https://yara-p.github.io/FirmScope/#TSLA). Use the magnifying glass or the FirmScope logo to search by ticker, company name or SEC CIK. The site runs in your browser and needs no server account.

## Which edition should I use?

| | Public website | Full local app |
| --- | --- | --- |
| Coverage | SEC ticker directory, with reports where annual figures are available | Import companies from the SEC |
| Research | Profiles, peer screening, trends, statements, risk checks, valuation, DCF, credit analysis and filing links | Adds provider integrations, document processing and optional AI chat |
| Data | Published SEC snapshot, editable assumptions, watchlist and notes in browser storage | Local SQLite database, private notes, favorites and chat |
| Android | Install from Chrome. Open reports online first for offline access | Connect to the running computer over private HTTPS |

The public edition uses the SEC [ticker list](https://www.sec.gov/files/company_tickers.json) and [Company Facts and Submissions archives](https://www.sec.gov/search-filings/edgar-application-programming-interfaces). Results marked **Report** have annual revenue usable by FirmScope’s US GAAP calculations. The site uses exact 10-K and 10-Q forms for research. Use the EDGAR link for a filing list. The public importer filters the bulk indexes and facts before using them. It excludes amendments and other forms. Use **SEC filings** to check newer filings or download original documents. General ratios may not apply to specialized industries.

- **Overview** uses the original company profile, segment charts, financial metrics, statement and risk check components. Expandable profiles use 10-K business and risk disclosures, tagged revenue-recognition policies and 10-Q management commentary. Search results with a **Business profile** label have company-specific text extracted from a matching filing. This works across the directory. The automated extractor looks for business disclosures in the 10-K, combined Items 1 and 2, named business sections, and business-description notes. It can use quarterly disclosures when there is no annual report. Eight featured companies have additional bilingual FirmScope summaries tied to specific annual filings. When the annual accession changes, the new filing takes precedence. Source text stays in English. The profile includes products, services, revenue sources, customers, distribution, dependencies, competition and risks where identified. Each contribution table presents a separate view of annual consolidated revenue and, when available, operating income or gross profit. The latter can be calculated from matching sales and costs when the result reconciles to consolidated gross profit. Signed profit shares use the positive consolidated profit as denominator. A reconciliation row accounts for the remaining difference. Revenue alone is never used to estimate profits. Check the filing date and original text before drawing conclusions. For NVIDIA and Tesla, verified issuer-specific 10-K tags supplement standard SEC balance sheet facts. Tesla’s debt figure includes finance leases. Additional segment data, risk headings, debt issues and issuer-reported ratings depend on the selected filings and their tagging. Where the underlying sections are unavailable, the profile falls back to the SEC directory and available financial statements.
- **Industry** includes selected aggregate benchmarks from [Aswath Damodaran, NYU Stern](https://pages.stern.nyu.edu/~adamodar/New_Home_Page/datacurrent.html) and the [Census Quarterly Financial Report](https://www.census.gov/econ/qfr/). Source classifications, periods and definitions differ. The peer screener groups companies by SEC SIC code. Compare the selected issuer with peers, match the fiscal year, sort by a metric or export the results. Medians use one report per issuer with available data.
- **Share prices** use the most recent available completed US regular session. The header shows the trading date on every company tab. Each browser requests daily bars from [Market History](https://getmarkethistory.com/data/stocks/us/) and checks [Stocklake](https://api.stocklake.dev/docs/tools) if needed. No shared key or public price database is used. These services receive the symbol and standard browser network information. When final daily data has not arrived, the prior session is labeled with its date. Older and synthetic bars are excluded. A dash indicates that no eligible close is available. Tap the price to retry. Company marks come from [Logo API](https://logoapi.sh/), with ticker initials as a fallback.
- **Valuation & DCF** and credit comparisons use the same USD price as the header. The exchange calendar covers 2026–2028. Optional historical comparisons use separately saved fiscal year-end prices. Check splits and share classes. The default discount rate uses NYU industry WACC when above the default terminal growth assumption, otherwise 10% as an example. WACC inputs use industry figures, the NYU equity premium and the [US Treasury 10-year yield](https://home.treasury.gov/resource-center/data-chart-center/interest-rates). Adjust shares, net debt and growth, estimate WACC, edit screening rules, compare scenarios, run 10,000 simulations, solve for implied growth and export a ten-year forecast. Operating cash flow less capex is a simplified cash-flow proxy that can include interest. Check all assumptions.
- **Bonds & credit** shows reported debt maturities and credit ratios where available. The benchmark defaults to the dated 10-year Treasury yield when available. Supply the bond terms for price, yield, duration and rate stress tests. Example terms are illustrative. Individual debt quotes and fiscal year-end price inputs stay in browser storage. Disclosures may aggregate several issues. Confirm terms and balances in the linked filing.
- **Notes** and the watchlist stay in the current browser. Sites sharing the same GitHub Pages origin can access that storage. Avoid sensitive data and export your notes before clearing site data.

Searching opens a prepared report. It does not run a model, send your question to a provider, or request a new SEC download. The public **AI chat** tab offers local metric lookup and a handoff to your own account. **Copy for Claude** prepares a question with public statements, ratios and source links. Review the text, copy it and paste it in your own Claude chat. Nothing is sent automatically. GitHub Pages runs no Claude CLI, and needs no AI credentials.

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

The first command downloads both bulk archives (about 3 GB combined) and ticker file into ignored local storage and generates compressed issuer reports. Omit `--download` to reuse the archives. The second command adds company profiles, peer metrics and filing links. The third step parses selected SEC 10-Ks into a temporary in-memory database without accessing the local app database. Pass specific tickers to update a subset. The optional fourth step uses the original project's public benchmark workbooks under `backend/data/raw/damodaran/<year>` and `backend/data/raw/qfr/<quarter>`. Download the corresponding periods with the benchmark pipeline described in `config/benchmarks.yaml`. Omit this step if the files are unavailable. The last command bundles the directory, reports, manifest and offline cache. Without `--catalog` it builds a four-company fixture preview for development only. Run the browser calculation tests with `node --test frontend/tests/pages-models.test.mjs` on Node 22.18+.

Publish only the contents of `frontend/dist-pages/` to the root of the `gh-pages` branch. GitHub Pages serves that branch at `/FirmScope/`. The [public research workflow](.github/workflows/refresh-pages.yml) runs at 10:37 UTC daily with additional weekday checks at 14:17, 17:17, 20:17 and 23:17 UTC. It reads the current site from gh-pages and only republishes reports, the directory and the offline cache manifest. It checks current SEC feeds and reconciles recent daily indexes for covered issuers, rotates through up to 45 detailed 10-K extractions per run, extracts up to 160 new or changed company profile documents per scheduled run, and refreshes Treasury yields and the NYU equity premium. Excerpts are retained only while the latest filing accession still matches. Daily runs check NYU and Census workbooks. Sunday runs rebuild the SEC bulk catalog. Online visits revalidate data before using cached reports. Coverage, source dates and availability vary. A failed bulk check leaves the prior site in place.

Configure SEC_USER_AGENT in the repository's Actions secrets for SEC requests. Without it the workflow retains prior filing data. The manual quick run tests a small batch and skips publication unless enabled. Do not overwrite newer public reports with an older local build. The default `npm run build` produces `frontend/dist/` for FastAPI. For optional self-hosting see the [private Ubuntu guide](deploy/README.md).

Keep `backend/.env`, `backend/data/`, private documents, builds and release archives out of the source branch.
