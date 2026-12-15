"""
Data models shared by the scrapers, the vegan matcher and the exporters.
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class DiscountItem(BaseModel):
    """One weekly offer from a supermarket, normalised across stores."""

    store: str = Field(..., description="Display name of the store, e.g. 'Lidl'")
    product_name: str = Field(..., description="Product name as shown by the store")
    brand: Optional[str] = Field(None, description="Brand, if the store provides or implies one")
    description: Optional[str] = Field(
        None, description="Short store text (variety, pack size). Used for matching."
    )
    category: Optional[str] = Field(None, description="Store category, e.g. 'Obst & Gemüse'")

    price: float = Field(..., description="Offer price in EUR")
    original_price: Optional[float] = Field(None, description="Regular / crossed-out price in EUR")
    discount_percent: Optional[int] = Field(None, description="Discount in percent (0-100)")
    loyalty_price: Optional[float] = Field(None, description="Price with loyalty card / app")
    loyalty_label: Optional[str] = Field(None, description="e.g. 'Lidl Plus', '+0,10 € REWE Bonus'")
    pack_size: Optional[str] = Field(None, description="e.g. 'je 500-g-Packg.'")
    unit_price: Optional[str] = Field(None, description="e.g. '1 kg = 5.98 €'")

    valid_from: Optional[str] = Field(None, description="ISO date the offer starts")
    valid_to: Optional[str] = Field(None, description="ISO date the offer ends")
    product_url: Optional[str] = None
    image_url: Optional[str] = None

    # Filled in by vegan_matcher
    tier: Optional[str] = Field(None, description="'vegan' | 'veggie' | 'produce'")
    matched_vegan_tag: str = Field("", description="Why it matched, e.g. 'brand:oatly'")

    def to_dict(self) -> dict:
        return self.model_dump(exclude_none=True)

    @property
    def savings(self) -> Optional[float]:
        if self.original_price and self.original_price > self.price:
            return round(self.original_price - self.price, 2)
        return None

    def finalize_discount(self) -> None:
        """Drop nonsense original prices and derive discount_percent when missing."""
        if self.original_price is not None and self.original_price <= self.price:
            self.original_price = None
        if self.discount_percent is not None and not (0 < self.discount_percent < 100):
            self.discount_percent = None
        if self.discount_percent is None and self.original_price:
            self.discount_percent = round(100 * (1 - self.price / self.original_price))
            if self.discount_percent <= 0:
                self.discount_percent = None


class StoreResult(BaseModel):
    """Outcome of one scraper run, exported so the PWA can show store status."""

    store_id: str
    store: str
    status: str = "ok"  # ok | empty | blocked | error
    message: Optional[str] = None
    location: Optional[str] = Field(None, description="Branch the offers belong to, if localised")
    offers_scanned: int = 0
    deals_found: int = 0
    items: list[DiscountItem] = Field(default_factory=list, exclude=True)
    fetched_at: datetime = Field(default_factory=datetime.now)
