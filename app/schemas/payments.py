from pydantic import BaseModel, Field, model_validator


class PaymentCreateRequest(BaseModel):
    order_id: int
    success_url: str = Field(..., description="Page du front où GeniusPay renvoie le client après un paiement réussi.")
    cancel_url: str | None = Field(
        None,
        description="Page du front où GeniusPay renvoie le client après un abandon ou un échec.",
    )
    error_url: str | None = Field(None, description="Ancien nom de cancel_url, encore accepté.")

    @model_validator(mode="after")
    def _cancel_url_required(self):
        if not self.cancel_url:
            self.cancel_url = self.error_url
        if not self.cancel_url:
            raise ValueError("cancel_url est obligatoire")
        return self


class PaymentStatusRead(BaseModel):
    reference: str = Field(..., description="Référence du paiement, à garder pour suivre son statut.")
    status: str = Field(..., description="pending, processing, completed, failed, cancelled ou refunded.")
    amount: float
    currency: str
    order_id: int
    order_status: str
    checkout_url: str | None = Field(None, description="Page de paiement GeniusPay ; présent seulement à la création.")
