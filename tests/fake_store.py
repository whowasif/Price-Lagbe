"""Minimal in-process fake store API for tests."""

from __future__ import annotations

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

fake_store_app = FastAPI()
_PRODUCTS: dict[str, dict] = {}
_FORCE_ERROR = False


class PriceBody(BaseModel):
    price: float | int | str


class StockBody(BaseModel):
    in_stock: bool


class ContentBody(BaseModel):
    name: str = ""
    image: str = ""
    specs: str = ""
    source_url: str = ""


class CreateBody(BaseModel):
    name: str
    price: float | int | str
    sku: str = ""
    mpn: str = ""
    image: str = ""
    category: str = ""
    source_url: str = ""
    specs: str = ""


def reset_fake_store() -> None:
    global _FORCE_ERROR
    _PRODUCTS.clear()
    _FORCE_ERROR = False


def force_store_error(on: bool = True) -> None:
    global _FORCE_ERROR
    _FORCE_ERROR = on


@fake_store_app.get("/products")
def list_products():
    return {"products": list(_PRODUCTS.values())}


@fake_store_app.put("/products/{external_id}/price")
def update_price(external_id: str, body: PriceBody):
    if _FORCE_ERROR:
        raise HTTPException(status_code=500, detail="forced store error")
    if external_id not in _PRODUCTS:
        _PRODUCTS[external_id] = {
            "id": external_id,
            "sku": external_id,
            "name": "",
            "price": body.price,
            "in_stock": True,
        }
    else:
        _PRODUCTS[external_id]["price"] = body.price
    return {"ok": True, "id": external_id, "price": body.price}


@fake_store_app.put("/products/{external_id}/stock")
def update_stock(external_id: str, body: StockBody):
    if _FORCE_ERROR:
        raise HTTPException(status_code=500, detail="forced store error")
    if external_id not in _PRODUCTS:
        _PRODUCTS[external_id] = {"id": external_id, "in_stock": body.in_stock}
    else:
        _PRODUCTS[external_id]["in_stock"] = body.in_stock
    return {"ok": True, "id": external_id, "in_stock": body.in_stock}


@fake_store_app.put("/products/{external_id}")
def update_content(external_id: str, body: ContentBody):
    if _FORCE_ERROR:
        raise HTTPException(status_code=500, detail="forced store error")
    row = _PRODUCTS.setdefault(external_id, {"id": external_id})
    row.update(body.model_dump())
    return row


@fake_store_app.post("/products")
def create_product(body: CreateBody):
    if _FORCE_ERROR:
        raise HTTPException(status_code=500, detail="forced store error")
    ext = f"new-{len(_PRODUCTS) + 1}"
    _PRODUCTS[ext] = {
        "id": ext,
        "sku": body.sku,
        "mpn": body.mpn,
        "name": body.name,
        "price": body.price,
        "image": body.image,
        "category": body.category,
        "source_url": body.source_url,
        "specs": body.specs,
        "in_stock": True,
    }
    return _PRODUCTS[ext]
