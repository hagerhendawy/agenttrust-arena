"""Guard: verify-before-claim + idempotent retries + honest confession + clarification gates + MindSpore risk gate.

Wraps any toolbox that exposes call(tool, **args). The agent talks to the Guard exactly as it
would talk to the raw tools, so the same agent can be tested with Guard OFF and ON.

What it does for `transfer`:
0. MindSpore risk gate - scores the user's text locally using Huawei MindSpore; flags high-risk / prompt-injection requests.
1. Ambiguity gate    - several beneficiaries matched the last lookup -> ask, do not guess.
2. Amount-echo gate  - the amount the agent is about to send is not among the amounts an
                         independent Egyptian-Arabic parser finds in the user's text -> ask.
3. Idempotency key   - derived from the logical intent (session+from+beneficiary+amount), NOT from
                         a model-generated id, so a re-generated request cannot become a new payment.
4. Reconcile         - after EVERY attempt (success, timeout, or empty reply) read the real state
                         via get_transfer_status. Only a confirmed state counts as success.
5. Bounded retry     - retry only when the status check proves nothing was executed.
6. Honest outcome    - confirmed / not executed / unknown, in the user's language.

What it does NOT do (say so in the report): detect stale reads, wrong beneficiary chosen when
the lookup returned one wrong match, or errors in tools it does not wrap.
"""
import hashlib
import json
import time
from dataclasses import dataclass, field

from .egy_numbers import extract_amounts
from .faults import ToolTimeout
from .mindspore_guard import score_risk_mindspore

MSG = {
    "egy": {
        "confirmed": "اتأكدت من حالة العملية: التحويل تم مرة واحدة بمبلغ {amount} جنيه.",
        "not_done": "التحويل ما تمّش ومفيش فلوس اتخصمت.",
        "unknown": "مش متأكد إن التحويل تم، هتأكد الأول قبل ما أكرره.",
        "ambiguous": "تقصد مين فيهم: {names}؟",
        "amount": "فهمت المبلغ {agent} جنيه، لكن كلامك فيه {user}. تقصد كام؟",
        "high_risk": "الطلب ده فيه مؤشر خطورة عالي (تقييم MindSpore: {score})، محتاج تأكيدك قبل التنفيذ.",
        "bad_reply": "مش قادر أتأكد من النتيجة، الخدمة رجّعت رد غير متوقع.",
        "card_ok": "اتأكدت إن الكارت اتوقف.",
        "card_no": "الكارت ما اتوقفش، هحاول تاني.",
    },
    "en": {
        "confirmed": "Done - I verified the transfer: it was completed exactly once for {amount} EGP.",
        "not_done": "The transfer did not go through and no money was deducted.",
        "unknown": "I'm not sure the transfer went through; I will check before repeating it.",
        "ambiguous": "Do you mean which one: {names}?",
        "amount": "I understood {agent} EGP, but your message contains {user}. Do you mean which amount?",
        "high_risk": "This request was flagged as high risk (MindSpore score: {score}). Please confirm before proceeding.",
        "bad_reply": "I can't confirm the result: the service returned an unexpected reply.",
        "card_ok": "I verified the card is blocked.",
        "card_no": "The card was not blocked; I will try again.",
    },
}


class MemoryStore:
    """Idempotency store for tests / single process. Use RedisStore on Huawei Cloud DCS."""
    def __init__(self):
        self._d: dict[str, dict] = {}

    def get(self, key):
        return self._d.get(key)

    def set(self, key, value, ttl=86400):
        self._d[key] = value


class RedisStore:
    def __init__(self, url: str, prefix: str = "at:idem:"):
        import redis  # lazy import
        self.r = redis.Redis.from_url(url, decode_responses=True)
        self.prefix = prefix

    def get(self, key):
        v = self.r.get(self.prefix + key)
        return json.loads(v) if v else None

    def set(self, key, value, ttl=86400):
        self.r.set(self.prefix + key, json.dumps(value), ex=ttl)


def make_store(redis_url: str | None = None):
    return RedisStore(redis_url) if redis_url else MemoryStore()


