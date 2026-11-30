"""Money helpers: integer minor units only — never float."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Money:
    minor: int
    currency: str = "BDT"

    def __post_init__(self) -> None:
        if not isinstance(self.minor, int):
            raise TypeError("Money.minor must be int")

    def format_major(self, number_format: str = "en") -> str:
        negative = self.minor < 0
        abs_minor = abs(self.minor)
        major, frac = divmod(abs_minor, 100)
        if number_format == "eu":
            text = f"{major:,}".replace(",", ".") + f",{frac:02d}"
        else:
            text = f"{major:,}.{frac:02d}"
        return f"-{text}" if negative else text


def major_to_minor(major_str: str, number_format: str = "en") -> int:
    """Parse a decimal money string into integer minor units."""
    cleaned = major_str.strip()
    if not cleaned:
        raise ValueError("empty money string")
    cleaned = re.sub(r"[^\d,.\-]", "", cleaned)
    negative = cleaned.startswith("-")
    cleaned = cleaned.lstrip("-")

    if number_format == "eu":
        # 1.299,00 or 1299,00
        if "," in cleaned:
            whole, _, frac = cleaned.rpartition(",")
            whole = whole.replace(".", "")
            frac = (frac + "00")[:2]
        else:
            whole = cleaned.replace(".", "")
            frac = "00"
    else:
        # 1,299.00 or 1299.00
        if "." in cleaned:
            whole, _, frac = cleaned.rpartition(".")
            whole = whole.replace(",", "")
            frac = (frac + "00")[:2]
        else:
            whole = cleaned.replace(",", "")
            frac = "00"

    if not whole:
        whole = "0"
    if not whole.isdigit() or not frac.isdigit():
        raise ValueError(f"cannot parse money: {major_str!r}")
    minor = int(whole) * 100 + int(frac)
    return -minor if negative else minor


def parse_price(text: str, number_format: str = "en") -> int | None:
    """Extract the first money-looking number from text; return minor units or None."""
    if not text:
        return None
    text = text.strip()
    # Prefer patterns with separators
    patterns = [
        r"-?\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{1,2})?",
        r"-?\d+[.,]\d{1,2}",
        r"-?\d+",
    ]
    for pat in patterns:
        m = re.search(pat, text)
        if m:
            try:
                return major_to_minor(m.group(0), number_format)
            except ValueError:
                continue
    return None


def minor_delta(a: int, b: int) -> int:
    return abs(a - b)
