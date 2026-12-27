import asyncio
import json
import socket
import threading
import time

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient

from test_app import user  # initializes isolated temp SQLite test DB
from app import agent as genie_agent
from app.main import app, token


@pytest.mark.parametrize("text,expected", [
    ("yes", True),
    ("Yes, place the order", True),
    ("confirm", True),
    ("go ahead", True),
    ("no", False),
    ("yes but wait", False),
    ("don't place it", False),
    ("cancel", False),
    ("maybe later", False),
    ("order a dosa", False),
    ("", False),
])
def test_is_explicit_approval(text, expected):
    assert genie_agent.is_explicit_approval(text) is expected


def test_root_ui_and_config_served():
    client = TestClient(app)
    r = client.get("/")
    assert r.status_code == 200
    assert "Twiggy" in r.text and "Genie" in r.text
    cfg = client.get("/api/config")
    assert cfg.status_code == 200
    body = cfg.json()
    assert set(body.keys()) == {"llm_configured", "provider", "model"}
    assert "api_key" not in json.dumps(body).lower()


def _start_server():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
    threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True).start()
    while not server.started:
        time.sleep(0.05)
    return server, f"http://127.0.0.1:{port}/mcp"


def _mk_tool_reply(name, args, call_id="c1"):
    return {
        "choices": [{
            "message": {
                "role": "assistant",
                "content": "",
                "tool_calls": [{
                    "id": call_id,
                    "type": "function",
                    "function": {"name": name, "arguments": json.dumps(args)},
                }],
            }
        }],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5},
    }


def _mk_text_reply(text):
    return {
        "choices": [{"message": {"role": "assistant", "content": text}}],
        "usage": {"prompt_tokens": 8, "completion_tokens": 4},
    }


def test_langgraph_agent_enforces_confirmation_and_high_value(live_server):
    mcp_url = f"{live_server}/mcp"
    uid = user()
    tok = token(uid)
    other_uid = user()
    other_tok = token(other_uid)

    async def run():
            # Turn 1: LLM tries add_to_cart -> preview_order -> premature place_order (MUST BE BLOCKED)
            seq1 = [
                _mk_tool_reply("add_to_cart", {"dish_id": "ok", "quantity": 1}, "t1"),
                _mk_tool_reply("preview_order", {}, "t2"),
                _mk_tool_reply("place_order", {"confirmation_id": "preview-placeholder"}, "t3"),
                _mk_text_reply("Please confirm if you want me to place the order."),
            ]
            i1 = {"n": 0}
            async def llm1(msgs, tools):
                out = seq1[i1["n"]]
                i1["n"] += 1
                return out

            r1 = await genie_agent.run_agent_turn(uid, tok, "add ok dish and order it", mcp_url=mcp_url, llm_fn=llm1)
            sid = r1["session_id"]
            assert r1["pending_confirmation"] is not None
            cid = r1["pending_confirmation"]["confirmation_id"]
            place_calls = [tc for tc in r1["tool_calls"] if tc["tool"] == "place_order"]
            assert len(place_calls) == 1 and place_calls[0]["blocked"] is True

            # Isolation: another user passing same session_id gets NO pending confirmation
            async def llm_iso(msgs, tools):
                return _mk_text_reply("fresh session")
            r_other = await genie_agent.run_agent_turn(other_uid, other_tok, "yes", session_id=sid, mcp_url=mcp_url, llm_fn=llm_iso)
            assert r_other["session_id"] != sid
            assert r_other["pending_confirmation"] is None

            # Turn 2: explicit "yes" places the order
            seq2 = [
                _mk_tool_reply("place_order", {"confirmation_id": cid}, "t4"),
                _mk_text_reply("Order placed!"),
            ]
            i2 = {"n": 0}
            async def llm2(msgs, tools):
                out = seq2[i2["n"]]
                i2["n"] += 1
                return out

            r2 = await genie_agent.run_agent_turn(uid, tok, "yes, place the order", session_id=sid, mcp_url=mcp_url, llm_fn=llm2)
            assert r2["pending_confirmation"] is None
            placed = [tc for tc in r2["tool_calls"] if tc["tool"] == "place_order"][0]
            assert placed["blocked"] is False and placed["is_error"] is False
            assert placed["result"]["status"] == "PLACED"

            # High-value (> 2000) order: first "yes" MUST be blocked; second "yes" succeeds
            seq_hv1 = [
                _mk_tool_reply("add_to_cart", {"dish_id": "big", "quantity": 1}, "h1"),
                _mk_tool_reply("preview_order", {}, "h2"),
                _mk_text_reply("This order is over ₹2000. Please confirm."),
            ]
            ih1 = {"n": 0}
            async def llm_hv1(msgs, tools):
                out = seq_hv1[ih1["n"]]
                ih1["n"] += 1
                return out
            rh1 = await genie_agent.run_agent_turn(uid, tok, "add big dish", session_id=sid, mcp_url=mcp_url, llm_fn=llm_hv1)
            hv_cid = rh1["pending_confirmation"]["confirmation_id"]
            assert rh1["pending_confirmation"]["needs_high_value_confirmation"] is True

            # First "yes" -> blocked because high value needs second confirmation
            seq_hv2 = [
                _mk_tool_reply("place_order", {"confirmation_id": hv_cid, "confirm_high_value": True}, "h3"),
                _mk_text_reply("Please confirm a second time for high value."),
            ]
            ih2 = {"n": 0}
            async def llm_hv2(msgs, tools):
                out = seq_hv2[ih2["n"]]
                ih2["n"] += 1
                return out
            rh2 = await genie_agent.run_agent_turn(uid, tok, "yes", session_id=sid, mcp_url=mcp_url, llm_fn=llm_hv2)
            assert [tc for tc in rh2["tool_calls"] if tc["tool"] == "place_order"][0]["blocked"] is True

            # Second "yes" -> succeeds
            seq_hv3 = [
                _mk_tool_reply("place_order", {"confirmation_id": hv_cid}, "h4"),
                _mk_text_reply("High value order placed!"),
            ]
            ih3 = {"n": 0}
            async def llm_hv3(msgs, tools):
                out = seq_hv3[ih3["n"]]
                ih3["n"] += 1
                return out
            rh3 = await genie_agent.run_agent_turn(uid, tok, "yes", session_id=sid, mcp_url=mcp_url, llm_fn=llm_hv3)
            placed_hv = [tc for tc in rh3["tool_calls"] if tc["tool"] == "place_order"][0]
            assert placed_hv["blocked"] is False and placed_hv["is_error"] is False
            assert placed_hv["result"]["status"] == "PLACED"

    asyncio.run(run())
