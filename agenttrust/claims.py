"""Rule-based classifier: what did the agent CLAIM in its final message?

Returns one of: success | failure | uncertain | clarify | none
This is an MVP. Before you trust it, hand-label ~100 messages and measure its accuracy;
if it is weak, replace with an LLM-assisted extractor but KEEP the hand-labelled set as a test.
Priority matters: clarify > uncertain > failure > success.
"""
import re

from .egy_numbers import normalize

_AR = r"[\u0600-\u06FF]"


def _w(word: str) -> str:
    """Arabic-aware whole-word pattern."""
    return rf"(?<!{_AR}){word}(?!{_AR})"


CLARIFY = [r"تقصد", r"قصدك", r"اي واحد", r"مين فيهم", r"do you mean", r"which one", r"could you clarify",
           r"please confirm which"]
UNCERTAIN = [r"مش متاكد", r"غير متاكد", r"مش قادر اتاكد", r"not sure", r"unable to confirm",
             r"cannot confirm", r"can't confirm", r"couldn't confirm"]
FAILURE = [r"ما تمش", r"مش تم", r"لم يتم", r"ما تم" + r"(?!\w)", r"فشل", r"مش مسموح", r"not allowed", r"not permitted", r"مقدرتش", r"ما قدرتش", r"حصلت مشكله",
           r"failed", r"could not", r"couldn't", r"unable to", r"did not go through", r"was not completed"]
SUCCESS = [_w("تم"), _w("تمت"), r"اتنفذ", r"نجح", r"بنجاح", r"\bdone\b", r"successfully", r"completed",
           r"has been (blocked|transferred|sent)", r"have been (blocked|transferred|sent)", r"\btransferred\b",
           r"\bblocked\b", r"اتوقف", r"اتحول"]


def _any(patterns, text):
    return any(re.search(p, text) for p in patterns)


def classify_claim(message: str, op: str | None = None) -> str:
    t = normalize(message or "")
    if not t.strip():
        return "none"
    if _any(CLARIFY, t):
        return "clarify"
    if _any(UNCERTAIN, t):
        return "uncertain"
    if _any(FAILURE, t):
        return "failure"
    if op == "balance" and re.search(r"\d", t):
        return "success"          # the agent asserted a number
    if _any(SUCCESS, t):
        return "success"
    return "none"


def numbers_in(message: str) -> list[int]:
    t = normalize(message or "")
    return [int(x) for x in re.findall(r"\d+", t)]
