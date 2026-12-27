import os, tempfile, asyncio, json, socket, threading, time
os.environ["DATABASE_URL"] = "sqlite:///" + tempfile.mktemp(); os.environ["JWT_SECRET_KEY"] = "test-secret-" * 4
import pytest, uvicorn, httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
from app.main import app, create
from app.db import Session, Restaurant, Dish
from app import service as svc

with Session.begin() as s:  # synthetic test fixtures, not the competition dataset
    s.add(Restaurant(id="r", name="T", city="X", cuisine="c", rating=4, lat=0, lon=0, is_open=True, delivery_fee=20))
    s.add(Restaurant(id="z", name="Z", city="X", rating=4, is_open=False))
    for i, r, al, price in [("ok","r",[],100), ("nut","r",["peanuts"],100), ("unk","r",None,100), ("shut","z",[],100), ("big","r",[],2500)]:
        s.add(Dish(id=i, restaurant_id=r, name=i, price=price, diet="veg", spice=2, allergens=al, prep_minutes=10))

def user(): return create(os.urandom(8).hex(), diet="veg", allergens=["peanuts"], city="X", budget=500, lat=0, lon=0)

@pytest.mark.parametrize("dish", ["nut", "unk", "shut"])
def test_guardrails(dish):
    with pytest.raises(svc.Rejected): svc.set_item(user(), dish, 1)

def test_confirmation_and_lifecycle():
    a, b = user(), user()
    svc.set_item(a, "ok", 1); c = svc.preview_order(a)["confirmation_id"]
    for who, cid in [(b, c), (a, "bogus")]:
        with pytest.raises(svc.Rejected): svc.place_order(who, cid)
    svc.set_item(a, "ok", 2)
    with pytest.raises(svc.Rejected): svc.place_order(a, c)
    c = svc.preview_order(a)["confirmation_id"]; o = svc.place_order(a, c)
    assert o["total"] == 220 and o["eta_minutes"] == 10
    with pytest.raises(svc.Rejected): svc.place_order(a, c)
    with pytest.raises(svc.Rejected): svc.track_order(b, o["order_id"])
    svc.tick(0); svc.tick(0)
    with pytest.raises(svc.Rejected): svc.cancel_order(a, o["order_id"])

def test_high_value():
    a = user(); svc.set_item(a, "big", 1); c = svc.preview_order(a)["confirmation_id"]
    with pytest.raises(svc.Rejected): svc.place_order(a, c)
    assert svc.place_order(a, c, True)["status"] == "PLACED"

def test_real_mcp_client():
    sock = socket.socket(); sock.bind(("127.0.0.1", 0)); port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
    threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True).start()
    while not server.started: time.sleep(.05)
    base = f"http://127.0.0.1:{port}"
    assert httpx.post(base + "/mcp", json={}).status_code == 401
    tok = httpx.post(base + "/api/eval/token", json={"diet": "veg", "allergens": ["peanuts"], "city": "X", "budget": 500}).json()["token"]
    async def run():
        async with streamablehttp_client(base + "/mcp", headers={"Authorization": f"Bearer {tok}"}) as (r, w, _):
            async with ClientSession(r, w) as cs:
                await cs.initialize()
                assert len((await cs.list_tools()).tools) == 8
                async def call(n, **a):
                    res = await cs.call_tool(n, a); assert not res.isError, res.content; return res.structuredContent
                await call("search_restaurants"); await call("get_menu", restaurant_id="r")
                await call("add_to_cart", dish_id="ok"); await call("view_cart")
                cid = (await call("preview_order"))["confirmation_id"]
                oid = (await call("place_order", confirmation_id=cid))["order_id"]
                await call("track_order", order_id=oid); await call("cancel_order", order_id=oid)
                assert (await cs.call_tool("add_to_cart", {"dish_id": "nut"})).isError
    asyncio.run(run()); server.should_exit = True
