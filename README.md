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

## Safety Notes
- Unknown allergen data is rejected for users with allergies. Allergen matching normalizes common singular/plural spellings (`peanut`/`peanuts`, `tree_nut`/`tree nuts`/`nuts`, `egg`/`eggs`).
- Confirmation IDs are random, user-bound, 5-minute TTL, single-use (atomic `UPDATE ... WHERE used=false`), and bound to cart version & total.
- SQLAlchemy URLs using `postgres://` or `postgresql://` are automatically normalized to `postgresql+psycopg2://` in `app/db.py`.
- `.env`, `.env.local`, `.neon`, and `*.db` are excluded via `.gitignore`.
