import asyncio, json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from agenttrust.mcp_server import build_server


def _call(server, tool, args):
    r = asyncio.run(server.call_tool(tool, args))
    content = r[0] if isinstance(r, (list, tuple)) else r
    return content


def test_mcp_lists_tools_and_guard_works(monkeypatch):
    monkeypatch.setenv("AT_FAULT", "timeout_after")
    monkeypatch.setenv("AT_GUARD", "on")
    s = build_server()
    names = [t.name for t in asyncio.run(s.list_tools())]
    assert {"get_balance", "find_beneficiary", "transfer", "block_card"} <= set(names)
    _call(s, "transfer", {"from_account": "ACC-001", "beneficiary_id": "B4", "amount": 750})
    assert len(s._agenttrust["bank"].transactions()) == 1       # executed once, despite the lost response
