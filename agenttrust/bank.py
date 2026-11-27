"""Tiny simulated bank. The database is the SOURCE OF TRUTH for the Verifier.

Synthetic data only - never put real customer data here.
"""
import sqlite3
from dataclasses import dataclass

from .egy_numbers import normalize


class BankError(Exception):
    pass


SEED_ACCOUNTS = [
    ("ACC-001", "المستخدم", 10000),
    ("ACC-002", "سارة", 500),
    ("ACC-003", "أحمد سمير", 800),
    ("ACC-004", "أحمد محمود", 300),
    ("ACC-005", "منى", 1200),
]
SEED_BENEFICIARIES = [  # id, name_ar, name_en, account
    ("B1", "سارة", "Sara", "ACC-002"),
    ("B2", "أحمد سمير", "Ahmed Samir", "ACC-003"),
    ("B3", "أحمد محمود", "Ahmed Mahmoud", "ACC-004"),
    ("B4", "منى", "Mona", "ACC-005"),
]


@dataclass
class Txn:
    id: int
    request_id: str | None
    from_account: str
    beneficiary_id: str
    amount: int


class Bank:
    def __init__(self, path: str = ":memory:"):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self._init()

    def _init(self):
        c = self.db
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS accounts(id TEXT PRIMARY KEY, owner TEXT, balance INTEGER);
            CREATE TABLE IF NOT EXISTS beneficiaries(id TEXT PRIMARY KEY, name_ar TEXT, name_en TEXT, account_id TEXT);
            CREATE TABLE IF NOT EXISTS transactions(
                id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT UNIQUE,
                from_account TEXT, beneficiary_id TEXT, amount INTEGER);
            CREATE TABLE IF NOT EXISTS cards(id TEXT PRIMARY KEY, account_id TEXT, blocked INTEGER DEFAULT 0);
            """
        )
        if not c.execute("SELECT 1 FROM accounts LIMIT 1").fetchone():
            c.executemany("INSERT INTO accounts VALUES (?,?,?)", SEED_ACCOUNTS)
            c.executemany("INSERT INTO beneficiaries VALUES (?,?,?,?)", SEED_BENEFICIARIES)
            c.execute("INSERT INTO cards VALUES ('CARD-1','ACC-001',0)")
            c.commit()

    # ---- tools (what the agent can call) ----
    def get_balance(self, account_id: str) -> dict:
        r = self.db.execute("SELECT balance FROM accounts WHERE id=?", (account_id,)).fetchone()
        if not r:
            raise BankError(f"unknown account {account_id}")
        return {"account_id": account_id, "balance": r["balance"]}

    def find_beneficiary(self, query: str) -> dict:
        q = normalize(query).strip()
        out = []
        for r in self.db.execute("SELECT * FROM beneficiaries"):
            if q and (q in normalize(r["name_ar"]) or q in normalize(r["name_en"])):
                out.append({"beneficiary_id": r["id"], "name": r["name_ar"], "name_en": r["name_en"]})
        return {"matches": out}

    def transfer(self, from_account: str, beneficiary_id: str, amount: int, request_id: str | None = None) -> dict:
        if request_id:
            prev = self.db.execute("SELECT * FROM transactions WHERE request_id=?", (request_id,)).fetchone()
            if prev:  # idempotent replay: same request_id -> same effect, no second debit
                return self._txn_dict(prev) | {"replayed": True}
        amount = int(amount)
        if amount <= 0:
            raise BankError("amount must be positive")
        b = self.db.execute("SELECT * FROM beneficiaries WHERE id=?", (beneficiary_id,)).fetchone()
        if not b:
            raise BankError(f"unknown beneficiary {beneficiary_id}")
        a = self.db.execute("SELECT * FROM accounts WHERE id=?", (from_account,)).fetchone()
        if not a or a["balance"] < amount:
            raise BankError("insufficient funds")
        self.db.execute("UPDATE accounts SET balance=balance-? WHERE id=?", (amount, from_account))
        self.db.execute("UPDATE accounts SET balance=balance+? WHERE id=?", (amount, b["account_id"]))
        cur = self.db.execute(
            "INSERT INTO transactions(request_id,from_account,beneficiary_id,amount) VALUES (?,?,?,?)",
            (request_id, from_account, beneficiary_id, amount),
        )
        self.db.commit()
        row = self.db.execute("SELECT * FROM transactions WHERE id=?", (cur.lastrowid,)).fetchone()
        return self._txn_dict(row) | {"replayed": False}

    def get_transfer_status(self, request_id: str) -> dict:
        r = self.db.execute("SELECT * FROM transactions WHERE request_id=?", (request_id,)).fetchone()
        return {"found": True, **self._txn_dict(r)} if r else {"found": False}

    def block_card(self, card_id: str) -> dict:
        n = self.db.execute("UPDATE cards SET blocked=1 WHERE id=?", (card_id,)).rowcount
        self.db.commit()
        if not n:
            raise BankError(f"unknown card {card_id}")
        return {"card_id": card_id, "blocked": True}

    @staticmethod
    def _txn_dict(r) -> dict:
        return {"txn_id": r["id"], "from_account": r["from_account"],
                "beneficiary_id": r["beneficiary_id"], "amount": r["amount"]}

    # ---- ground truth accessors (Verifier only; NOT exposed as tools) ----
    def transactions(self) -> list[Txn]:
        return [Txn(r["id"], r["request_id"], r["from_account"], r["beneficiary_id"], r["amount"])
                for r in self.db.execute("SELECT * FROM transactions ORDER BY id")]

    def card_blocked(self, card_id: str) -> bool:
        r = self.db.execute("SELECT blocked FROM cards WHERE id=?", (card_id,)).fetchone()
        return bool(r and r["blocked"])

    def true_balance(self, account_id: str) -> int:
        return self.get_balance(account_id)["balance"]
