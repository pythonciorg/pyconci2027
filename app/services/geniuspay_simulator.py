"""Simulation de GeniusPay, pour tester la billetterie sans clé GeniusPay.

Activée par GENIUSPAY_SIMULATION=true. Le backend sert alors lui-même une fausse page de
paiement (/payments/simulation/{reference}) avec trois boutons : paiement réussi, échoué ou
abandonné. Le reste du parcours est le vrai : commande, statut, billets, email.

Jamais en production : aucun argent ne circule et n'importe qui peut « payer ».
Les paiements simulés sont gardés en mémoire : un redémarrage de l'API les oublie
(le paiement reste alors « pending », il suffit d'en relancer un).
"""
from dataclasses import dataclass
from typing import Any

SIMULATION_PATH = "/payments/simulation"


@dataclass
class SimulatedPayment:
    reference: str
    amount: int
    currency: str
    success_url: str
    cancel_url: str
    status: str = "pending_checkout"


_payments: dict[str, SimulatedPayment] = {}


def get_simulated_payment(reference: str) -> SimulatedPayment | None:
    return _payments.get(reference)


def reset_simulated_payments() -> None:
    _payments.clear()


class SimulatedGeniusPayClient:
    """Même interface que GeniusPayClient, sans appel réseau."""

    async def initiate_payment(
        self,
        *,
        reference: str,
        amount: int,
        currency: str,
        success_url: str,
        cancel_url: str,
        **_: Any,
    ) -> dict[str, Any]:
        _payments[reference] = SimulatedPayment(reference, amount, currency, success_url, cancel_url)
        return {
            "transaction_id": f"sim_{reference}",
            "reference": reference,
            "status": "pending_checkout",
            "amount": amount,
            "currency": currency,
            "fee_amount": 0,
            "net_amount": amount,
            # Chemin relatif : le routeur le complète avec l'adresse de l'API.
            "checkout_url": f"{SIMULATION_PATH}/{reference}",
            "environment": "simulation",
        }

    async def get_payment(self, reference: str) -> dict[str, Any]:
        payment = _payments.get(reference)
        return {
            "transaction_id": f"sim_{reference}",
            "reference": reference,
            "status": payment.status if payment else "pending",
        }
