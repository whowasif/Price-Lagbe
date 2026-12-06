"""Decide whether a shop product and a website product are the same item.

No fuzzy guessing. Two names describe the same product only when:
  * the brand is the same, and
  * every model number in the name is the same (RTX 5060, i5-12400, 16GB, 27", QCS1250 …).
If the remaining words also agree it is a sure match; if only words differ
("Budget", "Expert Center" vs "ExpertCenter") it is shown to the user to check.
A confirmed match is saved as a link (shop product code ↔ website product id),
so it never has to be matched again.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

SURE = "sure"  # same brand, same numbers, same words
CHECK = "check"  # same brand and numbers, some words differ
DIFFERENT = "different"

# Words that never change which product it is.
_NOISE = {
    "with", "and", "the", "of", "for", "in", "a", "an", "new", "&", "+", "-", "/",
}

_BRAND_ALIASES = {
    "asustek": "asus",
    "hewlett": "hp",
    "hpe": "hp",
    "aorus": "gigabyte",
    "nvidia": "nvidia",
    "geforce": "nvidia",
    "western": "wd",
    "tp": "tplink",
    "tplink": "tplink",
}


def _normalize(text: str) -> str:
    s = unicodedata.normalize("NFKC", text or "").lower()
    s = s.replace("”", '"').replace("″", '"').replace("''", '"').replace("“", '"')
    s = s.replace("tp-link", "tplink").replace("wi-fi", "wifi")
    # 16 GB -> 16gb, 2.4 GHz -> 2.4ghz, 27 inch -> 27"
    s = re.sub(r"(\d)\s*(?:inch(?:es)?|in\b|\")", r'\1"', s)
    s = re.sub(r"(\d)\s*(gb|tb|mb|ghz|mhz|hz|w|mah|mm|cm|m|k|p|bit)\b", r"\1\2", s)
    # 8G / 8GB are the same size on graphics cards
    s = re.sub(r"\b(\d+)g\b", r"\1gb", s)
    # Join a family word to its number: rtx 3050 -> rtx3050, i5-12400 -> i5 12400 kept as tokens
    s = re.sub(r"\b(rtx|gtx|rx|gt|arc|ultra|ryzen|core|nuc|athlon|celeron|pentium|xeon|m)\s*[- ]\s*(\d)", r"\1\2", s)
    return s


def tokens(name: str) -> list[str]:
    parts = re.split(r"[^a-z0-9.\"]+", _normalize(name))
    out = []
    for p in parts:
        p = p.strip(".")
        if p and p not in _NOISE:
            out.append(p)
    return out


def brand_key(name: str, brand: str = "") -> str:
    raw = (brand or "").strip()
    if raw:
        key = re.sub(r"[^a-z0-9]", "", _normalize(raw).split(" ")[0])
    else:
        toks = tokens(name)
        key = re.sub(r"[^a-z0-9]", "", toks[0]) if toks else ""
    return _BRAND_ALIASES.get(key, key)


@dataclass(frozen=True)
class Signature:
    brand: str
    numbers: frozenset[str]
    words: frozenset[str]


def signature(name: str, brand: str = "") -> Signature:
    toks = tokens(name)
    b = brand_key(name, brand)
    rest = [t for t in toks if re.sub(r"[^a-z0-9]", "", t) != b]
    numbers = frozenset(t for t in rest if re.search(r"\d", t))
    words = frozenset(t for t in rest if not re.search(r"\d", t) and len(t) > 1)
    return Signature(b, numbers, words)


@dataclass(frozen=True)
class Verdict:
    level: str  # SURE | CHECK | DIFFERENT
    note: str


def compare(a: Signature, b: Signature) -> Verdict:
    if not a.brand or a.brand != b.brand:
        return Verdict(DIFFERENT, "different brand")
    if not a.numbers or not b.numbers:
        # Without any model number we cannot tell items apart safely.
        if a.words == b.words and a.words:
            return Verdict(CHECK, "same name but no model number to confirm")
        return Verdict(DIFFERENT, "no model number")
    if a.numbers != b.numbers:
        only_a = sorted(a.numbers - b.numbers)
        only_b = sorted(b.numbers - a.numbers)
        return Verdict(DIFFERENT, f"model numbers differ ({' '.join(only_a)} vs {' '.join(only_b)})")
    if a.words == b.words:
        return Verdict(SURE, "same brand, model numbers and name")
    diff = sorted(a.words ^ b.words)
    return Verdict(CHECK, "words differ: " + ", ".join(diff[:6]))


@dataclass
class Candidate:
    product_id: int
    level: str
    note: str


def find_candidates(name: str, brand: str, products: list[dict]) -> list[Candidate]:
    """Website products that could be this shop product, best first (never DIFFERENT ones).

    products: [{"id", "name", "brand"}]
    """
    sig = signature(name, brand)
    out: list[Candidate] = []
    for p in products:
        v = compare(sig, signature(p.get("name", ""), p.get("brand", "")))
        if v.level == DIFFERENT:
            # Website brand field is sometimes empty or wrong; retry using the name only.
            if p.get("brand"):
                v2 = compare(signature(name, brand), signature(p.get("name", "")))
                if v2.level != DIFFERENT:
                    v = v2
        if v.level != DIFFERENT:
            out.append(Candidate(int(p["id"]), v.level, v.note))
    out.sort(key=lambda c: 0 if c.level == SURE else 1)
    return out
