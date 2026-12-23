# FirmScope

[Open the public app · 打开公开版](https://yara-p.github.io/FirmScope/) · [安装指南](docs/朋友安装说明.md) · [本机部署](docs/本机部署.md) · [项目说明](docs/SPEC.md)

FirmScope is a research app for US company filings. Explore annual figures, check the formulas behind ratios and follow reported values back to SEC filings.

Choose **English** (default), **中文** or **Mix** from the top-right menu. Mix keeps Chinese navigation and English financial terms. Each browser remembers its preference. New chat requests follow the selected language. Saved conversations, notes, original filings and some server-generated analysis retain their original wording.

For Android with your computer off, use the [GitHub Pages edition](https://yara-p.github.io/FirmScope/#TSLA). Search by ticker, company name or SEC CIK. The site runs in your browser and needs no server account.

## Which edition should I use?

| | Public website | Full local app |
| --- | --- | --- |
| Coverage | SEC ticker directory, with reports where annual figures are available | Import companies from the SEC |
| Research | Five-year trends, three-year statements, risk checks and links to SEC filings | Adds industry comparisons, valuation, credit analysis and optional AI |
| Data | Published snapshot with the latest included filing date for each issuer | Local SQLite database, private notes, favorites and chat |
| Android | Install from Chrome. Open reports online first for offline access | Connect to the running computer over private HTTPS |

The public edition uses the SEC [ticker list](https://www.sec.gov/files/company_tickers.json) and [Company Facts bulk archive](https://www.sec.gov/search-filings/edgar-application-programming-interfaces). Results marked **Report** have annual revenue usable by FirmScope’s US GAAP calculations. **Filings** lists up to 24 recent periodic filings in the snapshot. **EDGAR** provides a direct link to the SEC when no comparable data is available. Use the SEC link to check newer filings or download original documents. General ratios may not apply to specialized industries.

**Copy for Claude** prepares a question with public statements, ratios and source links. Review the text, copy it and paste it in your own Claude chat. Nothing is sent automatically. GitHub Pages runs no Claude CLI, and needs no AI credentials.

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
python backend/scripts/build_pages.py --catalog
```

The first command downloads the SEC bulk archive (about 1.4 GB) and ticker file into ignored local storage and generates compressed issuer reports. Omit `--download` to reuse the archive. The second command bundles the directory, reports, manifest and offline cache. Without `--catalog` it builds a four-company fixture preview for development only.

Publish only the contents of `frontend/dist-pages/` to the root of the `gh-pages` branch. GitHub Pages serves that branch at `/FirmScope/`. The snapshot stays available with your computer off and changes only when rebuilt and published. The default `npm run build` produces `frontend/dist/` for FastAPI. For optional self-hosting see the [private Ubuntu guide](deploy/README.md).

Keep `backend/.env`, `backend/data/`, private documents, builds and release archives out of the source branch.
