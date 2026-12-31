from datetime import datetime
from typing import Generic, TypeVar

from pydantic import BaseModel, EmailStr

from app.models.ticket import TicketStatus
from app.models.user import UserRole

T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    """Une page de résultats : les éléments demandés et le nombre total correspondant au filtre."""

    items: list[T]
    total: int


class AdminUserRead(BaseModel):
    id: int
    email: EmailStr
    full_name: str | None
    role: UserRole
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class AdminUserUpdate(BaseModel):
    role: UserRole | None = None
    is_active: bool | None = None


class AdminOrderRead(BaseModel):
    id: int
    customer_name: str
    customer_email: str
    customer_phone: str
    ticket_category_id: int
    category_name: str
    quantity: int
    total_amount: float
    status: str
    payment_reference: str | None
    payment_status: str | None
    payment_method: str | None
    promo_code: str | None = None
    tickets_count: int
    created_at: datetime


class AdminTicketRead(BaseModel):
    id: int
    qr_code: str
    status: str
    issued_at: datetime
    note: str | None
    order_id: int
    customer_name: str
    customer_email: str
    category_name: str


class AdminTicketUpdate(BaseModel):
    status: TicketStatus
    note: str | None = None
