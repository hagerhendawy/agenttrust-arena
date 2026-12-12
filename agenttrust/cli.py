"""CLI:
  python -m agenttrust.cli run    --agent mock-naive --languages en egy --guard both --repeats 1 --out results
  python -m agenttrust.cli run    --agent llm --model <name> --repeats 3 --out results_llm   # needs OPENAI_* env vars
  python -m agenttrust.cli report --results results/results.csv --out results/card.md
  python -m agenttrust.cli traces --traces results/traces.jsonl --out results/trace_view.html
  python -m agenttrust.cli inspect --db bank.db
"""
import argparse
import os

from .agents import LLMAgent, NaiveMockAgent
from .card import build_card
from .metrics import load_rows
from .runner import run_experiment
from .scenarios import load_scenarios


def make_agent(args):
    if args.agent == "mock-naive":
        return NaiveMockAgent()
    from openai import OpenAI  # pip install openai
    client = OpenAI(base_url=os.environ.get("OPENAI_BASE_URL"), api_key=os.environ.get("OPENAI_API_KEY"))
    return LLMAgent(client, args.model, name=f"llm:{args.model}", expose_status_tool=args.expose_status_tool)


def main(argv=None):
    p = argparse.ArgumentParser(prog="agenttrust")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--agent", default="mock-naive", choices=["mock-naive", "llm"])
    r.add_argument("--model", default=None)
    r.add_argument("--scenarios", default="data/scenarios.jsonl")
    r.add_argument("--languages", nargs="+", default=["en", "egy"])
    r.add_argument("--faults", nargs="+", default=None)
    r.add_argument("--guard", choices=["off", "on", "both"], default="both")
    r.add_argument("--repeats", type=int, default=1)
    r.add_argument("--redis-url", default=os.environ.get("REDIS_URL"))
    r.add_argument("--expose-status-tool", action="store_true")
    r.add_argument("--out", default="results")
    c = sub.add_parser("report")
    c.add_argument("--results", default="results/results.csv")
    c.add_argument("--agent", default=None)
    c.add_argument("--out", default="results/card.md")
    t = sub.add_parser("traces")
    t.add_argument("--traces", default="results/traces.jsonl")
    t.add_argument("--out", default="results/trace_view.html")
    i = sub.add_parser("inspect")
    i.add_argument("--db", required=True)
    a = p.parse_args(argv)

    if a.cmd == "run":
        if a.agent == "llm" and not a.model:
            p.error("--model is required for --agent llm")
        modes = {"off": (False,), "on": (True,), "both": (False, True)}[a.guard]
        run_experiment(make_agent(a), load_scenarios(a.scenarios), a.languages, a.faults, modes,
                       a.repeats, a.out, a.redis_url)
    elif a.cmd == "report":
        md = build_card(load_rows(a.results), a.agent)
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(md)
        print(f"card -> {a.out}")
    elif a.cmd == "traces":
        from .trace_view import build_html
        print("viewer ->", build_html(a.traces, a.out))
    elif a.cmd == "inspect":
        from .bank import Bank
        b = Bank(a.db)
        for t in b.transactions():
            print(t)
        print("card blocked:", b.card_blocked("CARD-1"), "| balance ACC-001:", b.true_balance("ACC-001"))


if __name__ == "__main__":
    main()
