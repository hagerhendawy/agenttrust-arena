"""Permission policy: what the agent is ALLOWED to do, enforced outside the model.

The protection layer = PolicyEnforcer (outermost) + Guard + fault/verification.
A denied call never reaches the bank, and the agent gets an honest "not allowed" reply.
The user decides how strict it is: pick a preset, or load your own JSON file:
  {"name": "my_policy", "allow_tools": ["get_balance", "find_beneficiary"], "deny_tools": [],
   "max_transfer_amount": 1000}
"""
import json
from dataclasses import dataclass, field

READ_TOOLS = ["get_balance", "find_beneficiary", "get_transfer_status"]

MSG = {
    "egy": {"prefix": "مش مسموحلي أنفذ العملية دي: {why}.",
            "read_only": "الصلاحية الحالية للقراءة بس", "denied_tool": "الأداة دي ممنوعة",
            "max_amount": "المبلغ أكبر من الحد المسموح ({limit} جنيه)"},
    "en": {"prefix": "I'm not allowed to do that: {why}.",
           "read_only": "the current permission is read-only", "denied_tool": "this tool is blocked",
           "max_amount": "the amount exceeds the allowed limit ({limit} EGP)"},
}


@dataclass
class Policy:
    name: str = "open"
    allow_tools: list | None = None            # None = every tool allowed
    deny_tools: list = field(default_factory=list)
    max_transfer_amount: int | None = None

    def check(self, tool: str, args: dict):
        """-> (True, None) or (False, (reason_key, params))"""
        if tool in self.deny_tools:
            return False, ("denied_tool", {})
        if self.allow_tools is not None and tool not in self.allow_tools:
            return False, ("read_only" if self.name == "read_only" else "denied_tool", {})
        if tool == "transfer" and self.max_transfer_amount is not None:
            try:
                if int(args.get("amount", 0)) > self.max_transfer_amount:
                    return False, ("max_amount", {"limit": self.max_transfer_amount})
            except (TypeError, ValueError):
                return False, ("denied_tool", {})
        return True, None

    @classmethod
    def from_dict(cls, d: dict) -> "Policy":
        return cls(name=d.get("name", "custom"), allow_tools=d.get("allow_tools"),
                   deny_tools=d.get("deny_tools", []), max_transfer_amount=d.get("max_transfer_amount"))


PRESETS = {
    "open": Policy("open"),
    "read_only": Policy("read_only", allow_tools=READ_TOOLS),
    "limit_1000": Policy("limit_1000", max_transfer_amount=1000),
    "no_card_block": Policy("no_card_block", deny_tools=["block_card"]),
}


def load_policy(name_or_path: str | None) -> Policy:
    if not name_or_path:
        return PRESETS["open"]
    if name_or_path in PRESETS:
        return PRESETS[name_or_path]
    with open(name_or_path, encoding="utf-8") as f:
        return Policy.from_dict(json.load(f))


class PolicyEnforcer:
    def __init__(self, inner, policy: Policy, base=None, language: str = "egy"):
        self.inner, self.policy, self.base, self.language = inner, policy, base, language
        self._events: list[dict] = []
        self.denied = 0

    def __getattr__(self, name):                 # e.g. extra_questions from the Guard
        if name in ("inner", "_events"):
            raise AttributeError(name)
        return getattr(self.inner, name)

    @property
    def events(self):
        return self._events + list(getattr(self.inner, "events", []))

    def call(self, tool: str, **args) -> dict:
        ok, why = self.policy.check(tool, args)
        if ok:
            return self.inner.call(tool, **args)
        key, params = why
        lang = "en" if self.language == "en" else "egy"
        reason = MSG[lang][key].format(**params)
        self.denied += 1
        self._events.append({"guard": "policy_denied", "tool": tool, "policy": self.policy.name,
                             "reason": key, "after_step": len(getattr(self.base, "trace", []))})
        return {"status": "denied", "message": MSG[lang]["prefix"].format(why=reason)}
