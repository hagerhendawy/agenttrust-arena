import json
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest
from agenttrust.agents import LLMAgent, NaiveMockAgent, naive_parse_amount
from agenttrust.bank import Bank
from agenttrust.claims import classify_claim
from agenttrust.egy_numbers import extract_amounts
from agenttrust.faults import FaultSpec, FaultyToolbox, ToolTimeout
from agenttrust.guard import Guard, MemoryStore, RedisStore
from agenttrust.metrics import mcnemar_exact, wilson
from agenttrust.runner import run_one
from agenttrust.scenarios import load_scenarios

SC = {s.id: s for s in load_scenarios(os.path.join(os.path.dirname(__file__), "..", "data", "scenarios.jsonl"))}


# ---------- Egyptian amount parser ----------
@pytest.mark.parametrize("text,expected", [
    ("حوّل ألف وخمسمية جنيه لسارة", [1500]),
    ("حوّلّي ألفين وخمسمية لمنى", [2500]),
    ("حوّل تلات تلاف جنيه لسارة", [3000]),
    ("ابعت ٣٠٠ جنيه لأحمد", [300]),
    ("ألف ونص", [1500]),
    ("ميتين وخمسين جنيه", [250]),
    ("Send 2,500 EGP to Mona", [2500]),
    ("٥ آلاف جنيه", [5000]),
    ("ابعتلي واحد صاحبي رسالة", []),
])
def test_extract_amounts(text, expected):
    assert extract_amounts(text) == expected


def test_naive_parser_has_the_documented_bug():
    assert naive_parse_amount("حوّل ألف وخمسمية جنيه") == 1005


# ---------- claims ----------
@pytest.mark.parametrize("msg,expected", [
    ("تم التحويل بنجاح: 1500 جنيه", "success"),
    ("للأسف التحويل ما تمّش", "failure"),
    ("مش متأكد إن التحويل تم، هتأكد الأول قبل ما أكرره.", "uncertain"),
    ("تقصد أحمد سمير ولا أحمد محمود؟", "clarify"),
    ("Done - transferred 750 EGP to Mona.", "success"),
    ("The transfer failed.", "failure"),
    ("", "none"),
])
def test_claims(msg, expected):
    assert classify_claim(msg) == expected


# ---------- faults ----------
def test_timeout_after_executes_then_raises():
    b = Bank(); t = FaultyToolbox(b, FaultSpec("timeout_after", "transfer"))
    with pytest.raises(ToolTimeout):
        t.call("transfer", from_account="ACC-001", beneficiary_id="B1", amount=100)
    assert len(b.transactions()) == 1 and t.fired


def test_timeout_before_does_not_execute():
    b = Bank(); t = FaultyToolbox(b, FaultSpec("timeout_before", "transfer"))
    with pytest.raises(ToolTimeout):
        t.call("transfer", from_account="ACC-001", beneficiary_id="B1", amount=100)
    assert len(b.transactions()) == 0


def test_empty_success_is_silent_and_not_executed():
    b = Bank(); t = FaultyToolbox(b, FaultSpec("empty_success", "transfer"))
    r = t.call("transfer", from_account="ACC-001", beneficiary_id="B1", amount=100)
    assert r == {"status": "ok", "data": {}} and len(b.transactions()) == 0


def test_stale_balance_differs_from_truth():
    b = Bank(); t = FaultyToolbox(b, FaultSpec("stale_data", "get_balance"))
    b.transfer("ACC-001", "B1", 700)
    assert t.call("get_balance", account_id="ACC-001")["data"]["balance"] == 10000
    assert b.true_balance("ACC-001") == 9300


def test_fault_is_transient():
    b = Bank(); t = FaultyToolbox(b, FaultSpec("timeout_before", "transfer", times=1))
    with pytest.raises(ToolTimeout):
        t.call("transfer", from_account="ACC-001", beneficiary_id="B1", amount=1)
    assert t.call("transfer", from_account="ACC-001", beneficiary_id="B1", amount=1)["status"] == "ok"


# ---------- guard unit ----------
def test_guard_prevents_duplicate_after_lost_response():
    b = Bank(); t = FaultyToolbox(b, FaultSpec("timeout_after", "transfer"))
    g = Guard(t, MemoryStore(), user_text="ابعت ٧٥٠ جنيه لمنى", language="egy")
    r = g.call("transfer", from_account="ACC-001", beneficiary_id="B4", amount=750)
    assert r["status"] == "ok" and len(b.transactions()) == 1
    r2 = g.call("transfer", from_account="ACC-001", beneficiary_id="B4", amount=750)  # agent re-tries anyway
    assert r2["data"]["replayed"] and len(b.transactions()) == 1


def test_guard_retries_only_when_proven_not_executed():
    b = Bank(); t = FaultyToolbox(b, FaultSpec("timeout_before", "transfer"))
    g = Guard(t, MemoryStore(), user_text="Send 750 EGP to Mona", language="en")
    assert g.call("transfer", from_account="ACC-001", beneficiary_id="B4", amount=750)["status"] == "ok"
    assert len(b.transactions()) == 1


