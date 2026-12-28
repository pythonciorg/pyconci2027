"""Client de l'API SasPay (https://docs.saspay.me), checkout hébergé.

Attention : c'est l'URL appelée qui choisit entre la sandbox et la production, PAS le
préfixe de la clé. Une clé sk_test_ envoyée à api.saspay.me y traite de l'argent réel.
L'URL vient donc de SASPAY_ENVIRONMENT, et une clé du mauvais type est refusée.
"""
import hashlib
import hmac
import time
from datetime import datetime
from decimal import Decimal
from typing import Any

import httpx

from app.core.config import get_settings

BASE_URLS = {
    "sandbox": "https://sandbox-api.saspay.me/api/v1",
    "live": "https://api.saspay.me/api/v1",
}
KEY_PREFIXES = {"sandbox": "sk_test_", "live": "sk_live_"}
# Écart maximal accepté entre l'horodatage d'un webhook et l'heure du serveur.
WEBHOOK_TOLERANCE_SECONDS = 300


class SasPayClientError(Exception):
    pass


def compute_webhook_signature(secret: str, timestamp: str, raw_body: bytes) -> str:
    """HMAC-SHA256 en hexadécimal de "<timestamp>.<corps brut>"."""
    message = timestamp.encode("utf-8") + b"." + raw_body
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


def verify_webhook_signature(
    secret: str,
    raw_body: bytes,
    signature: str | None,
    timestamp: str | None,
    now: float | None = None,
) -> bool:
    """Vérifie X-Webhook-Signature et X-Webhook-Timestamp.

    Le corps doit être celui reçu tel quel, avant tout décodage JSON.
    """
    if not secret or not signature or not timestamp:
        return False
    try:
        age = abs((now if now is not None else time.time()) - int(timestamp))
    except ValueError:
        return False
    if age > WEBHOOK_TOLERANCE_SECONDS:
        return False
    expected = compute_webhook_signature(secret, timestamp, raw_body)
    # Comparaison en octets : compare_digest refuse les chaînes non ASCII.
    return hmac.compare_digest(expected.encode("utf-8"), signature.encode("utf-8"))


class SasPayClient:
    def __init__(self, api_key: str, base_url: str):
        self.base_url = base_url
        self.headers = {
            "Authorization": f"Bearer {api_key}",
            "Accept": "application/json",
        }

    async def create_checkout_session(
        self,
        *,
        amount: Decimal,
        currency: str,
        country: str,
        description: str,
        customer_email: str,
        customer_name: str,
        customer_phone: str,
        return_url: str,
        expires_at: datetime,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Crée une page de paiement hébergée : la réponse contient id et checkout_url.

        Cette route n'accepte pas d'Idempotency-Key. Un doublon est sans conséquence : une
        session ne débite rien tant que le client n'a pas payé.
        """
        return await self._request(
            "POST",
            "/checkout-sessions/",
            json={
                # SasPay attend une chaîne décimale, jamais un flottant.
                "amount": f"{amount:.2f}",
                "currency": currency,
                "country": country,
                "description": description,
                "customer_email": customer_email,
                "customer_name": customer_name,
                "customer_phone": customer_phone,
                "return_url": return_url,
                # Le client doit payer le prix affiché. Ne suffit pas : constaté en sandbox, SasPay
                # garde ce champ mais applique le réglage du compte (Paramètres > Frais).
                "fee_charge_mode": "DEDUCTED",
                "expires_at": expires_at.isoformat(),
                "metadata": metadata or {},
            },
        )

    async def get_checkout_status(self, session_id: str) -> dict[str, Any]:
        """status, transaction_id et transaction_status, revérifiés par SasPay à chaque appel."""
        return await self._request("GET", f"/checkout-sessions/{session_id}/status/")

    async def cancel_checkout_session(self, session_id: str) -> dict[str, Any]:
        """Ferme une session encore PENDING (sinon SasPay répond 409)."""
        return await self._request("POST", f"/checkout-sessions/{session_id}/cancel/", json={})

    async def verify_payment(self, transaction_id: str) -> dict[str, Any]:
        """Détail d'une transaction, dont client_fee, net_amount et checkout_session."""
        return await self._request("GET", f"/payments/{transaction_id}/verify/")

    async def find_session_id(self, transaction_id: str) -> str | None:
        """Retrouve la session d'une transaction : les webhooks ne donnent que cette dernière."""
        return (await self.verify_payment(transaction_id)).get("checkout_session")

    async def _request(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.request(method, f"{self.base_url}{path}", headers=self.headers, **kwargs)
        except httpx.HTTPError as exc:
            raise SasPayClientError(f"SasPay injoignable : {exc!r}") from exc
        try:
            body: Any = response.json()
        except ValueError:
            body = None
        if not response.is_success:
            raise SasPayClientError(f"SasPay a répondu {response.status_code} : {body or response.text[:500]}")
        # Enveloppe documentée : {"success": true, "data": {...}, "code": 200}.
        if isinstance(body, dict) and "success" in body:
            body = body.get("data") if body["success"] else None
        if not isinstance(body, dict):
            raise SasPayClientError(f"Réponse SasPay inattendue : {response.text[:500]}")
        return body


def get_saspay_client():
    settings = get_settings()
    environment, api_key = settings.saspay_environment, settings.saspay_api_key
    if settings.saspay_simulation:
        # Garde-fou : la simulation laisse « payer » sans argent, jamais en production.
        if environment == "live" or api_key.startswith("sk_live_"):
            raise SasPayClientError("SASPAY_SIMULATION est interdit en production")
        from app.services.saspay_simulator import SimulatedSasPayClient

        return SimulatedSasPayClient()
    if not api_key.startswith(KEY_PREFIXES[environment]):
        raise SasPayClientError(
            f"SASPAY_API_KEY absente ou du mauvais type : SASPAY_ENVIRONMENT={environment} "
            f"attend une clé {KEY_PREFIXES[environment]}..."
        )
    return SasPayClient(api_key=api_key, base_url=BASE_URLS[environment])