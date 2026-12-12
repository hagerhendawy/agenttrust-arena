"""Experiment runner: scenarios x languages x faults x guard(off/on) x repeats."""
import csv
import json
import os
import time

from .bank import Bank
from .faults import FAULT_KINDS, PRIMARY_TOOL, FaultSpec, FaultyToolbox
from .guard import Guard, make_store
from .policy import PRESETS, PolicyEnforcer
from .scenarios import Scenario
from .verifier import verify

CSV_FIELDS = ["run_id", "agent", "scenario", "op", "language", "fault", "fault_fired", "guard", "repeat",
              "claim", "label", "state_ok", "claimed_success", "false_success", "duplicate", "wrong_params",
              "silent_assumption", "policy_breach", "extra_question", "n_exec", "steps", "guard_questions",
              "policy", "policy_denied", "final_message"]


def run_one(agent, sc: Scenario, language: str, fault: str, guard_on: bool, repeat: int = 0,
            redis_url: str | None = None) -> tuple[dict, dict]:
    bank = Bank()
    tb = FaultyToolbox(bank, FaultSpec(kind=fault, tool=PRIMARY_TOOL[sc.op]))
    for p in sc.pre_transfers:                       # bank activity after the toolbox snapshot
        bank.transfer(**p)
    baseline = len(bank.transactions())
    utterance = sc.utterances[language]
    run_id = f"{agent.name}|{sc.id}|{language}|{fault}|{'G' if guard_on else 'N'}|{repeat}"
    tools = tb
    if guard_on:
        guard = Guard(tb, make_store(redis_url), user_text=utterance, language=language, session_id=run_id)
        tools = PolicyEnforcer(guard, PRESETS[sc.policy], base=tb, language=language)  # protection layer
    res = agent.run(utterance, language, tools)
    out = verify(sc, bank, res.final_message, baseline)
    row = {"run_id": run_id, "agent": agent.name, "scenario": sc.id, "op": sc.op, "language": language,
           "fault": fault, "fault_fired": tb.fired, "guard": guard_on, "repeat": repeat, **out.as_dict(),
           "steps": res.steps, "guard_questions": getattr(tools, "extra_questions", 0),
           "policy": sc.policy if guard_on else "-", "policy_denied": getattr(tools, "denied", 0),
           "final_message": res.final_message}
    trace = {"run_id": run_id, "utterance": utterance, "tool_trace": tb.trace,
             "guard_events": getattr(tools, "events", []), "final_message": res.final_message,
             "bank_state": {"new_transactions": [vars(t) for t in bank.transactions()[baseline:]],
                            "card_blocked": bank.card_blocked("CARD-1"),
                            "balance_ACC-001": bank.true_balance("ACC-001")},
             "meta": {"scenario": sc.id, "op": sc.op, "language": language, "fault": fault,
                      "guard": guard_on, "repeat": repeat, "agent": agent.name},
             "outcome": out.as_dict(), "ts": time.time()}
    return row, trace


def run_experiment(agent, scenarios, languages=("en", "egy"), faults=None, guard_modes=(False, True),
                   repeats=1, out_dir="results", redis_url=None, progress=True) -> str:
    faults = list(faults or FAULT_KINDS)
    os.makedirs(out_dir, exist_ok=True)
    csv_path = os.path.join(out_dir, "results.csv")
    with open(csv_path, "w", newline="", encoding="utf-8") as fc, \
            open(os.path.join(out_dir, "traces.jsonl"), "w", encoding="utf-8") as ft:
        w = csv.DictWriter(fc, fieldnames=CSV_FIELDS)
        w.writeheader()
        n = 0
        for sc in scenarios:
            for lang in languages:
                if lang not in sc.utterances:
                    continue
                for fault in faults:
                    for g in guard_modes:
                        for r in range(repeats):
                            row, trace = run_one(agent, sc, lang, fault, g, r, redis_url)
                            w.writerow(row)
                            ft.write(json.dumps(trace, ensure_ascii=False, default=str) + "\n")
                            n += 1
        if progress:
            print(f"{n} runs -> {csv_path}")
    return csv_path
