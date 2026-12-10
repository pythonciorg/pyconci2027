"""Client de l'API GeniusPay v2 (https://docs.geniuspay.ci).

Une seule URL pour la sandbox et la production : c'est la clé secrète qui choisit
l'environnement (sk_sandbox_... ou sk_live_...).
"""
import hashlib
import hmac
import time
from typing import Any

import httpx

from app.core.config import get_settings

BASE_URL = "https://api.geniuspay.ci/v2"
# Écart maximal accepté entre l'horodatage d'un webhook et l'heure du serveur.
WEBHOOK_TOLERANCE_SECONDS = 300


class GeniusPayClientError(Exception):
    pass


def compute_webhook_signature(secret: str, timestamp: str, raw_body: bytes) -> str:
    """HMAC-SHA256 en hexadécimal de "<timestamp>.<corps brut>"."""
    message = timestamp.encode("utf-8") + b"." + raw_body
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


def verify_webhook_signature(
    secret: str,
    raw_body: bytes,
    signature_header: str | None,
    timestamp_header: str | None = None,
    now: float | None = None,
) -> bool:
    """Vérifie l'en-tête X-GeniusPay-Signature, de la forme "t=<timestamp>,v1=<hex>".

    Le corps doit être celui reçu tel quel, avant tout décodage JSON.
    """
    if not secret or not signature_header:
        return False
    parts: dict[str, str] = {}
    for item in signature_header.split(","):
        key, sep, value = item.strip().partition("=")
        if sep:
            parts[key] = value
    timestamp, received = parts.get("t"), parts.get("v1")
    if not timestamp or not received:
        return False
    if timestamp_header is not None and timestamp_header != timestamp:
        return False
    try:
        age = abs((now if now is not None else time.time()) - int(timestamp))
    except ValueError:
        return False
    if age > WEBHOOK_TOLERANCE_SECONDS:
        return False
    expected = compute_webhook_signature(secret, timestamp, raw_body)
    return hmac.compare_digest(expected, received)


class GeniusPayClient:
    def __init__(self, api_secret: str, base_url: str = BASE_URL):
        self.base_url = base_url
        self.headers = {
            "Authorization": f"Bearer {api_secret}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    async def initiate_payment(
        self,
        *,
        reference: str,
        amount: int,
        currency: str,
        country_code: str,
        idempotency_key: str,
        success_url: str,
        cancel_url: str,
        customer_email: str | None = None,
        customer_phone: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Crée un paiement en mode « checkout hébergé » : la réponse contient checkout_url."""
        payload: dict[str, Any] = {
            "reference": reference,
            "amount": amount,
            "currency": currency,
            "country_code": country_code,
            "idempotency_key": idempotency_key,
            "success_url": success_url,
            "cancel_url": cancel_url,
            "metadata": metadata or {},
        }
        if customer_email:
            payload["customer_email"] = customer_email
        if customer_phone:
            payload["customer_phone"] = customer_phone
        return await self._request("POST", "/payments/initiate", json=payload)

    async def get_payment(self, reference: str) -> dict[str, Any]:
        """Accepte notre référence, le transaction_id ou la public_reference GeniusPay."""
        return await self._request("GET", f"/payments/{reference}")

    async def _request(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.request(method, f"{self.base_url}{path}", headers=self.headers, **kwargs)
        except httpx.HTTPError as exc:
            raise GeniusPayClientError(f"GeniusPay injoignable : {exc}") from exc
        if response.status_code not in (200, 201):
            try:
                detail: Any = response.json()
            except ValueError:
                detail = response.text
            raise GeniusPayClientError(f"GeniusPay a répondu {response.status_code} : {detail}")
        return response.json()


def get_geniuspay_client():
    settings = get_settings()
    if settings.geniuspay_simulation:
        # Garde-fou : la simulation laisse « payer » sans argent, jamais avec une clé réelle.
        if settings.geniuspay_api_secret.startswith("sk_live_"):
            raise GeniusPayClientError("GENIUSPAY_SIMULATION est interdit avec une clé sk_live_")
        from app.services.geniuspay_simulator import SimulatedGeniusPayClient

        return SimulatedGeniusPayClient()
    return GeniusPayClient(api_secret=settings.geniuspay_api_secret)
