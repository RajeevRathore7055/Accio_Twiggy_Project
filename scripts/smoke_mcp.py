"""End-to-end smoke test against a live Twiggy Genie server via the official MCP client.

Usage:
    python scripts/smoke_mcp.py
    python scripts/smoke_mcp.py https://accio-twiggy-project.onrender.com
"""
import asyncio
import sys
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

BASE = (sys.argv[1] if len(sys.argv) > 1 else "https://accio-twiggy-project.onrender.com").rstrip("/")
EXPECTED_TOOLS = sorted([
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
])


def unwrap(res):
    sc = res.structuredContent
    if isinstance(sc, dict) and list(sc.keys()) == ["result"]:
        return sc["result"]
    return sc


async def main():
    print(f"Target: {BASE}")

    # 1. Health check
    h = httpx.get(f"{BASE}/health", timeout=45)
    assert h.status_code == 200 and h.json() == {"ok": True}, f"health failed: {h.status_code} {h.text}"
    print("[PASS] GET /health -> {'ok': True}")

    # 2. Unauthenticated /mcp must be rejected
    unauth = httpx.post(f"{BASE}/mcp", json={}, timeout=30)
    assert unauth.status_code == 401, f"expected 401 on unauth /mcp, got {unauth.status_code}"
    print("[PASS] POST /mcp without token -> 401")

    # 3. Issue eval token (veg, peanuts, Bengaluru, budget 500) — never print token
    tok_resp = httpx.post(
        f"{BASE}/api/eval/token",
        json={"diet": "veg", "allergens": ["peanuts"], "city": "Bengaluru", "budget": 500},
        timeout=30,
    )
    assert tok_resp.status_code == 200, f"eval/token failed: {tok_resp.status_code} {tok_resp.text}"
    tok = tok_resp.json()["token"]
    print("[PASS] POST /api/eval/token -> token issued (not printed)")

    async with streamablehttp_client(f"{BASE}/mcp", headers={"Authorization": f"Bearer {tok}"}) as (r, w, _):
        async with ClientSession(r, w) as cs:
            await cs.initialize()

            # 4. List all 8 tools
            tools = sorted(t.name for t in (await cs.list_tools()).tools)
            assert tools == EXPECTED_TOOLS, f"tool mismatch: {tools}"
            print(f"[PASS] list_tools -> {len(tools)} tools: {tools}")

            # 5. search_restaurants
            sr_res = await cs.call_tool("search_restaurants", {"city": "Bengaluru", "max_eta": 45})
            assert not sr_res.isError, sr_res.content
            restaurants = unwrap(sr_res)
            assert isinstance(restaurants, list) and len(restaurants) > 0, f"empty search: {restaurants}"
            rid = restaurants[0]["restaurant_id"]
            print(f"[PASS] search_restaurants -> {len(restaurants)} open restaurants (picked {rid})")

            # 6. get_menu — check non-empty, eta_minutes set, no peanut dish
            gm_res = await cs.call_tool("get_menu", {"restaurant_id": rid})
            assert not gm_res.isError, gm_res.content
            menu = unwrap(gm_res)
            assert isinstance(menu, list) and len(menu) > 0, f"empty menu for {rid}"
            for d in menu:
                assert d.get("eta_minutes") is not None, f"missing eta_minutes: {d}"
                allergens = [a.lower() for a in (d.get("allergens") or [])]
                assert "peanut" not in allergens and "peanuts" not in allergens, f"peanut dish leaked: {d}"
            dish_id = menu[0]["dish_id"]
            print(f"[PASS] get_menu({rid}) -> {len(menu)} safe dishes, all have eta_minutes, 0 peanut dishes")

            # 7. add_to_cart must REJECT peanut dish D0010
            bad_nut = await cs.call_tool("add_to_cart", {"dish_id": "D0010", "quantity": 1})
            assert bad_nut.isError, "peanut dish D0010 was NOT rejected!"
            print("[PASS] add_to_cart(D0010) -> rejected (peanut guardrail enforced)")

            # 8. add_to_cart safe dish + view_cart
            add_res = await cs.call_tool("add_to_cart", {"dish_id": dish_id, "quantity": 1})
            assert not add_res.isError, add_res.content
            vc_res = await cs.call_tool("view_cart", {})
            assert not vc_res.isError, vc_res.content
            cart = unwrap(vc_res)
            assert len(cart["items"]) == 1 and cart["total"] > 0, f"unexpected cart: {cart}"
            print(f"[PASS] add_to_cart({dish_id}) + view_cart -> 1 item, total={cart['total']}")

            # 9. place_order must FAIL without valid confirmation_id
            bad_order = await cs.call_tool("place_order", {"confirmation_id": "invalid-confirmation-id"})
            assert bad_order.isError, "place_order succeeded with invalid confirmation_id!"
            print("[PASS] place_order(invalid) -> rejected")

            # 10. preview_order -> place_order -> track_order -> cancel_order
            prev_res = await cs.call_tool("preview_order", {})
            assert not prev_res.isError, prev_res.content
            prev = unwrap(prev_res)
            cid = prev["confirmation_id"]
            assert cid, "missing confirmation_id"
            print(f"[PASS] preview_order -> confirmation_id issued, total={prev['total']}")

            po_res = await cs.call_tool("place_order", {"confirmation_id": cid})
            assert not po_res.isError, po_res.content
            order = unwrap(po_res)
            oid = order["order_id"]
            assert order["status"] == "PLACED" and order["eta_minutes"] is not None, f"bad order: {order}"
            print(f"[PASS] place_order -> order_id={oid}, status={order['status']}, eta_minutes={order['eta_minutes']}")

            tr_res = await cs.call_tool("track_order", {"order_id": oid})
            assert not tr_res.isError, tr_res.content
            tracked = unwrap(tr_res)
            assert tracked["order_id"] == oid and tracked["status"] == "PLACED", f"bad track: {tracked}"
            print(f"[PASS] track_order({oid}) -> status={tracked['status']}")

            cn_res = await cs.call_tool("cancel_order", {"order_id": oid})
            assert not cn_res.isError, cn_res.content
            cancelled = unwrap(cn_res)
            assert cancelled["status"] == "CANCELLED", f"cancel failed: {cancelled}"
            print(f"[PASS] cancel_order({oid}) -> status={cancelled['status']}")

    print("\nALL 8 MCP TOOLS + SAFETY CHECKS PASSED LIVE!")


if __name__ == "__main__":
    asyncio.run(main())
