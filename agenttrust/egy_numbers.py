"""Rule-based extraction of amounts from Egyptian-Arabic / English text.

Used as an *independent* parser by the Guard's amount-echo gate and by tests.
It is deliberately conservative: if it cannot find an amount it returns [] and the
gate stays silent. Extend the word tables as you meet new forms in real data.
"""
import re

_AR_INDIC = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_DIACRITICS = re.compile("[\u064B-\u0652\u0670\u0640]")


def normalize(text: str) -> str:
    t = text.translate(_AR_INDIC)
    t = _DIACRITICS.sub("", t)
    t = re.sub("[أإآ]", "ا", t)
    t = t.replace("ى", "ي").replace("ة", "ه")
    t = re.sub(r"(?<=\d),(?=\d{3})", "", t)          # 2,500 -> 2500
    return t.lower()


UNITS = {
    "واحد": 1, "واحده": 1, "اتنين": 2, "اثنين": 2, "تلاته": 3, "ثلاثه": 3, "تلات": 3, "ثلاث": 3,
    "اربعه": 4, "اربع": 4, "خمسه": 5, "خمس": 5, "سته": 6, "ست": 6, "سبعه": 7, "سبع": 7,
    "تمانيه": 8, "ثمانيه": 8, "تمان": 8, "ثمان": 8, "تسعه": 9, "تسع": 9, "عشره": 10, "عشر": 10,
    "حداشر": 11, "اطناشر": 12, "تلتاشر": 13, "اربعتاشر": 14, "خمستاشر": 15,
    "ستاشر": 16, "سبعتاشر": 17, "طمنتاشر": 18, "تسعتاشر": 19,
}
TENS = {
    "عشرين": 20, "تلاتين": 30, "ثلاثين": 30, "اربعين": 40, "خمسين": 50,
    "ستين": 60, "سبعين": 70, "تمانين": 80, "ثمانين": 80, "تسعين": 90,
}
HUNDREDS = {
    "ميه": 100, "مايه": 100, "مائه": 100, "ميتين": 200, "مئتين": 200, "مائتين": 200, "مايتين": 200,
    "تلتميه": 300, "تلاتميه": 300, "ثلاثمائه": 300, "ربعميه": 400, "اربعميه": 400, "اربعمائه": 400,
    "خمسميه": 500, "خمسمائه": 500, "ستميه": 600, "ستمائه": 600, "سبعميه": 700, "سبعمائه": 700,
    "تمنميه": 800, "تمانميه": 800, "ثمانمائه": 800, "تسعميه": 900, "تسعمائه": 900,
}
SMALL = {**UNITS, **TENS, **HUNDREDS}
THOUSAND = {"الف"}
THOUSANDS_2 = {"الفين"}
THOUSANDS_PL = {"الاف", "تلاف"}
HALF = {"نص", "نصف"}
CURRENCY = {"جنيه", "جنيها", "جنيهات", "egp", "pound", "pounds", "le"}


def _strip_waw(tok: str) -> str:
    known = SMALL.keys() | THOUSAND | THOUSANDS_2 | THOUSANDS_PL | HALF
    if tok in known:
        return tok
    if tok.startswith("و") and tok[1:] in known:
        return tok[1:]
    return tok


def extract_amounts(text: str) -> list[int]:
    t = normalize(text)
    found: set[int] = set()
    for m in re.finditer(r"(\d+)(?:\s*(الاف|تلاف|الف|k))?", t):
        v = int(m.group(1))
        if m.group(2):
            v *= 1000
        found.add(v)
    tokens = [_strip_waw(x) for x in re.findall(r"\w+", t)]
    state = {"total": 0, "cur": 0, "in_num": False, "last_big": None}

    def flush(next_tok):
        val = state["total"] + state["cur"]
        if state["in_num"] and val > 0 and (val >= 10 or next_tok in CURRENCY):
            found.add(val)
        state.update(total=0, cur=0, in_num=False, last_big=None)

    prev = ""
    for tok in tokens:
        if (tok in THOUSAND or tok in THOUSANDS_PL) and prev.isdigit():
            prev = tok          # already handled by the digit regex ("5 الاف")
            continue
        prev_tok, prev = prev, tok
        if tok.isdigit():
            flush(tok)
        elif tok in SMALL:
            state["cur"] += SMALL[tok]
            state["in_num"] = True
            if tok in HUNDREDS:
                state["last_big"] = "hundred"
        elif tok in THOUSAND or tok in THOUSANDS_PL:
            state["total"] += (state["cur"] or 1) * 1000
            state.update(cur=0, in_num=True, last_big="thousand")
        elif tok in THOUSANDS_2:
            state["total"] += 2000
            state.update(cur=0, in_num=True, last_big="thousand")
        elif tok in HALF and state["in_num"] and state["cur"] == 0 and state["last_big"] == "thousand":
            state["cur"] = 500
        elif tok in HALF and state["in_num"] and state["last_big"] == "hundred":
            state["cur"] += 50
        else:
            flush(tok)
    flush(None)
    return sorted(found)
