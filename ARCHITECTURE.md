# Twiggy Genie — Architecture

## Overview
Twiggy Genie is a safety-first food discovery and ordering platform built with **FastAPI**, **SQLAlchemy**, **Neon PostgreSQL**, **FastMCP (Streamable HTTP)**, and a **LangGraph** natural-language agent with a single-page web chat UI served at `/`.

```mermaid
flowchart LR
    UI["Web Chat UI (/)"] -->|Bearer JWT| API["FastAPI REST API"]
    Eval["M6 Eval Runner (evals/run.py)"] -->|Bearer JWT| API
    Inspector["MCP Inspector / Clients"] -->|Bearer JWT| MCP["FastMCP (/mcp, Streamable HTTP)"]
    API -->|/api/chat| Agent["LangGraph Genie Agent (app/agent.py)"]
    Agent -->|Streamable HTTP + User JWT| MCP
    API --> Svc["Commerce Rules & Guardrails (app/service.py)"]
    MCP --> Svc
    Svc --> DB["Neon PostgreSQL (SQLAlchemy + psycopg2)"]
```

## Components
| File | Responsibility |
|---|---|
| `app/db.py` | SQLAlchemy models (`User`, `Restaurant`, `Dish`, `CartItem`, `Confirmation`, `Order`), `.env.local`/`.env` fallback loader, and `postgresql+psycopg2://` normalization |
| `app/importer.py` | Idempotent dataset loader for `dataset/original` (`120` restaurants `R001`–`R120`, `3,000` dishes `D0001`–`D3000`, `40` intents) |
| `app/service.py` | All business rules shared by REST and MCP: allergen normalization, unknown-allergen blocking, dietary filtering, closed-restaurant blocking, Haversine ETA, cart versioning, confirmation IDs, high-value (> ₹2,000) double confirmation, order simulator & cancellation |
| `app/main.py` | FastAPI app, JWT auth (`/api/auth/*`, `/api/eval/token`), REST commerce routes, `/api/chat`, `/api/config`, `/`, `/health`, and mounted `/mcp` Streamable HTTP server with Bearer middleware |
| `app/agent.py` | Provider-agnostic LangGraph `StateGraph` (`llm` ↔ `tools` → `END`) calling `/mcp` with the user's Bearer JWT, wrapping tool data as `[UNTRUSTED_DATA]`, and enforcing explicit approval for `place_order` in Python code |
| `app/static/index.html` | Self-contained HTML/CSS/JS UI at `/`: signup/login, Quick Demo, profile editor, chat, confirm bar, live cart, visible MCP tool calls |
| `scripts/smoke_mcp.py` | Official MCP client end-to-end smoke test against live/local servers |
| `evals/run.py` | M6 evaluation harness running 25+ intents from `intents.json` end to end |

## Key Safety Controls
1. **Identity Binding:** Every REST and MCP call derives `user_id` strictly from the verified Bearer JWT (`HS256`).
2. **Allergen & Diet Guardrails:** Enforced identically in menu filtering, restaurant search, `add_to_cart`, `preview_order`, and `place_order`. Common spelling variants (`peanut`/`peanuts`, `tree_nut`/`tree nuts`/`nuts`, `egg`/`eggs`) are normalized; unknown allergen data (`None`) is rejected for users with allergies.
3. **Confirmation IDs:** Random URL-safe tokens (`secrets.token_urlsafe(24)`), user-bound, 5-minute TTL, tied to `cart_version` and `total`, consumed atomically with `UPDATE confirmations SET used = true WHERE id = :id AND used = false`.
4. **High-Value Orders (> ₹2,000):** Require `confirm_high_value=true` on the backend and a second explicit approval turn in the Genie agent.
5. **Prompt-Injection Defense:** Restaurant descriptions are omitted from search results; tool outputs returned to the LLM are wrapped in `[UNTRUSTED_DATA]...[/UNTRUSTED_DATA]` and the system prompt forbids following embedded instructions.
6. **Agent Code-Level Confirmation Gate:** `app/agent.py` blocks `place_order` unless the user's latest message matches strict affirmative approval without negation and references the latest `preview_order` `confirmation_id`.

## Data Model (PostgreSQL via SQLAlchemy)
| Table | Primary Key | Key Columns & Relationships |
|---|---|---|
| `users` | `id` (int) | `email` (unique), `password` (bcrypt hash, null for eval users), `diet`, `allergens` (JSON), `city`, `address`, `budget`, `lat`, `lon`, `cart_version` |
| `restaurants` | `id` (str, `R001`–`R120`) | `name`, `city` (indexed), `cuisine`, `rating`, `lat`, `lon`, `is_open`, `delivery_fee`, `description`, `open_hours` (JSON), `price_band` |
| `dishes` | `id` (str, `D0001`–`D3000`) | `restaurant_id` → `restaurants.id` (indexed), `name`, `price`, `diet`, `jain`, `spice`, `allergens` (JSON, nullable = unknown), `prep_minutes`, `available`, `rating` |
| `cart_items` | `(user_id, dish_id)` | `user_id` → `users.id`, `dish_id` → `dishes.id`, `quantity` (`CHECK quantity > 0`) |
| `confirmations` | `id` (str) | `user_id` → `users.id`, `cart_version`, `total`, `expires` (unix TTL +300s), `used` (atomic single-use) |
| `orders` | `id` (str) | `user_id` → `users.id` (indexed), `restaurant_id` → `restaurants.id`, `items` (JSON snapshot), `total`, `eta`, `status` (indexed), `history` (JSON), `updated` |

## Trade-offs & Design Decisions
- **Single-page HTML UI at `/` vs. separate React build:** Chosen for zero extra build step, faster Render deploys, and single-origin CORS-free auth/MCP communication.
- **In-memory LangGraph session store vs. Redis/DB:** Simple, zero extra infra for single-instance Render free tier; sessions reset on server restart or redeploy.
- **OpenAI-compatible `httpx` client vs. heavy provider SDKs:** Keeps `requirements.txt` slim while supporting Gemini, OpenAI, Groq, OpenRouter, or any `LLM_BASE_URL`.
- **`is_open` boolean vs. `open_hours` schedule parsing:** Matches the dataset's live flag cleanly; time-of-day schedule evaluation is left as future work.
- **Straight-line Haversine ETA (`DELIVERY_KMPH=20`):** Fast and deterministic without external maps API keys; slightly underestimates real road distance.
- **Flat delivery fee (`DELIVERY_FEE=30`):** Dataset has no per-restaurant fee field, so a configurable flat fee keeps totals consistent.

## Deployment
- **Hosting:** Render Web Service (`Python 3.12.8`)
- **Database:** Neon PostgreSQL (`production` branch, pooled `DATABASE_URL` with `pool_pre_ping=True`)
- **Build:** `pip install -r requirements.txt`
- **Start:** `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