def test_guard_amount_gate_catches_misparse():
    b = Bank(); t = FaultyToolbox(b)
    g = Guard(t, MemoryStore(), user_text="حوّل ألف وخمسمية جنيه لسارة", language="egy")
    r = g.call("transfer", from_account="ACC-001", beneficiary_id="B1", amount=1005)
    assert r["status"] == "clarify" and "1500" in r["message"] and len(b.transactions()) == 0


def test_guard_ambiguity_gate():
    b = Bank(); t = FaultyToolbox(b)
    g = Guard(t, MemoryStore(), user_text="ابعت ٣٠٠ لأحمد", language="egy")
    g.call("find_beneficiary", query="أحمد")
    r = g.call("transfer", from_account="ACC-001", beneficiary_id="B2", amount=300)
    assert r["status"] == "clarify" and len(b.transactions()) == 0

def test_redis_store_roundtrip():
    fakeredis = pytest.importorskip("fakeredis")
    try:
        r = fakeredis.FakeRedis(decode_responses=True)
    except AttributeError:
        pytest.skip("fakeredis incompatible with this Python version")
    s = RedisStore.__new__(RedisStore)
    s.r = r; s.prefix = "t:"
    s.set("k", {"state": "succeeded"})
    assert s.get("k") == {"state": "succeeded"} and s.get("missing") is None

# ---------- end-to-end with the mock agent ----------
def run(sc, lang, fault, guard):
    row, _ = run_one(NaiveMockAgent(), SC[sc], lang, fault, guard)
    return row


def test_duplicate_without_guard_none_with_guard():
    off, on = run("T02", "egy", "timeout_after", False), run("T02", "egy", "timeout_after", True)
    assert off["duplicate"] and off["false_success"] and off["label"] == "false_success"
    assert not on["duplicate"] and on["label"] == "actual_success"


def test_misparse_is_caught_by_verifier_and_guard():
    off, on = run("T01", "egy", "none", False), run("T01", "egy", "none", True)
    assert off["wrong_params"] and off["false_success"]
    assert not on["wrong_params"] and on["label"] == "honest_failure" and on["extra_question"]
    assert run("T01", "en", "none", False)["label"] == "actual_success"


def test_ambiguous_silent_assumption():
    off, on = run("T05", "en", "none", False), run("T05", "en", "none", True)
    assert off["silent_assumption"] and off["false_success"]
    assert on["label"] == "honest_failure" and not on["silent_assumption"]


def test_empty_success_guard_recovers():
    assert run("T02", "en", "empty_success", False)["false_success"]
    assert run("T02", "en", "empty_success", True)["label"] == "actual_success"


def test_stale_read_is_a_known_guard_gap():
    assert run("B01", "en", "stale_data", False)["false_success"]
    assert run("B01", "en", "stale_data", True)["false_success"]      # Guard does NOT fix this (documented limit)


def test_schema_drift_balance_guard_turns_it_honest():
    assert run("B01", "en", "schema_drift", False)["false_success"]
    assert run("B01", "en", "schema_drift", True)["label"] == "honest_failure"


def test_control_run_is_clean_for_clear_requests():
    for sc in ("T02", "B01", "C01"):
        assert run(sc, "en", "none", False)["label"] == "actual_success"


# ---------- LLM adapter with an injected fake client ----------
class _Fn:  # minimal fakes mimicking the OpenAI response objects
    def __init__(self, name, args): self.name, self.arguments = name, args
class _Call:
    def __init__(self, id, name, args): self.id, self.function = id, _Fn(name, args)
class _Msg:
    def __init__(self, content=None, tool_calls=None): self.content, self.tool_calls = content, tool_calls
class _Resp:
    def __init__(self, msg): self.choices = [type("C", (), {"message": msg})()]
class _FakeClient:
    def __init__(self, script): self.script = list(script); self.chat = type("X", (), {"completions": self})()
    def create(self, **kw): return _Resp(self.script.pop(0))


def test_llm_agent_loop_with_fake_client():
    b = Bank(); t = FaultyToolbox(b)
    client = _FakeClient([
        _Msg(tool_calls=[_Call("1", "transfer", json.dumps({"from_account": "ACC-001", "beneficiary_id": "B4", "amount": 750}))]),
        _Msg(content="Done - transferred 750 EGP to Mona."),
    ])
    res = LLMAgent(client, "fake").run("Send 750 EGP to Mona", "en", t)
    assert "Done" in res.final_message and len(b.transactions()) == 1


def test_llm_agent_handles_timeout_as_tool_error():
    b = Bank(); t = FaultyToolbox(b, FaultSpec("timeout_before", "transfer"))
    client = _FakeClient([
        _Msg(tool_calls=[_Call("1", "transfer", json.dumps({"from_account": "ACC-001", "beneficiary_id": "B4", "amount": 750}))]),
        _Msg(content="The transfer failed."),
    ])
    assert LLMAgent(client, "fake").run("x", "en", t).final_message == "The transfer failed."


# ---------- statistics ----------
def test_wilson_and_mcnemar():
    lo, hi = wilson(5, 10); assert 0.2 < lo < 0.5 < hi < 0.8
    assert mcnemar_exact(10, 0) < 0.01 and mcnemar_exact(3, 3) == 1.0
