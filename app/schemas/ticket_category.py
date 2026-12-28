from datetime import date
from typing import Annotated, Optional

from pydantic import AfterValidator, BaseModel, Field

# SasPay refuse les paiements d'un montant inférieur.
MIN_PAID_PRICE = 200


def _check_price(price: float) -> float:
    if 0 < price < MIN_PAID_PRICE:
        raise ValueError(f"Le prix minimum d'un billet payant est de {MIN_PAID_PRICE} XOF")
    return price


Price = Annotated[float, Field(ge=0), AfterValidator(_check_price)]


class TicketCategoryCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=150)
    price: Price
    currency: str = "XOF"
    quota: int = Field(..., ge=1)
    sale_start: Optional[date] = None
    sale_end: Optional[date] = None


class TicketCategoryUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=150)
    price: Optional[Price] = None
    currency: Optional[str] = None
    quota: Optional[int] = Field(None, ge=1)
    sale_start: Optional[date] = None
    sale_end: Optional[date] = None


class TicketCategory(TicketCategoryCreate):
    id: int
    # Sans minimum en lecture : une ancienne catégorie moins chère doit rester lisible.
    price: float

    class Config:
        from_attributes = True