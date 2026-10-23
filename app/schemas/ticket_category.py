from datetime import date
from typing import Optional

from pydantic import BaseModel, Field


class TicketCategoryCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=150)
    price: float = Field(..., ge=0)
    currency: str = "XOF"
    quota: int = Field(..., ge=1)
    sale_start: Optional[date] = None
    sale_end: Optional[date] = None


class TicketCategoryUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=150)
    price: Optional[float] = Field(None, ge=0)
    currency: Optional[str] = None
    quota: Optional[int] = Field(None, ge=1)
    sale_start: Optional[date] = None
    sale_end: Optional[date] = None


class TicketCategory(TicketCategoryCreate):
    id: int

    class Config:
        from_attributes = True