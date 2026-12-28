from pydantic import BaseModel, Field


class PaymentCreateRequest(BaseModel):
    order_id: int
    success_url: str = Field(..., description="Page du front où SasPay renvoie le client après un paiement réussi.")
    cancel_url: str | None = Field(
        None,
        description="Accepté pour compatibilité mais inutilisé : SasPay ne renvoie pas le client après un échec.",
    )


class PaymentStatusRead(BaseModel):
    reference: str = Field(..., description="Référence du paiement, à garder pour suivre son statut.")
    status: str = Field(..., description="pending, processing, completed, failed, cancelled ou refunded.")
    amount: float
    currency: str
    order_id: int
    order_status: str
    checkout_url: str | None = Field(None, description="Page de paiement SasPay ; présent seulement à la création.")
