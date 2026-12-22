# FirmScope

[Open the public app · 打开公开版](https://yara-p.github.io/FirmScope/) · [安装指南](docs/朋友安装说明.md) · [本机部署](docs/本机部署.md) · [项目说明](docs/SPEC.md)

FirmScope is a research app for US company filings. Explore annual figures, check the formulas behind ratios and follow reported values back to SEC filings.

Choose **English** (default), **中文** or **Mix** from the top-right menu. Mix keeps Chinese navigation and English financial terms. Each browser remembers its preference. New chat requests follow the selected language. Saved conversations, notes, original filings and some server-generated analysis retain their original wording.

To run the full app on a phone while your computer is off, see the [private Ubuntu server guide](deploy/README.md). The GitHub Pages edition remains independent of your private server.

## Which edition should I use?

| | Public website | Full local app |
| --- | --- | --- |
| Coverage | AAPL, MSFT, NVDA and CHTR | Import additional companies from the SEC |
| Research | Five-year indicator trends, three-year statements and rule-based checks | Adds industry comparisons, valuation, credit analysis and optional AI |
| Data | Historical SEC samples with the latest included filing date shown for each company | Local SQLite database, private notes, favorites and chat |
| Android | Install from Chrome. The reports work offline after caching | Connect to the running computer over private HTTPS |

The public build has no server API. Its data comes from the four SEC Company Facts subsets in `backend/tests/fixtures`. The samples have different cutoff dates. Follow the filing links for current research.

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

Open the [public app](https://yara-p.github.io/FirmScope/) in Android Chrome. In the ⋮ menu choose **Install app** or **Install and create shortcut → Install**. Wait for the initial download before going offline. External SEC links need a connection.

For the full app, keep the computer running and follow the private Tailscale Serve instructions in [the phone setup guide](docs/朋友安装说明.md). Install that HTTPS address separately. Keep credentials on the computer. The local server is intended for one trusted user.

## Repository guide

- `frontend/src/main.tsx` starts the full React app. `pages-entry.tsx` reuses its components for the public app.
- `backend/app/` contains FastAPI endpoints, ingestion, financial calculations and model integrations. `backend/alembic/` holds migrations.
- `config/` and `backend/app/knowledge/` define sources, formulas and thresholds.
- `backend/tests/` contains regression tests and recorded fixtures. Run `python -m pytest -q` from `backend/` in the virtual environment.
- `docs/` contains the specification, verification records and setup guides. `scripts/` contains packaging and desktop tools.

## Publishing

After installing the dependencies, run `python backend/scripts/build_pages.py` with the backend virtual environment from the project root. The script uses a new in-memory database for each company and skips external price and cross-check providers. It generates a scoped manifest and a versioned offline cache. Deploy only the contents of `frontend/dist-pages/` to the root of the `gh-pages` branch. GitHub Pages serves that branch at `/FirmScope/`. The default `npm run build` produces `frontend/dist/` for FastAPI.

Keep `backend/.env`, `backend/data/`, private documents, builds and release archives out of the source branch.
