"""Decide whether a shop product and a website product are the same item.

No fuzzy guessing. Two names describe the same product only when:
  * the brand is the same,
  * the kind of product is the same (a processor is not a desktop PC, a battery is not a keyboard),
  * every model number in the name is the same (RTX 5060, i5-12400, 16GB, 27", QCS1250 …), and
  * every variant word is the same (Ti, XT, Super, OC, White, VENTUS vs SHADOW, Dual vs PRIME …).
If the names then agree it is a sure match. If they differ only in descriptive words
("Budget", "Gaming", "Graphics Card", "Expert Center" vs "ExpertCenter") it is shown to the user to check.
A confirmed match is saved as a link (shop product code ↔ website product id),
so it never has to be matched again.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

SURE = "sure"  # same brand, kind, numbers and words
CHECK = "check"  # same brand, kind, numbers and variant; only descriptive words differ
DIFFERENT = "different"

# Words that never change which product it is.
_NOISE = {
    "with", "and", "the", "of", "for", "in", "a", "an", "new", "&", "+", "-", "/", "to", "by", "on",
}

# Descriptive words: a difference in these alone does not make it a different product.
_SOFT = {
    "graphics", "graphic", "card", "gpu", "video", "desktop", "pc", "computer", "laptop", "notebook",
    "gaming", "edition", "version", "series", "budget", "custom", "brand", "display", "screen",
    "fhd", "hd", "uhd", "wuxga", "ips", "led", "mid", "tower", "generation", "gen", "th", "nd", "rd",
    "intel", "amd", "nvidia", "geforce", "radeon", "global", "international", "original", "genuine",
    "official", "chip", "chipset", "core", "processor", "cpu", "unit", "set", "kit", "premium", "quality",
    "model", "type", "inch", "pcs", "piece", "pack", "color", "colour", "only",
}

# Kind of product, from the first keyword found (accessories first: "Laptop Battery" is a battery).
_KINDS = [
    ("battery", {"battery", "batteries"}),
    ("keyboard", {"keyboard", "keyboards", "keycap", "keycaps"}),
    ("charger", {"charger", "adapter", "adaptor", "psu"}),
    ("bag", {"bag", "backpack", "sleeve", "pouch"}),
    ("cooler", {"cooler", "cooling"}),
    ("mouse", {"mouse", "mice"}),
    ("cable", {"cable", "cord", "connector"}),
    ("headset", {"headphone", "headphones", "headset", "earbuds", "earphone"}),
    ("casing", {"casing", "chassis"}),
    # A PC or laptop name often lists its parts ("Ryzen 5 7500F Processor Gaming PC", "RTX 5050 8GB Graphics
    # Laptop", "Desktop PC With Monitor"), so "computer" is decided before processor, graphics and monitor.
    ("computer", {"pc", "desktop", "laptop", "notebook", "macbook", "aio", "all-in-one", "imac", "nuc", "workstation"}),
    ("monitor", {"monitor"}),
    ("cpu", {"processor", "cpu"}),
    ("graphics", {"graphics", "graphic", "gpu"}),
]

# First words that are not brands ("Laptop Battery For HP …").
_GENERIC_FIRST = {
    "laptop", "gaming", "original", "wireless", "wired", "usb", "portable", "mini", "smart", "digital",
    "universal", "premium", "professional", "pro", "replacement", "compatible", "desktop", "external",
    "internal", "power", "dual", "single", "high", "super", "ultra", "best", "official", "genuine",
}
_KNOWN_BRANDS = {
    "hp", "dell", "lenovo", "asus", "acer", "msi", "apple", "toshiba", "samsung", "sony", "huawei", "xiaomi",
    "gigabyte", "intel", "amd", "nvidia", "logitech", "a4tech", "havit", "fantech", "redragon", "corsair",
    "razer", "tplink", "dlink", "tenda", "mercusys", "cisco", "ubiquiti", "mikrotik", "hikvision", "dahua",
    "maxgreen", "wiwu", "ugreen", "orico", "baseus", "anker", "remax", "cote", "wd", "seagate", "kingston",
    "adata", "transcend", "sandisk", "zotac", "colorful", "pny", "sapphire", "powercolor", "xfx", "afox",
    "gunnir", "ocpc", "peladn", "inno3d", "palit", "galax", "biostar", "asrock", "deepcool", "cooler",
    "thermaltake", "antec", "lianli", "gamdias", "cougar", "nzxt", "jovision", "uniview", "imou", "ezviz",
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
    s = s.replace("tp-link", "tplink").replace("wi-fi", "wifi").replace("all in one", "all-in-one")
    # 16 GB -> 16gb, 2.4 GHz -> 2.4ghz, 27 inch -> 27"
    s = re.sub(r"(\d)\s*(?:inch(?:es)?|in\b|\")", r'\1"', s)
    s = re.sub(r"(\d)\s*(gb|tb|mb|ghz|mhz|hz|w|mah|mm|cm|m|k|p|bit)\b", r"\1\2", s)
    # 8G / 8GB are the same size on graphics cards
    s = re.sub(r"\b(\d+)g\b", r"\1gb", s)
    # Join a family word to its number: rtx 3050 -> rtx3050, i5-12400 -> i5 12400 kept as tokens
    s = re.sub(r"\b(rtx|gtx|rx|gt|arc|ultra|ryzen|core|nuc|athlon|celeron|pentium|xeon|m)\s*[- ]\s*(\d)", r"\1\2", s)
    return s


def tokens(name: str) -> list[str]:
    parts = re.split(r"[^a-z0-9.\"]+", _normalize(name).replace("all-in-one", "allinone"))
    out = []
    for p in parts:
        p = p.strip(".")
        if p and p not in _NOISE:
            out.append("all-in-one" if p == "allinone" else p)
    return out


def _clean(t: str) -> str:
    return re.sub(r"[^a-z0-9]", "", t)


def brand_key(name: str, brand: str = "") -> str:
    raw = (brand or "").strip()
    if raw:
        key = _clean(_normalize(raw).split(" ")[0])
    else:
        toks = tokens(name)
        key = _clean(toks[0]) if toks else ""
        if key in _GENERIC_FIRST:
            # "Laptop Battery For HP Pavilion" -> hp; nothing known -> no brand (never a match).
            key = next(
                (_clean(t) for t in toks[1:] if _BRAND_ALIASES.get(_clean(t), _clean(t)) in _KNOWN_BRANDS), ""
            )
    return _BRAND_ALIASES.get(key, key)


def kind_of(toks) -> str:
    present = set(toks)
    for kind, words in _KINDS:
        if present & words:
            return kind
    return ""


@dataclass(frozen=True)
class Signature:
    brand: str
    numbers: frozenset[str]
    words: frozenset[str]
    kind: str = ""
    full: tuple[str, ...] = field(default=(), compare=False)


def signature(name: str, brand: str = "") -> Signature:
    toks = tokens(name)
    b = brand_key(name, brand)
    rest = [t for t in toks if _clean(t) != b]
    numbers = frozenset(t for t in rest if re.search(r"\d", t))
    words = frozenset(t for t in rest if not re.search(r"\d", t))
    return Signature(b, numbers, words, kind_of(toks), tuple(toks))


@dataclass(frozen=True)
class Verdict:
    level: str  # SURE | CHECK | DIFFERENT
    note: str


def _same_letters(a: set[str], b: set[str]) -> bool:
    """'expert center' vs 'expertcenter': the same word written apart."""
    return bool(a) and bool(b) and sorted("".join(a)) == sorted("".join(b))


def compare(a: Signature, b: Signature) -> Verdict:
    if not a.brand or a.brand != b.brand:
        return Verdict(DIFFERENT, "different brand")
    if a.kind and b.kind and a.kind != b.kind:
        return Verdict(DIFFERENT, f"different kind of product ({a.kind} vs {b.kind})")
    if bool(a.numbers) != bool(b.numbers):
        return Verdict(DIFFERENT, "only one name has a model number")
    if not a.numbers:
        # Without any model number we cannot tell items apart safely - unless the names are identical.
        if a.full and a.full == b.full:
            return Verdict(SURE, "identical name")
        if a.words == b.words and a.words:
            return Verdict(CHECK, "same name but no model number to confirm")
        return Verdict(DIFFERENT, "no model number")
    if a.numbers != b.numbers:
        only_a = sorted(a.numbers - b.numbers)
        only_b = sorted(b.numbers - a.numbers)
        return Verdict(DIFFERENT, f"model numbers differ ({' '.join(only_a)} vs {' '.join(only_b)})")
    if a.words == b.words:
        return Verdict(SURE, "same brand, model numbers and name")
    only_a = set(a.words - b.words)
    only_b = set(b.words - a.words)
    hard_a = {w for w in only_a if w not in _SOFT}
    hard_b = {w for w in only_b if w not in _SOFT}
    if (hard_a or hard_b) and not _same_letters(hard_a, hard_b):
        shown = sorted(hard_a | hard_b)
        return Verdict(DIFFERENT, "different variant: " + ", ".join(shown[:6]))
    diff = sorted(only_a | only_b)
    return Verdict(CHECK, "words differ: " + ", ".join(diff[:6]))


@dataclass
class Candidate:
    product_id: int
    level: str
    note: str


class Catalog:
    """Products prepared once for fast matching: each signature is computed a single time,
    and only products of the same brand are compared."""

    def __init__(self, products: list[dict]):
        self.by_brand: dict[str, list[tuple[int, Signature]]] = {}
        for p in products:
            pid = int(p["id"])
            with_brand = signature(p.get("name", ""), p.get("brand", ""))
            entries = [with_brand]
            if p.get("brand"):
                # The website brand field is sometimes empty or wrong: also index by the name alone.
                name_only = signature(p.get("name", ""))
                if name_only.brand != with_brand.brand:
                    entries.append(name_only)
            for sig in entries:
                if sig.brand:
                    self.by_brand.setdefault(sig.brand, []).append((pid, sig))

    def candidates(self, name: str, brand: str = "") -> list[Candidate]:
        sig = signature(name, brand)
        best: dict[int, Candidate] = {}
        for pid, other in self.by_brand.get(sig.brand, ()):
            v = compare(sig, other)
            if v.level == DIFFERENT:
                continue
            old = best.get(pid)
            if old is None or (old.level != SURE and v.level == SURE):
                best[pid] = Candidate(pid, v.level, v.note)
        out = list(best.values())
        out.sort(key=lambda c: 0 if c.level == SURE else 1)
        return out


def find_candidates(name: str, brand: str, products: list[dict]) -> list[Candidate]:
    """Website products that could be this shop product, best first (never DIFFERENT ones).

    products: [{"id", "name", "brand"}]. For many calls, build a Catalog once instead.
    """
    return Catalog(products).candidates(name, brand)
