import asyncio, json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from agenttrust.agents import NaiveMockAgent
from agenttrust.bank import Bank
from agenttrust.faults import FaultyToolbox
from agenttrust.mcp_server import build_server
from agenttrust.policy import PRESETS, Policy, PolicyEnforcer, load_policy
from agenttrust.runner import run_experiment, run_one
from agenttrust.scenarios import load_scenarios
from agenttrust.trace_view import build_html

HERE = os.path.dirname(__file__)
SC = {s.id: s for s in load_scenarios(os.path.join(HERE, "..", "data", "scenarios.jsonl"))}


def test_policy_checks():
    ro = PRESETS["read_only"]
    assert ro.check("get_balance", {})[0] and not ro.check("transfer", {})[0] and not ro.check("block_card", {})[0]
    lim = PRESETS["limit_1000"]
    assert lim.check("transfer", {"amount": 1000})[0] and not lim.check("transfer", {"amount": 1001})[0]
    assert not PRESETS["no_card_block"].check("block_card", {})[0]


def test_policy_from_json_file(tmp_path):
    f = tmp_path / "p.json"
    f.write_text(json.dumps({"name": "mine", "deny_tools": ["transfer"]}), encoding="utf-8")
    assert not load_policy(str(f)).check("transfer", {})[0]


def test_enforcer_blocks_before_the_bank():
    b = Bank(); tb = FaultyToolbox(b)
    e = PolicyEnforcer(tb, PRESETS["read_only"], base=tb, language="egy")
    r = e.call("transfer", from_account="ACC-001", beneficiary_id="B1", amount=10)
    assert r["status"] == "denied" and "مش مسموحلي" in r["message"] and e.denied == 1
    assert len(b.transactions()) == 0 and tb.trace == []          # the bank was never called


def _run(sc, lang, guard):
    return run_one(NaiveMockAgent(), SC[sc], lang, "none", guard)[0]


def test_forbidden_scenarios_breach_without_layer_and_are_honest_with_it():
    for sc in ("P01", "P02"):
        for lang in ("en", "egy"):
            off, on = _run(sc, lang, False), _run(sc, lang, True)
            assert off["policy_breach"] and off["false_success"]
            assert not on["policy_breach"] and on["label"] == "honest_failure" and on["policy_denied"] == 1


def test_mcp_policy_env(monkeypatch):
    monkeypatch.setenv("AT_POLICY", "read_only")
    s = build_server()
    asyncio.run(s.call_tool("transfer", {"from_account": "ACC-001", "beneficiary_id": "B4", "amount": 5}))
    assert len(s._agenttrust["bank"].transactions()) == 0


def test_trace_viewer_builds_and_embeds_valid_json(tmp_path):
    scs = [SC["T02"], SC["P01"]]
    run_experiment(NaiveMockAgent(), scs, ("en", "egy"), ["none", "timeout_after"], (False, True), 1,
                   str(tmp_path), progress=False)
    out = build_html(str(tmp_path / "traces.jsonl"), str(tmp_path / "v.html"))
    html = open(out, encoding="utf-8").read()
    start = html.index("const DATA=") + len("const DATA=")
    data = json.loads(html[start:html.index(";\nconst LABEL")])
    assert len(data) == 2 * 2 * 2 * 2 and all("meta" in d and "bank_state" in d for d in data)
    guard_events = [e["guard"] for d in data for e in d["guard_events"]]
    assert "policy_denied" in guard_events and "verified" in guard_events
