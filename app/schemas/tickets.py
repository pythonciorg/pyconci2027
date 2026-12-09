from datetime import date, datetime
from pydantic import BaseModel, Field, EmailStr


class TicketCategoryRead(BaseModel):
    id: int
    name: str
    price: float
    currency: str
    quota: int
    sale_start: date | None
    sale_end: date | None
    remaining_quota: int
    sold: int
    model_config = {"from_attributes": True}


class OrderCreate(BaseModel):
    ticket_category_id: int
    quantity: int = Field(..., gt=0)
    customer_name: str = Field(..., max_length=255)
    customer_email: EmailStr
    customer_phone: str = Field(..., max_length=32)
    user_id: int | None = None


class OrderRead(BaseModel):
    id: int
    user_id: int | None
    ticket_category_id: int
    quantity: int
    total_amount: float
    status: str
    payment_reference: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


class MyTicketRead(BaseModel):
    id: int
    qr_code: str = Field(..., description="Contenu du QR code, à afficher ou à transformer en image QR.")
    status: str = Field(..., description="valide, utilisé ou annulé.")
    issued_at: datetime


class MyOrderRead(BaseModel):
    id: int
    ticket_category_id: int
    category_name: str
    quantity: int
    total_amount: float
    currency: str
    status: str = Field(..., description="en_attente, payé, échoué ou annulé.")
    payment_reference: str | None
    created_at: datetime
    tickets: list[MyTicketRead] = Field(..., description="Vide tant que la commande n'est pas payée.")


class PaymentCreateResponse(BaseModel):
    checkout_url: str
    payment_reference: str


class TicketVerifyResponse(BaseModel):
    ticket_id: int
    status: str
    order_id: int
    valid: bool
    message: str
    # Pour que le staff vérifie à l'entrée que le billet est bien celui de la personne.
    customer_name: str | None = None
    category_name: str | None = None
    note: str | None = None
