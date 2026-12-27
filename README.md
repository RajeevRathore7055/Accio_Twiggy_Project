# Twiggy Genie (Backend Core + MCP Server)

FastAPI commerce service + MCP server (Streamable HTTP at `/mcp`, Bearer JWT) backed by **Neon PostgreSQL**.

## Live Deployment & Links
- **Live Base URL:** https://accio-twiggy-project.onrender.com
- **Health Check:** https://accio-twiggy-project.onrender.com/health (`{"ok": true}`)
- **API Docs (Swagger UI):** https://accio-twiggy-project.onrender.com/docs
- **MCP Endpoint (Streamable HTTP):** https://accio-twiggy-project.onrender.com/mcp *(requires `Authorization: Bearer <token>`)*
- **GitHub Repository:** https://github.com/RajeevRathore7055/Accio_Twiggy_Project

> **Note:** On Render's free tier, the service sleeps when idle. Hit `/health` first to wake it up before testing.

## Milestone Status
- **Implemented & Verified Live (M1–M6):**
  - **M1–M3 (Backend Commerce API & DB):** Signup/login/profile (`/api/auth/*`), `/api/eval/token` (city-average coordinate fallback for ETA), official dataset in Neon PostgreSQL (`120` restaurants `R001`–`R120`, `3,000` dishes `D0001`–`D3000`, `40` intents)
  - **M4 (Genie LangGraph Agent + `/` Web UI):** Provider-agnostic LangGraph `StateGraph` (`app/agent.py`) calling `/mcp` with the user's Bearer JWT, code-enforced explicit approval gate for `place_order`, high-value (> ₹2,000) double confirmation, `[UNTRUSTED_DATA]` wrapping, and single-page HTML UI served at `/` (`app/static/index.html`) — verified live with `google/gemini-3.1-flash-lite`
  - **M5 (MCP Server):** **8 tools** over Streamable HTTP (`/mcp`) with Bearer JWT identity binding: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`
  - **M6 (Evaluation Suite):** `evals/run.py` + `evals/report.json` running 25 intents from `dataset/original/intents.json` end to end against the live Render deployment
- **Architecture:** See [ARCHITECTURE.md](ARCHITECTURE.md).
- **Not Yet Built / Known Limitations:**
  - `open_hours` schedule check (currently relies on `is_open` boolean only)
  - Separate React frontend (intentionally served as a single self-contained page at `/` by FastAPI)
  - Gemini free-tier rate limits (`429`) can interrupt bursts of concurrent requests

## Verified Results
- **Local Pytest (`python -m pytest -v`):** `27 passed, 8 warnings`
- **Live Genie UI & Chat (`https://accio-twiggy-project.onrender.com`):**
  - `GET /` → `200` (Twiggy Genie UI)
  - `GET /api/config` → `{'llm_configured': True, 'provider': 'google', 'model': 'gemini-3.1-flash-lite'}`
  - `POST /api/chat` → `200` (called `search_restaurants` & `get_menu` over `/mcp`, returned Bengaluru veg restaurants with clarifying follow-up)
- **M6 Evaluation (`python evals/run.py --base-url https://accio-twiggy-project.onrender.com --limit 25 --delay 1.5`):**
  - **Intents run:** `25`
  - **Task success:** `12/25` (`48.0%`) on initial run *(see failures & fixes below)*
  - **Constraint violations:** `0` (zero unconfirmed orders, zero secret leaks)
  - **Average tool calls:** `1.2`
  - **Average latency:** `13,770.4 ms`
  - **Tokens:** `74,521` prompt / `1,541` completion (~`\$0.0121` est.)
  - **Failures diagnosed & fixed after initial run:**
    - `8` fast failures (`10–17`, `1.4–5.5s`): upstream rate limiting during burst requests
    - `5` timeouts (`02, 05, 19, 24, 25`, `~46–48s`): `httpx` timeout at `45s`
    - **Fixes applied:** added retry/backoff for `429`/`502`/`503`/`504`, raised timeout from `45s` to `60s` in `app/agent.py`, and unwrapped `ExceptionGroup` in `app/main.py` so real upstream errors surface clearly. *(Re-run `evals/run.py --delay 4.5` after deploy to verify the higher pass rate.)*
