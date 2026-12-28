"""Crée (ou rouvre) une catégorie de billet de test, en vente dès aujourd'hui.

Usage (à la racine du projet) :

    python -m app.create_test_offer
    python -m app.create_test_offer --name "Test front" --price 500 --quota 20

Dans Docker : docker exec -it pyconci_api python -m app.create_test_offer

Relancer la commande avec le même nom ne crée pas de doublon : la catégorie est rouverte
(vente ouverte aujourd'hui, sans date de fin) avec le prix et le quota donnés.
À fermer avant l'ouverture des vraies ventes : dans le back-office, mettre une date de fin
passée, sinon elle reste visible sur le site.
"""

import argparse
import asyncio
import sys
from datetime import datetime, timezone

from sqlalchemy import func, select

from app.core.config import get_settings
from app.db.base import metadata  # noqa: F401 — enregistre tous les modèles (relations)
from app.db.session import AsyncSessionLocal, engine
from app.models.order import INACTIVE_ORDER_STATUSES, Order
from app.models.ticket_category import TicketCategory
from app.services.saspay_client import SasPayClientError, get_saspay_client

DEFAULT_NAME = "Billet de test"


async def create_or_reopen(name: str, price: float, quota: int) -> tuple[TicketCategory, bool, int]:
    """Renvoie (catégorie, créée ?, places déjà réservées)."""
    today = datetime.now(timezone.utc).date()
    async with AsyncSessionLocal() as db:
        category = (await db.execute(select(TicketCategory).filter_by(name=name))).scalar_one_or_none()
        created = category is None
        reserved = 0
        if created:
            category = TicketCategory(name=name, currency="XOF")
            db.add(category)
        else:
            reserved = (
                await db.execute(
                    select(func.coalesce(func.sum(Order.quantity), 0)).where(
                        Order.ticket_category_id == category.id,
                        Order.status.notin_(INACTIVE_ORDER_STATUSES),
                    )
                )
            ).scalar_one()
        category.price = price
        # Le quota ne descend jamais sous les places déjà réservées.
        category.quota = max(quota, reserved)
        category.sale_start = today
        category.sale_end = None
        await db.commit()
        await db.refresh(category)
        return category, created, reserved


async def _run(name: str, price: float, quota: int):
    try:
        return await create_or_reopen(name, price, quota)
    finally:
        await engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description="Crée ou rouvre une catégorie de billet de test.")
    parser.add_argument("--name", default=DEFAULT_NAME, help=f"Nom affiché (défaut : {DEFAULT_NAME})")
    parser.add_argument("--price", type=float, default=200, help="Prix d'un billet en XOF (défaut : 200, le minimum de SasPay)")
    parser.add_argument("--quota", type=int, default=50, help="Nombre de places (défaut : 50)")
    args = parser.parse_args()
    if args.price < 0 or args.quota < 1:
        print("Erreur : le prix doit être positif et le quota d'au moins 1", file=sys.stderr)
        return 1

    category, created, reserved = asyncio.run(_run(args.name.strip(), args.price, args.quota))
    action = "créée" if created else "rouverte"
    print(
        f"Catégorie « {category.name} » {action} (id {category.id}) : "
        f"{float(category.price):g} XOF, {category.quota} places ({category.quota - reserved} libres), "
        f"en vente depuis le {category.sale_start:%d/%m/%Y}, sans date de fin."
    )

    settings = get_settings()
    if settings.saspay_simulation:
        print("Paiement : mode simulation actif, aucun argent ne sera débité.")
        return 0
    try:
        get_saspay_client()
    except SasPayClientError as exc:
        print(
            f"Attention : {exc}. Le paiement répondra 502. "
            "Pour tester sans clé, mettre SASPAY_SIMULATION=true dans .env puis redémarrer l'API.",
            file=sys.stderr,
        )
    else:
        if settings.saspay_environment == "live":
            print("Attention : SasPay en PRODUCTION, un achat débitera de l'argent réel.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
