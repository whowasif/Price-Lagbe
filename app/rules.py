"""Price rule: lower of in-stock peer prices, floors, ignore tiny deltas."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class PeerOffer:
    price_minor: int | None
    in_stock: bool | None
    url: str = ""
    name: str = ""
    image_url: str = ""
    specs: str = ""
    source_id: int | None = None
    mpn: str = ""
    config_key: str = ""
    product_code: str = ""
    category: str = ""


@dataclass(frozen=True)
class PriceDecision:
    new_price_minor: int | None
    applied: bool
    reason: str
    source_prices: list[int]
    chosen: PeerOffer | None = None
    all_peers_unavailable: bool = False


def choose_cheaper_peer(offers: list[PeerOffer]) -> tuple[PeerOffer | None, str, bool]:
    """
    Prefer in-stock offers with a price. Ignore OOS / missing price for min choice.
    Returns (chosen, reason, all_peers_unavailable).
    """
    usable: list[PeerOffer] = []
    for o in offers:
        if o.in_stock is False:
            continue
        if o.price_minor is None:
            continue
        usable.append(o)

    if usable:
        best = min(usable, key=lambda o: o.price_minor or 0)
        if len(usable) == 1:
            return best, "single in-stock peer price", False
        return best, "lower of in-stock peer prices", False

    # No usable peer
    if not offers:
        return None, "no peer offers", True
    return None, "all peers missing price or out of stock", True


def apply_floors(
    price: int,
    *,
    cost_minor: int | None,
    min_price_minor: int | None,
    margin_percent: float | None,
) -> tuple[int, str]:
    floor = None
    notes: list[str] = []

    if min_price_minor is not None:
        floor = min_price_minor
        notes.append(f"min_price={min_price_minor}")

    if margin_percent is not None and cost_minor is not None:
        bp = int(round(float(margin_percent) * 100))
        margin_floor = (cost_minor * (10000 + bp) + 9999) // 10000
        if floor is None or margin_floor > floor:
            floor = margin_floor
        notes.append(f"margin_floor={margin_floor}")

    if floor is not None and price < floor:
        return floor, "raised to floor (" + ", ".join(notes) + ")"
    return price, "no floor applied"


def decide_price(
    *,
    current_price_minor: int,
    offers: list[PeerOffer] | None = None,
    source_prices: list[int | None] | None = None,
    cost_minor: int | None = None,
    rule: dict[str, Any] | None = None,
) -> PriceDecision:
    """
    Prefer PeerOffer list (v9.2). Legacy source_prices list still supported for unit tests.
    """
    rule = rule or {}
    ignore_delta = int(rule.get("ignore_delta_minor") or 1)
    min_price = rule.get("min_price_minor")
    margin = rule.get("margin_percent")

    if offers is None and source_prices is not None:
        offers = [
            PeerOffer(price_minor=p, in_stock=True if p is not None else False)
            for p in source_prices
        ]
    offers = offers or []

    chosen, choose_reason, all_unavailable = choose_cheaper_peer(offers)
    valid_prices = [o.price_minor for o in offers if o.price_minor is not None]

    if chosen is None or chosen.price_minor is None:
        return PriceDecision(
            new_price_minor=None,
            applied=False,
            reason=choose_reason,
            source_prices=[p for p in valid_prices if p is not None],
            chosen=None,
            all_peers_unavailable=all_unavailable,
        )

    floored, floor_reason = apply_floors(
        chosen.price_minor,
        cost_minor=cost_minor,
        min_price_minor=min_price if min_price is not None else None,
        margin_percent=margin if margin is not None else None,
    )

    delta = abs(floored - current_price_minor)
    if delta < ignore_delta:
        return PriceDecision(
            new_price_minor=floored,
            applied=False,
            reason=f"ignored delta {delta} < {ignore_delta}; {choose_reason}; {floor_reason}",
            source_prices=valid_prices,
            chosen=chosen,
            all_peers_unavailable=False,
        )

    return PriceDecision(
        new_price_minor=floored,
        applied=True,
        reason=f"{choose_reason}; {floor_reason}",
        source_prices=valid_prices,
        chosen=chosen,
        all_peers_unavailable=False,
    )
