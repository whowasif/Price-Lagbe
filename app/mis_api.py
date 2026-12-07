"""Client for the website's Store API (missolution.com.bd /api/store/*).

Every write goes through here, and only after the user approves it.
"""

from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass
from typing import Any

import httpx

logger = logging.getLogger(__name__)

TOKEN_ENV = "STORE_API_TOKEN"
REQUIRED_API_VERSION = 3  # website Store API with product links, photo lists and availability status


class MisApiError(Exception):
    def __init__(self, message: str, status: int | None = None, data: dict | None = None):
        super().__init__(message)
        self.status = status
        self.data = data or {}


def friendly_error(exc: Exception) -> str:
    text = str(exc)
    status = getattr(exc, "status", None)
    if isinstance(exc, httpx.ConnectError) or "connection refused" in text.lower():
        return "Could not reach the website."
    if isinstance(exc, httpx.TimeoutException):
        return "The website took too long to answer."
    if status == 401:
        return "The website refused the access key. Check it in Setup → Website."
    if status == 503:
        return "The website's Store API is switched off (PRICE_LAGBE_API_KEY missing on the server)."
    if status and status >= 500:
        return f"The website had an error ({text})."
    return text or exc.__class__.__name__


@dataclass
class MisApi:
    base_url: str
    token: str = ""
    client: httpx.Client | None = None
    timeout: float = 60.0
    sleep: Any = time.sleep

    @classmethod
    def from_settings(cls, website: dict[str, Any], client: httpx.Client | None = None) -> "MisApi":
        from app.paths import read_saved_key

        token = (os.environ.get(website.get("token_env") or TOKEN_ENV, "") or read_saved_key()).strip()
        return cls(base_url=(website.get("base_url") or "").rstrip("/"), token=token, client=client)

    def _http(self) -> httpx.Client:
        if self.client is None:
            self.client = httpx.Client(timeout=self.timeout)
        return self.client

    def close(self) -> None:
        if self.client is not None:
            self.client.close()
            self.client = None

    def _request(self, method: str, path: str, *, auth: bool = True, **kwargs) -> dict:
        if not self.base_url:
            raise MisApiError("The website address is not set (Setup → Website).")
        headers = kwargs.pop("headers", {})
        if auth:
            if not self.token.strip():
                raise MisApiError("No access key is saved. Paste it in Setup → Website and click “Save and test connection”.")
            headers["Authorization"] = f"Bearer {self.token}"
        started = time.monotonic()
        what = _describe(kwargs)
        for attempt in (1, 2):
            try:
                resp = self._http().request(method, self.base_url + path, headers=headers, **kwargs)
                break
            except (httpx.RemoteProtocolError, httpx.ConnectError) as exc:
                # The website dropped the connection or could not be reached: try once more.
                # Safe for every call: links and updates give the same result twice, and the website
                # refuses a second copy of a new product.
                logger.warning("website %s %s%s -> %s: %s (%.0f ms)%s", method, path, what,
                               exc.__class__.__name__, exc, (time.monotonic() - started) * 1000,
                               " - trying again in 3 s" if attempt == 1 else "")
                if attempt == 2:
                    raise
                self.sleep(3)
                started = time.monotonic()
            except Exception as exc:
                logger.warning("website %s %s%s -> %s: %s (%.0f ms)", method, path, what,
                               exc.__class__.__name__, exc, (time.monotonic() - started) * 1000)
                raise
        ms = (time.monotonic() - started) * 1000
        try:
            data = resp.json()
        except ValueError:
            data = {}
        if resp.status_code >= 400 or (isinstance(data, dict) and data.get("success") is False):
            message = (data.get("error") if isinstance(data, dict) else "") or f"HTTP {resp.status_code}"
            logger.warning("website %s %s%s -> %s %r (%.0f ms) body=%r", method, path, what, resp.status_code,
                           message, ms, resp.text[:300])
            raise MisApiError(message, resp.status_code, data if isinstance(data, dict) else {})
        logger.debug("website %s %s%s -> %s (%.0f ms) %s", method, path, what, resp.status_code, ms, _result(data))
        return data if isinstance(data, dict) else {"data": data}

    # ---- read -----------------------------------------------------------
    def categories(self) -> list[dict]:
        data = self._request("GET", "/api/categories", auth=False)
        return list(data.get("categories") or data.get("items") or [])

    def products(self, category_ids: list[int] | None = None, *, full: bool = False) -> list[dict]:
        out: list[dict] = []
        offset = 0
        while True:
            params: dict[str, Any] = {"limit": 2000, "offset": offset}
            if category_ids:
                params["category_ids"] = ",".join(str(i) for i in category_ids)
            if full:
                params["full"] = "1"
            data = self._request("GET", "/api/store/products", params=params)
            if int(data.get("api_version") or 1) < REQUIRED_API_VERSION:
                logger.warning("website Store API version %s is older than required %s — refusing to run",
                               data.get("api_version") or 1, REQUIRED_API_VERSION)
                raise MisApiError(
                    "Your website's Store API is too old for this Price Lagbe (it doesn't know product "
                    "availability: upcoming, pre-order, contact for price). Deploy the website update first."
                )
            batch = data.get("products") or []
            out.extend(batch)
            if len(batch) < 2000:
                return out
            offset += len(batch)

    # ---- write (approved changes only) ---------------------------------
    def set_price(self, product_id: int, price: int) -> dict:
        return self._request("PUT", f"/api/store/products/{product_id}/price", json={"price": price})

    def set_stock(self, product_id: int, in_stock: bool) -> dict:
        return self._request("PUT", f"/api/store/products/{product_id}/stock", json={"in_stock": in_stock})

    def set_status(self, product_id: int, status: str) -> dict:
        """in_stock, out_of_stock, upcoming, pre_order or contact_for_price."""
        return self._request("PUT", f"/api/store/products/{product_id}/stock", json={"status": status})

    def link(self, product_id: int, shop: str, code: str, url: str = "") -> dict:
        return self._request(
            "POST", f"/api/store/products/{product_id}/link", json={"shop": shop, "code": code, "url": url}
        )

    def update_content(self, product_id: int, body: dict) -> dict:
        return self._request("PUT", f"/api/store/products/{product_id}", json=body)

    def create_product(self, body: dict) -> dict:
        return self._request("POST", "/api/store/products", json=body)


def _describe(kwargs: dict) -> str:
    """Short request description for the log, without photo data."""
    parts = []
    params = kwargs.get("params")
    if params:
        parts.append(" ?" + "&".join(f"{k}={v}" for k, v in params.items()))
    body = kwargs.get("json")
    if isinstance(body, dict):
        safe = {}
        for k, v in body.items():
            if k == "images":
                safe[k] = f"<{len(v)} photos, {sum(len(i.get('base64', '')) for i in v) * 3 // 4 // 1024} KB>"
            elif k == "specs":
                safe[k] = f"<{len(v or {})} specs>"
            elif isinstance(v, str) and len(v) > 120:
                safe[k] = v[:120] + "…"
            else:
                safe[k] = v
        parts.append(" " + repr(safe))
    return "".join(parts)


def _result(data) -> str:
    if not isinstance(data, dict):
        return ""
    if "products" in data:
        return f"products={len(data.get('products') or [])} api_version={data.get('api_version')}"
    if "categories" in data:
        return f"categories={len(data.get('categories') or [])}"
    keep = {k: v for k, v in data.items() if k != "success"}
    return repr(keep)[:300]
