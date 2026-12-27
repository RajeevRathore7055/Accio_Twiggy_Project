# Twiggy Genie (backend core)

FastAPI commerce service + MCP server (Streamable HTTP, `/mcp`, bearer JWT).

## Status
Done: signup/login/profile, `/api/eval/token`, 8 MCP tools, diet/allergen/closed/confirmation/high-value guardrails, ETA, order simulator, tests with synthetic fixtures.
NOT done: React frontend, LangGraph agent, 40-intent evaluation, verification against the official dataset, migrations, ARCHITECTURE.md, deployment, SSE, opening-hours schedule check.

## Run (Linux/macOS)
    pip install -r requirements.txt
    export JWT_SECRET_KEY=$(python -c "import secrets;print(secrets.token_hex(32))")
    python -m app.importer dataset/original
    uvicorn app.main:app --port 8000
    python -m pytest        # tests

For Neon set DATABASE_URL=postgresql://... (untested; only SQLite was run). `.env.example` is a list; export the values yourself.

## Connect
    curl -X POST localhost:8000/api/eval/token -H "Content-Type: application/json" -d '{"diet":"veg","allergens":["peanuts"],"city":"Bengaluru","budget":500}'

MCP Inspector (`npx @modelcontextprotocol/inspector`): transport Streamable HTTP, URL http://localhost:8000/mcp, header `Authorization: Bearer <token>`.
Claude Desktop config:

    {"mcpServers":{"twiggy":{"command":"npx","args":["mcp-remote","http://localhost:8000/mcp","--header","Authorization:${AUTH}"],"env":{"AUTH":"Bearer <token>"}}}}

## Safety notes
- Unknown allergen data is rejected for users with allergies. Allergen matching is exact after lowercasing, so normalise names (peanut/peanuts) on import.
- Confirmation IDs are random, user-bound, 5-minute, single-use and tied to cart version and total.
- The server cannot verify that a human approved an order; the client or agent must ask.
- ETA needs user and restaurant coordinates, otherwise it is null.
- Importer assumptions: field names from the brief; flat delivery fee (DELIVERY_FEE, default 30); empty CSV allergens count as unknown. Availability uses is_open only. Delete an old twiggy.db before importing (no migrations yet).
