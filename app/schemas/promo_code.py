from datetime import date, datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, EmailStr, Field, field_validator


def _normalize(code: str | None) -> str | None:
    code = (code or "").strip().upper()
    if not code:
        return None
    if not 6 <= len(code) <= 40 or not all(c.isascii() and (c.isalnum() or c == "-") for c in code):
        raise ValueError("Le code doit avoir 6 à 40 caractères : lettres sans accent, chiffres ou tirets")
    return code


class PromoCodeCreate(BaseModel):
    code: Annotated[str | None, AfterValidator(_normalize)] = Field(None, description="Vide : généré automatiquement.")
    label: str | None = Field(None, max_length=150)
    ticket_category_id: int
    max_uses: int = Field(..., ge=1, le=10000)
    speakers_only: bool = True
    expires_on: date | None = None


class PromoCodeUpdate(BaseModel):
    label: str | None = Field(None, max_length=150)
    max_uses: int | None = Field(None, ge=1, le=10000)
    speakers_only: bool | None = None
    is_active: bool | None = None
    expires_on: date | None = None


class PromoCodeRead(BaseModel):
    id: int
    code: str
    label: str | None
    ticket_category_id: int
    category_name: str
    max_uses: int
    uses: int
    speakers_only: bool
    is_active: bool
    expires_on: date | None
    created_at: datetime


class InvitationRequest(BaseModel):
    code: str = Field(..., min_length=1, max_length=60)
    customer_name: str = Field(..., max_length=255)
    customer_email: EmailStr
    customer_phone: str = Field("", max_length=32)

    @field_validator("customer_name")
    @classmethod
    def _name_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Nom obligatoire")
        return value