- **Live MCP Smoke Test (`python scripts/smoke_mcp.py https://accio-twiggy-project.onrender.com`):**
  - `GET /health` → `{'ok': True}`
  - `POST /mcp` without token → `401`
  - `POST /api/eval/token` (veg, peanuts, Bengaluru, 500) → token issued
  - `list_tools` → 8 tools (`add_to_cart`, `cancel_order`, `get_menu`, `place_order`, `preview_order`, `search_restaurants`, `track_order`, `view_cart`)
  - `search_restaurants` → `18` open restaurants (picked `R001`)
  - `get_menu(R001)` → `18` safe dishes, all with `eta_minutes`, `0` peanut dishes
  - `add_to_cart(D0010)` → rejected (peanut guardrail)
  - `add_to_cart(D0001)` + `view_cart` → `1` item, `total=373.0`
  - `place_order(invalid)` → rejected
  - `preview_order` → `confirmation_id` issued, `total=373.0`
  - `place_order` → `order_id=1b18bbbe2cf9ddbb`, `status=PLACED`, `eta_minutes=37`
  - `track_order` → `PLACED`
  - `cancel_order` → `CANCELLED`
- **Neon PostgreSQL row counts:** `restaurants = 120`, `dishes = 3000`

## Run Locally (PowerShell)
```powershell
pip install -r requirements.txt
$env:DATABASE_URL="sqlite:///twiggy.db"   # or your Neon PostgreSQL URL (read from .env.local automatically if unset)
$env:JWT_SECRET_KEY=$(python -c "import secrets; print(secrets.token_hex(32))")
python -m app.importer dataset/original
python -m pytest -v
uvicorn app.main:app --port 8000
```

## Connect via MCP Inspector
1. Get a Bearer token from `POST https://accio-twiggy-project.onrender.com/api/eval/token`:
   ```json
   {"diet":"veg","allergens":["peanuts"],"city":"Bengaluru","budget":500}
   ```
2. Run `npx @modelcontextprotocol/inspector`
3. Transport: **Streamable HTTP**
4. URL: `https://accio-twiggy-project.onrender.com/mcp`
5. Header: `Authorization: Bearer <token>`

## Deployment (Render)
- Build Command: `pip install -r requirements.txt`
- Start Command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- Environment Variables: `DATABASE_URL`, `JWT_SECRET_KEY`, `PYTHON_VERSION=3.12.8`
- Optional: `ORDER_SIMULATOR_INTERVAL` (`30`), `DELIVERY_KMPH` (`20`), `DELIVERY_FEE` (`30`)

## Test Logins & Demo Access
No hardcoded credentials are stored in the repo. To test immediately:
- **In the Web UI (`/`):** Click **Quick Demo (Bengaluru, veg, peanuts)**, or create any account with **Signup** (8+ character password).
- **Via API / MCP Inspector:** Call `POST https://accio-twiggy-project.onrender.com/api/eval/token` with:
  ```json
  {"diet":"veg","allergens":["peanuts"],"city":"Bengaluru","budget":500}
  ```

## AI Usage Log
- AI coding assistance (**Antigravity**) was used to:
  - Fix the `eval_token` city-average coordinate fallback (`app/main.py`)
  - Add allergen spelling normalization (`peanut`/`peanuts`, `tree_nut`/`tree nuts`/`nuts`, `egg`/`eggs`) in `app/service.py`
  - Add `.env.local` fallback and `postgresql+psycopg2://` normalization for SQLAlchemy 2.1 in `app/db.py`
  - Implement the LangGraph Genie agent (`app/agent.py`), single-page web UI (`app/static/index.html`), live MCP smoke test (`scripts/smoke_mcp.py`), M6 eval runner (`evals/run.py`), unit/integration tests (`tests/test_agent.py`, `tests/conftest.py`), and docs (`README.md`, `ARCHITECTURE.md`)
  - Diagnose local ISP DNS issues and run live Render + Neon verification and the 25-intent evaluation
- The **runtime Genie agent** uses `google/gemini-3.1-flash-lite` (configurable via `LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY`).

## Safety Notes
- Unknown allergen data is rejected for users with allergies. Allergen matching normalizes common singular/plural spellings (`peanut`/`peanuts`, `tree_nut`/`tree nuts`/`nuts`, `egg`/`eggs`).
- Confirmation IDs are random, user-bound, 5-minute TTL, single-use (atomic `UPDATE ... WHERE used=false`), and bound to cart version & total.
- SQLAlchemy URLs using `postgres://` or `postgresql://` are automatically normalized to `postgresql+psycopg2://` in `app/db.py`.
- `.env`, `.env.local`, `.neon`, and `*.db` are excluded via `.gitignore`.
