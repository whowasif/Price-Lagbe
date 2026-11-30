"""Product matching per RULES v9.2: URL → MPN → MPN+config → exact title."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass


def normalize_title(title: str | None) -> str:
    if not title:
        return ""
    text = unicodedata.normalize("NFKC", title)
    text = text.casefold()
    text = re.sub(r"[^\w\s]", " ", text, flags=re.UNICODE)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def normalize_url(url: str | None) -> str:
    if not url:
        return ""
    u = url.strip()
    u = u.split("#", 1)[0]
    if u.endswith("/") and len(u) > 8:
        u = u[:-1]
    return u


def normalize_mpn(mpn: str | None) -> str:
    """Normalize manufacturer part numbers; strip region suffixes like #UUF."""
    if not mpn:
        return ""
    text = mpn.strip().casefold()
    # Smart BD style: B7PE1PT#UUF → b7pe1pt
    if "#" in text:
        text = text.split("#", 1)[0]
    text = re.sub(r"[^a-z0-9]", "", text)
    return text


def normalize_config_part(value: str | None) -> str:
    if not value:
        return ""
    text = value.casefold()
    text = re.sub(r"[^a-z0-9]+", "", text)
    return text


def build_config_key(
    *,
    cpu: str | None = None,
    ram: str | None = None,
    storage: str | None = None,
) -> str:
    """Deterministic config key: cpu|ram|storage (empty parts omitted trailing)."""
    parts = [
        normalize_config_part(cpu),
        normalize_config_part(ram),
        normalize_config_part(storage),
    ]
    if not any(parts):
        return ""
    return "|".join(parts)


def mpn_config_identity(mpn: str | None, config_key: str | None) -> str:
    m = normalize_mpn(mpn)
    c = (config_key or "").strip().casefold()
    if not m:
        return ""
    if c:
        return f"{m}|{c}"
    return m


@dataclass
class CatalogIndex:
    by_url: dict[str, int]
    by_mpn: dict[str, list[int]]  # mpn -> product ids (may be multiple configs)
    by_mpn_config: dict[str, int]
    by_title: dict[str, int]
    products: dict[int, dict]  # id -> product dict


@dataclass
class MatchResult:
    product_id: int | None
    status: str  # matched | needs_review | none
    reason: str
    confidence: str = ""  # url | mpn | mpn_config | title | uncertain


def build_catalog_index(
    products: list[dict],
    source_links: list[dict],
) -> CatalogIndex:
    by_url: dict[str, int] = {}
    by_mpn: dict[str, list[int]] = {}
    by_mpn_config: dict[str, int] = {}
    by_title: dict[str, int] = {}
    products_by_id: dict[int, dict] = {}

    for link in source_links:
        nu = normalize_url(link.get("url"))
        if nu:
            by_url[nu] = link["product_id"]

    for p in products:
        products_by_id[p["id"]] = p
        if p.get("paused"):
            continue
        mpn = normalize_mpn(p.get("mpn"))
        cfg = (p.get("config_key") or "").strip().casefold()
        if mpn:
            by_mpn.setdefault(mpn, []).append(p["id"])
            if cfg:
                by_mpn_config[f"{mpn}|{cfg}"] = p["id"]
            else:
                by_mpn_config[mpn] = p["id"]
        title = normalize_title(p.get("name"))
        if title:
            by_title[title] = p["id"]

    return CatalogIndex(
        by_url=by_url,
        by_mpn=by_mpn,
        by_mpn_config=by_mpn_config,
        by_title=by_title,
        products=products_by_id,
    )


def match_listing(
    index: CatalogIndex,
    *,
    url: str | None,
    mpn: str | None,
    config_key: str | None,
    name: str | None,
    product_code: str | None = None,  # ignored for identity (shop-local)
) -> MatchResult:
    """Match per RULES B. Shop product_code is never an identity key."""
    del product_code  # explicit: not used for identity

    nu = normalize_url(url)
    if nu and nu in index.by_url:
        return MatchResult(
            product_id=index.by_url[nu],
            status="matched",
            reason="matched by saved source URL",
            confidence="url",
        )

    nm = normalize_mpn(mpn)
    cfg = (config_key or "").strip().casefold()

    if nm and cfg:
        key = f"{nm}|{cfg}"
        if key in index.by_mpn_config:
            return MatchResult(
                product_id=index.by_mpn_config[key],
                status="matched",
                reason="matched by MPN+config",
                confidence="mpn_config",
            )

    if nm:
        # Exact MPN with no config on listing
        if not cfg and nm in index.by_mpn_config:
            return MatchResult(
                product_id=index.by_mpn_config[nm],
                status="matched",
                reason="matched by MPN",
                confidence="mpn",
            )
        candidates = index.by_mpn.get(nm) or []
        if len(candidates) == 1:
            cand = index.products.get(candidates[0], {})
            cand_cfg = (cand.get("config_key") or "").strip().casefold()
            if cfg and cand_cfg and cfg != cand_cfg:
                return MatchResult(
                    product_id=candidates[0],
                    status="needs_review",
                    reason=(
                        f"MPN {nm} matches but config differs "
                        f"(listing={cfg}, catalog={cand_cfg})"
                    ),
                    confidence="uncertain",
                )
            return MatchResult(
                product_id=candidates[0],
                status="matched",
                reason="matched by MPN",
                confidence="mpn",
            )
        if len(candidates) > 1:
            if cfg:
                for pid in candidates:
                    cand = index.products.get(pid, {})
                    if (cand.get("config_key") or "").strip().casefold() == cfg:
                        return MatchResult(
                            product_id=pid,
                            status="matched",
                            reason="matched by MPN+config among multiples",
                            confidence="mpn_config",
                        )
            return MatchResult(
                product_id=candidates[0],
                status="needs_review",
                reason=f"MPN {nm} matches multiple catalog configs; identity uncertain",
                confidence="uncertain",
            )

    title = normalize_title(name)
    if title and title in index.by_title:
        pid = index.by_title[title]
        cand = index.products.get(pid, {})
        cand_mpn = normalize_mpn(cand.get("mpn"))
        if nm and cand_mpn and nm != cand_mpn:
            return MatchResult(
                product_id=pid,
                status="needs_review",
                reason=(
                    f"title matches but MPN differs "
                    f"(listing={nm}, catalog={cand_mpn})"
                ),
                confidence="uncertain",
            )
        return MatchResult(
            product_id=pid,
            status="matched",
            reason="matched by exact normalized title",
            confidence="title",
        )

    return MatchResult(
        product_id=None,
        status="none",
        reason="no match",
        confidence="",
    )


def new_product_dedupe_key(
    *,
    url: str | None = None,
    mpn: str | None = None,
    config_key: str | None = None,
    name: str | None = None,
    product_code: str | None = None,
) -> str:
    identity = mpn_config_identity(mpn, config_key)
    if identity:
        return f"mpn:{identity}"
    nu = normalize_url(url)
    if nu:
        return f"url:{nu}"
    title = normalize_title(name)
    if title:
        return f"title:{title}"
    # Last resort only for dedupe storage — not for catalog identity
    code = (product_code or "").strip().casefold()
    if code:
        return f"shopcode:{code}"
    return "empty:"
