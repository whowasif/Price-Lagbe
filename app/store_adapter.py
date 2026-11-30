"""Generic store HTTP adapter driven by settings (disabled by default)."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any

import httpx

from app.config import getenv_token
from app.money import Money

logger = logging.getLogger(__name__)


@dataclass
class StoreResult:
    ok: bool
    status_code: int | None
    message: str
    data: Any = None


def _auth_headers(cfg: dict[str, Any]) -> dict[str, str]:
    auth = (cfg.get("auth_type") or "none").lower()
    if auth == "none":
        return {}
    token = getenv_token(cfg.get("token_env") or "STORE_API_TOKEN")
    if auth == "bearer":
        return {"Authorization": f"Bearer {token}"}
    if auth == "custom_header":
        name = cfg.get("header_name") or "X-Api-Key"
        return {name: token}
    return {}


def _resolve_path(template: str, values: dict[str, Any]) -> str:
    out = template
    for key, val in values.items():
        out = out.replace("{" + key + "}", str(val if val is not None else ""))
    return out


def _dig(data: Any, path: str) -> Any:
    if not path:
        return data
    cur = data
    for part in path.split("."):
        if cur is None:
            return None
        if isinstance(cur, dict):
            cur = cur.get(part)
        elif isinstance(cur, list) and part.isdigit():
            cur = cur[int(part)]
        else:
            return None
    return cur


def _price_major_literal(price_minor: int) -> str:
    sign = "-" if price_minor < 0 else ""
    whole, frac = divmod(abs(price_minor), 100)
    return f"{sign}{whole}.{frac:02d}"


def render_body(template: str, values: dict[str, Any], price_minor: int | None = None) -> dict | list | str:
    if not template or not template.strip():
        return {}
    text = template
    if price_minor is not None:
        text = text.replace("{price}", _price_major_literal(price_minor))
    # Booleans as JSON literals
    if "in_stock" in values:
        text = text.replace("{in_stock}", "true" if values["in_stock"] else "false")
    for key, val in list(values.items()):
        if key in ("price", "in_stock"):
            continue
        quoted = '"{' + key + '}"'
        if quoted in text:
            text = text.replace(quoted, json.dumps("" if val is None else str(val)))
        placeholder = "{" + key + "}"
        if placeholder in text:
            if isinstance(val, bool):
                text = text.replace(placeholder, "true" if val else "false")
            elif isinstance(val, int) and not isinstance(val, bool):
                text = text.replace(placeholder, str(val))
            elif val is None:
                text = text.replace(placeholder, "null")
            else:
                escaped = json.dumps("" if val is None else str(val))[1:-1]
                text = text.replace(placeholder, escaped)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


class StoreAdapter:
    def __init__(self, cfg: dict[str, Any], client: httpx.Client | None = None):
        self.cfg = cfg
        self._client = client
        self._owns_client = client is None

    def _get_client(self) -> httpx.Client:
        if self._client is None:
            base = (self.cfg.get("base_url") or "").rstrip("/")
            self._client = httpx.Client(
                base_url=base,
                headers={"User-Agent": "PriceLagbe-StoreAdapter/1.0", **_auth_headers(self.cfg)},
                timeout=30.0,
                follow_redirects=True,
            )
        return self._client

    def close(self) -> None:
        if self._owns_client and self._client is not None:
            self._client.close()
            self._client = None

    @property
    def enabled(self) -> bool:
        return bool(self.cfg.get("enabled"))

    def _request(self, method: str, path: str, body: Any) -> StoreResult:
        client = self._get_client()
        try:
            kwargs: dict[str, Any] = {}
            if isinstance(body, (dict, list)):
                kwargs["json"] = body
            elif body is not None:
                kwargs["content"] = str(body)
                kwargs["headers"] = {"Content-Type": "application/json"}
            resp = client.request(method, path, **kwargs)
            data = None
            try:
                data = resp.json()
            except Exception:  # noqa: BLE001
                pass
            return StoreResult(
                ok=resp.is_success,
                status_code=resp.status_code,
                message=resp.text[:500] or (resp.reason_phrase or ""),
                data=data,
            )
        except Exception as exc:  # noqa: BLE001
            return StoreResult(ok=False, status_code=None, message=str(exc))

    def test_connection(self) -> StoreResult:
        return self.list_products()

    def list_products(self) -> StoreResult:
        method = (self.cfg.get("list_method") or "GET").upper()
        path = self.cfg.get("list_path") or "/products"
        client = self._get_client()
        try:
            resp = client.request(method, path)
            preview = resp.text[:500]
            data = None
            try:
                data = resp.json()
                arr = _dig(data, self.cfg.get("list_json_path") or "")
                if isinstance(arr, list):
                    preview = f"{len(arr)} products; sample={json.dumps(arr[:2])[:400]}"
            except Exception:  # noqa: BLE001
                pass
            return StoreResult(
                ok=resp.is_success,
                status_code=resp.status_code,
                message=preview,
                data=data,
            )
        except Exception as exc:  # noqa: BLE001
            return StoreResult(ok=False, status_code=None, message=str(exc))

    def update_price(
        self,
        *,
        external_id: str,
        price_minor: int,
        currency: str = "BDT",
        product_code: str = "",
        name: str = "",
    ) -> StoreResult:
        method = (self.cfg.get("update_method") or "PUT").upper()
        path = _resolve_path(
            self.cfg.get("update_path") or "/products/{external_id}/price",
            {"external_id": external_id, "product_code": product_code},
        )
        values = {
            "external_id": external_id,
            "price_minor": price_minor,
            "currency": currency,
            "product_code": product_code,
            "name": name,
        }
        body = render_body(
            self.cfg.get("update_body") or '{"price": {price}}',
            values,
            price_minor=price_minor,
        )
        return self._request(method, path, body)

    def update_stock(self, *, external_id: str, in_stock: bool) -> StoreResult:
        method = (self.cfg.get("stock_method") or "PUT").upper()
        path = _resolve_path(
            self.cfg.get("stock_path") or "/products/{external_id}/stock",
            {"external_id": external_id},
        )
        body = render_body(
            self.cfg.get("stock_body") or '{"in_stock": {in_stock}}',
            {"external_id": external_id, "in_stock": in_stock},
        )
        return self._request(method, path, body)

    def update_content(
        self,
        *,
        external_id: str,
        name: str = "",
        image: str = "",
        specs: str = "",
        source_url: str = "",
    ) -> StoreResult:
        method = (self.cfg.get("content_method") or "PUT").upper()
        path = _resolve_path(
            self.cfg.get("content_path") or "/products/{external_id}",
            {"external_id": external_id},
        )
        body = render_body(
            self.cfg.get("content_body")
            or '{"name": "{name}", "image": "{image}", "specs": "{specs}", "source_url": "{source_url}"}',
            {
                "external_id": external_id,
                "name": name,
                "image": image,
                "specs": specs,
                "source_url": source_url,
            },
        )
        return self._request(method, path, body)

    def create_product(
        self,
        *,
        name: str,
        price_minor: int,
        product_code: str,
        image: str = "",
        category: str = "",
        source_url: str = "",
        currency: str = "BDT",
        mpn: str = "",
        specs: str = "",
    ) -> StoreResult:
        method = (self.cfg.get("create_method") or "POST").upper()
        path = self.cfg.get("create_path") or "/products"
        values = {
            "name": name,
            "price_minor": price_minor,
            "product_code": product_code,
            "image": image,
            "category": category,
            "source_url": source_url,
            "currency": currency,
            "mpn": mpn,
            "specs": specs,
        }
        body = render_body(
            self.cfg.get("create_body")
            or (
                '{"name": "{name}", "price": {price}, "sku": "{product_code}", '
                '"mpn": "{mpn}", "image": "{image}", "category": "{category}", '
                '"source_url": "{source_url}", "specs": "{specs}"}'
            ),
            values,
            price_minor=price_minor,
        )
        result = self._request(method, path, body)
        external_id = None
        if isinstance(result.data, dict):
            map_ext = self.cfg.get("map_external_id") or "id"
            ext = result.data.get(map_ext)
            if ext is not None:
                external_id = str(ext)
        result.data = {"external_id": external_id, "raw": result.data}
        return result


def format_money_label(minor: int | None, currency: str = "BDT") -> str:
    if minor is None:
        return "—"
    return f"{Money(minor, currency).format_major()} {currency}"
