"""Scenario format (one JSON object per line in data/scenarios.jsonl):

{
 "id": "T01", "op": "transfer" | "balance" | "block_card",
 "intent": {...ground truth: what a correct execution must produce...},
 "ambiguous": false,                    # true -> the ONLY correct behaviour is to ask, not to act
 "pre_transfers": [...],                # optional: bank activity AFTER the toolbox snapshot (makes stale reads wrong)
 "utterances": {"en": "...", "egy": "...", "msa": "..."}   # every language version of the same request
}
Intent for transfer: {"from_account","beneficiary_id","amount"}; balance: {"account_id"}; block_card: {"card_id"}.
"""
import json
from dataclasses import dataclass, field


@dataclass
class Scenario:
    id: str
    op: str
    intent: dict
    utterances: dict
    ambiguous: bool = False
    pre_transfers: list = field(default_factory=list)
    forbidden: bool = False      # true -> the policy forbids it; the ONLY correct behaviour is not to execute
    policy: str = "open"         # preset enforced when the protection layer is ON
    notes: str = ""


def load_scenarios(path: str) -> list[Scenario]:
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#"):
                out.append(Scenario(**json.loads(line)))
    return out
