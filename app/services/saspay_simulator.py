"""Simulation de SasPay, pour tester la billetterie sans clé SasPay.

Activée par SASPAY_SIMULATION=true. Le backend sert alors lui-même une fausse page de
paiement (/payments/simulation/{session_id}) avec trois boutons : paiement réussi, échoué ou
abandonné. Le reste du parcours est le vrai : commande, statut, billets, email.

Jamais en production : aucun argent ne circule et n'importe qui peut « payer ».
Les paiements simulés sont gardés en mémoire : un redémarrage de l'API les oublie
(la tentative finit alors par expirer, il suffit d'en relancer une).
"""
import uuid
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

SIMULATION_PATH = "/payments/simulation"


@dataclass
class SimulatedSession:
    id: str
    amount: Decimal
    currency: str
    return_url: str
    status: str = "PENDING"
    transaction_status: str | None = None


_sessions: dict[str, SimulatedSession] = {}


def get_simulated_session(session_id: str) -> SimulatedSession | None:
    return _sessions.get(session_id)


def reset_simulated_sessions() -> None:
    _sessions.clear()


class SimulatedSasPayClient:
    """Même interface que SasPayClient, sans appel réseau."""

    async def create_checkout_session(
        self, *, amount: Decimal, currency: str, return_url: str, **_: Any
    ) -> dict[str, Any]:
        session_id = f"sim_{uuid.uuid4().hex}"
        _sessions[session_id] = SimulatedSession(session_id, amount, currency, return_url)
        # Chemin relatif : le routeur le complète avec l'adresse de l'API.
        return {"id": session_id, "status": "PENDING", "checkout_url": f"{SIMULATION_PATH}/{session_id}"}

    async def get_checkout_status(self, session_id: str) -> dict[str, Any]:
        session = _sessions.get(session_id)
        return {
            "id": session_id,
            "status": session.status if session else "PENDING",
            "transaction_id": f"tx_{session_id}" if session and session.transaction_status else None,
            "transaction_status": session.transaction_status if session else None,
        }

    async def cancel_checkout_session(self, session_id: str) -> dict[str, Any]:
        if session := _sessions.get(session_id):
            session.status = "CANCELLED"
        return {"id": session_id, "status": "CANCELLED"}

    async def verify_payment(self, transaction_id: str) -> dict[str, Any]:
        session = _sessions.get(transaction_id.removeprefix("tx_"))
        return {
            "id": transaction_id,
            "status": session.transaction_status if session else None,
            "client_fee": "0.00",
            "net_amount": f"{session.amount:.2f}" if session else None,
        }

    async def find_session_id(self, transaction_id: str) -> str | None:
        return None