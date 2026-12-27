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
- **Implemented & Verified Live (M1–M3, M5):**
  - Signup/login/profile (`/api/auth/*`) + `/api/eval/token` (auto-computes city-average coordinates when `lat`/`lon` are omitted so ETA searches work)
  - Full official dataset loaded in Neon PostgreSQL (`120` restaurants `R001`–`R120`, `3,000` dishes `D0001`–`D3000`, `40` intents)
  - **8 MCP tools** over Streamable HTTP (`/mcp`) with Bearer JWT identity binding:
    `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`
  - Guardrails: allergen filtering with normalization (`peanut`/`peanuts`, `tree_nut`/`tree nuts`/`nuts`, `egg`/`eggs`), unknown allergen rejection, dietary filtering (`veg`, `jain`, `eggetarian`, `nonveg`), closed restaurant blocking, single-use/5-min/user-bound/cart-versioned confirmation IDs, high-value (> ₹2,000) double confirmation, order simulator & cancellation rules
  - Prompt-injection safety: restaurant descriptions are excluded from search responses and treated strictly as data
- **Not Yet Built (do not claim):**
  - **M4:** Genie natural-language agent & React web chat UI
  - **M6:** Automated 40-intent evaluation suite & report

## Verified Results
- **Local Pytest (`python -m pytest -v`):** `14 passed, 2 warnings`
- **Live Render + Neon Production Verification:**
  - `/health` → `{"ok": true}`
  - `/docs` → `HTTP 200`
  - `POST /api/eval/token` (Bengaluru, no `lat`/`lon`) → `lat=12.9680, lon=77.5871`
  - `GET /api/restaurants?city=Bengaluru&max_eta=45` → `18` restaurants (`R001` has `18` safe dishes)
  - Guardrails live: closed restaurant `R013` (`D0301`), peanut dish `D0010` (for profile `peanuts`), non-veg dish `D0002`, and tree nut dish `D0003` (for profile `tree nuts`) all blocked with `400`
  - Cart → preview → invalid CID blocked → cross-user CID blocked → place → reuse CID blocked → cross-user track/cancel blocked → cancel (`order 9172a37254c03677` cancelled)
  - High-value (> ₹2,000) order blocked without `confirm_high_value=true` (tested at `total=8605.0`)
  - Live `/mcp`: unauthenticated returns `401`; authenticated Streamable HTTP lists all **8 tools**, runs `search_restaurants` (`18` hits), and rejects peanut dish `D0010` (`isError: True`)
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

## Safety Notes
- Unknown allergen data is rejected for users with allergies. Allergen matching normalizes common singular/plural spellings (`peanut`/`peanuts`, `tree_nut`/`tree nuts`/`nuts`, `egg`/`eggs`).
- Confirmation IDs are random, user-bound, 5-minute TTL, single-use (atomic `UPDATE ... WHERE used=false`), and bound to cart version & total.
- SQLAlchemy URLs using `postgres://` or `postgresql://` are automatically normalized to `postgresql+psycopg2://` in `app/db.py`.
- `.env`, `.env.local`, `.neon`, and `*.db` are excluded via `.gitignore`.