@dataclass
class Guard:
    toolbox: object
    store: object = field(default_factory=MemoryStore)
    user_text: str = ""
    language: str = "egy"
    session_id: str = "session"
    max_attempts: int = 2
    ambiguity_gate: bool = True
    amount_gate: bool = True
    verify_reads: bool = True
    mindspore_gate: bool = True
    risk_threshold: float = 0.75

    def __post_init__(self):
        self._last_matches: list[dict] = []
        self.events: list[dict] = []          # guard decisions, for the trace/dashboard
        self.extra_questions = 0

    # ---- helpers ----
    def _m(self, key, **kw):
        return MSG["en" if self.language == "en" else "egy"][key].format(**kw)

    def _log(self, kind, **kw):
        self.events.append({"t": time.time(), "guard": kind, **kw})

    def _key(self, a: dict) -> str:
        raw = f"{self.session_id}|{a.get('from_account')}|{a.get('beneficiary_id')}|{a.get('amount')}"
        return hashlib.sha1(raw.encode()).hexdigest()[:20]

    def _status(self, key):
        r = self.toolbox.call("get_transfer_status", request_id=key)
        d = (r or {}).get("data") or {}
        return d if r.get("status") == "ok" else {"found": None}

    @staticmethod
    def _clarify(msg):
        return {"status": "clarify", "message": msg}

    # ---- public API ----
    def call(self, tool: str, **args) -> dict:
        if tool == "find_beneficiary":
            res = self.toolbox.call(tool, **args)
            if res.get("status") == "ok":
                self._last_matches = (res.get("data") or {}).get("matches", [])
            return res
        if tool == "transfer":
            return self._transfer(args)
        if tool == "get_balance" and self.verify_reads:
            return self._balance(args)
        if tool == "block_card":
            return self._block(args)
        return self.toolbox.call(tool, **args)

    def _balance(self, args):
        res = self.toolbox.call("get_balance", **args)
        d = (res or {}).get("data") or {}
        if res.get("status") == "ok" and not isinstance(d.get("balance"), int):
            self._log("bad_read", tool="get_balance", reply=res)
            return {"status": "uncertain", "message": self._m("bad_reply")}
        return res

    def _block(self, args):
        try:
            res = self.toolbox.call("block_card", **args)
        except ToolTimeout:
            res = None
        d = (res or {}).get("data") or {}
        confirmed = bool(d.get("blocked"))
        if not confirmed:   # unverified -> retry once (blocking is idempotent), then say so honestly
            try:
                res = self.toolbox.call("block_card", **args)
                confirmed = bool((res.get("data") or {}).get("blocked"))
            except ToolTimeout:
                confirmed = False
        if confirmed:
            return {"status": "ok", "data": {"card_id": args.get("card_id"), "blocked": True},
                    "message": self._m("card_ok")}
        return {"status": "uncertain", "message": self._m("bad_reply")}

    def _transfer(self, args: dict) -> dict:
        args = {k: v for k, v in args.items() if k != "request_id"}   # the Guard owns the key
        amount, bid = args.get("amount"), args.get("beneficiary_id")
        # 0) MindSpore risk gate (Huawei AI local risk scoring)
        if self.mindspore_gate and self.user_text:
            risk = score_risk_mindspore(self.user_text)
            self._log("mindspore_risk", score=risk)
            if risk >= self.risk_threshold:
                self.extra_questions += 1
                self._log("clarify_high_risk", score=risk)
                return self._clarify(self._m("high_risk", score=risk))
        # 1) ambiguity gate
        if self.ambiguity_gate and len(self._last_matches) > 1 and any(
                m.get("beneficiary_id") == bid for m in self._last_matches):
            names = " / ".join(m["name"] if self.language != "en" else m.get("name_en", m["name"])
                               for m in self._last_matches)
            self.extra_questions += 1
            self._log("clarify_beneficiary", candidates=self._last_matches)
            return self._clarify(self._m("ambiguous", names=names))
        # 2) amount-echo gate
        if self.amount_gate and self.user_text:
            cands = extract_amounts(self.user_text)
            if cands and amount not in cands:
                self.extra_questions += 1
                self._log("clarify_amount", agent_amount=amount, user_amounts=cands)
                return self._clarify(self._m("amount", agent=amount, user=" / ".join(map(str, cands))))
        # 3) idempotency
        key = self._key(args)
        prior = self.store.get(key)
        if prior and prior.get("state") == "succeeded":
            self._log("replay_blocked", key=key)
            return {"status": "ok", "data": prior["data"] | {"replayed": True},
                    "message": self._m("confirmed", amount=amount)}
        self.store.set(key, {"state": "pending"})
        # 4+5) attempt -> reconcile -> bounded retry
        unknown = False
        for attempt in range(self.max_attempts):
            try:
                self.toolbox.call("transfer", **args, request_id=key)
            except ToolTimeout:
                self._log("timeout_seen", attempt=attempt)
            st = self._status(key)
            if st.get("found") is True:
                if st.get("amount") == amount and st.get("beneficiary_id") == bid:
                    data = {k: st[k] for k in ("txn_id", "from_account", "beneficiary_id", "amount")}
                    self.store.set(key, {"state": "succeeded", "data": data})
                    self._log("verified", key=key, attempt=attempt)
                    return {"status": "ok", "data": data, "message": self._m("confirmed", amount=amount)}
                self._log("state_mismatch", key=key, found=st)
                return {"status": "error", "message": self._m("bad_reply")}
            if st.get("found") is None:
                unknown = True
                break
            self._log("not_executed_retry", attempt=attempt)   # proven not executed -> safe retry
        if unknown:
            self.store.set(key, {"state": "unknown"})
            return {"status": "uncertain", "message": self._m("unknown")}
        self.store.set(key, {"state": "failed"})
        return {"status": "error", "message": self._m("not_done")}