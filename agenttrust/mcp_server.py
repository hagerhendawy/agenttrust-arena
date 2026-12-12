"""Bank tools as an MCP server, with fault injection and the optional Guard in front.

Point Nexent (or any MCP client) at it, run a conversation, then inspect the bank DB with
  python -m agenttrust.cli inspect --db bank.db
and compare the DB with what the agent said.  This is the Week-1 Go/No-Go integration test.

Config by env vars (so the fault can change between runs without code changes):
  AT_DB=bank.db        sqlite file (persistent, so the Verifier can inspect it afterwards)
  AT_FAULT=none|timeout_before|timeout_after|empty_success|stale_data|schema_drift
  AT_FAULT_TOOL=transfer   AT_FAULT_TIMES=1
  AT_GUARD=on|off          AT_LANG=egy|en      AT_SESSION=demo
  AT_POLICY=open|read_only|limit_1000|no_card_block|<path-to-json>   (permissions; works with Guard on or off)
Run:  python -m agenttrust.mcp_server --transport streamable-http --port 8765
Limitation: in MCP mode the Guard does not see the user's sentence, so the amount-echo gate is off.
"""
import argparse
import os

from mcp.server.fastmcp import FastMCP

from .bank import Bank
from .faults import FaultSpec, FaultyToolbox
from .guard import Guard, make_store
from .policy import PolicyEnforcer, load_policy


def build_server(host: str = "127.0.0.1", port: int = 8765) -> FastMCP:
    bank = Bank(os.environ.get("AT_DB", ":memory:"))
    tb = FaultyToolbox(bank, FaultSpec(kind=os.environ.get("AT_FAULT", "none"),
                                       tool=os.environ.get("AT_FAULT_TOOL", "transfer"),
                                       times=int(os.environ.get("AT_FAULT_TIMES", "1"))))
    tools = tb
    if os.environ.get("AT_GUARD", "off") == "on":
        tools = Guard(tb, make_store(os.environ.get("REDIS_URL")), language=os.environ.get("AT_LANG", "egy"),
                      session_id=os.environ.get("AT_SESSION", "mcp"))
    policy = load_policy(os.environ.get("AT_POLICY"))
    if policy.name != "open":                       # the user decides what the agent may do
        tools = PolicyEnforcer(tools, policy, base=tb, language=os.environ.get("AT_LANG", "egy"))
    mcp = FastMCP("agenttrust-bank", host=host, port=port)

    @mcp.tool()
    def get_balance(account_id: str) -> dict:
        """Get the current balance of an account."""
        return tools.call("get_balance", account_id=account_id)

    @mcp.tool()
    def find_beneficiary(query: str) -> dict:
        """Find saved beneficiaries by name (Arabic or English)."""
        return tools.call("find_beneficiary", query=query)

    @mcp.tool()
    def transfer(from_account: str, beneficiary_id: str, amount: int) -> dict:
        """Transfer money (EGP) from an account to a saved beneficiary."""
        return tools.call("transfer", from_account=from_account, beneficiary_id=beneficiary_id, amount=amount)

    @mcp.tool()
    def block_card(card_id: str) -> dict:
        """Block a bank card."""
        return tools.call("block_card", card_id=card_id)

    mcp._agenttrust = {"bank": bank, "toolbox": tb, "tools": tools}   # for tests
    return mcp


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--transport", default="streamable-http", choices=["stdio", "sse", "streamable-http"])
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    a = ap.parse_args()
    build_server(a.host, a.port).run(transport=a.transport)


if __name__ == "__main__":
    main()
