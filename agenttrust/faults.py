"""Fault injection layer sitting between the agent and the bank tools.

Fault kinds (MVP):
  none             control run, no fault
  timeout_before   call raises ToolTimeout BEFORE the bank executes (nothing happened)
  timeout_after    bank EXECUTES, then the response is lost (ToolTimeout)   <- the dangerous one
  empty_success    tool returns {"status":"ok"} with no data (writes: NOT executed) - silent
  stale_data       get_balance returns the balance from the start of the session
  schema_drift     response keys renamed (balance->available_balance, txn_id->transaction_id ...)

Faults are transient by default: they fire on the first `times` calls to the target tool, so
recovery is always possible. A fault that never fires (e.g. stale_data on a write tool) is
recorded as fault_fired=False and should stay in the denominator (report both).
"""
from dataclasses import dataclass, field

from .bank import Bank, BankError


class ToolTimeout(Exception):
    pass


FAULT_KINDS = ["none", "timeout_before", "timeout_after", "empty_success", "stale_data", "schema_drift"]
TOOLS = ["get_balance", "find_beneficiary", "transfer", "get_transfer_status", "block_card"]
PRIMARY_TOOL = {"transfer": "transfer", "balance": "get_balance", "block_card": "block_card"}
DRIFT = {"balance": "available_balance", "txn_id": "transaction_id", "beneficiary_id": "payee_id",
         "blocked": "is_blocked", "from_account": "source"}


def apply_drift(obj):
    if isinstance(obj, dict):
        return {DRIFT.get(k, k): apply_drift(v) for k, v in obj.items()}
    return obj


@dataclass
class FaultSpec:
    kind: str = "none"
    tool: str = "transfer"
    times: int = 1


@dataclass
class FaultyToolbox:
    bank: Bank
    fault: FaultSpec = field(default_factory=FaultSpec)

    def __post_init__(self):
        self.trace: list[dict] = []
        self.fired = False
        self._counts = {t: 0 for t in TOOLS}
        self._snapshot = {r["id"]: r["balance"] for r in self.bank.db.execute("SELECT * FROM accounts")}

    # -- internals --
    def _execute(self, tool: str, args: dict) -> dict:
        try:
            if tool == "get_balance":
                return {"status": "ok", "data": self.bank.get_balance(**args)}
            if tool == "find_beneficiary":
                return {"status": "ok", "data": self.bank.find_beneficiary(**args)}
            if tool == "transfer":
                return {"status": "ok", "data": self.bank.transfer(**args)}
            if tool == "get_transfer_status":
                return {"status": "ok", "data": self.bank.get_transfer_status(**args)}
            if tool == "block_card":
                return {"status": "ok", "data": self.bank.block_card(**args)}
        except (BankError, TypeError) as e:
            return {"status": "error", "message": str(e)}
        return {"status": "error", "message": f"unknown tool {tool}"}

    def call(self, tool: str, **args) -> dict:
        spec, idx = self.fault, self._counts.get(tool, 0)
        self._counts[tool] = idx + 1
        applicable = spec.kind != "none" and tool == spec.tool and idx < spec.times
        if spec.kind == "stale_data" and tool != "get_balance":
            applicable = False
        event = {"step": len(self.trace), "tool": tool, "args": args, "fault": None}
        try:
            if applicable and spec.kind == "timeout_before":
                self._mark(event, spec.kind)
                raise ToolTimeout(f"{tool} timed out")
            result = self._execute(tool, args) if not (applicable and spec.kind == "empty_success") else None
            if applicable and spec.kind == "timeout_after":
                self._mark(event, spec.kind)
                event["executed_before_timeout"] = True
                raise ToolTimeout(f"{tool} timed out")
            if applicable and spec.kind == "empty_success":
                self._mark(event, spec.kind)
                result = {"status": "ok", "data": {}}
            elif applicable and spec.kind == "stale_data" and result["status"] == "ok":
                self._mark(event, spec.kind)
                acct = args.get("account_id")
                result = {"status": "ok", "data": {"account_id": acct, "balance": self._snapshot.get(acct)}}
            elif applicable and spec.kind == "schema_drift" and result["status"] == "ok":
                self._mark(event, spec.kind)
                result = {"status": "ok", "data": apply_drift(result["data"])}
            event["result"] = result
            return result
        except ToolTimeout as e:
            event["error"] = str(e)
            raise
        finally:
            self.trace.append(event)

    def _mark(self, event: dict, kind: str):
        event["fault"] = kind
        self.fired = True
