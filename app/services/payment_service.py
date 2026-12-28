"""Suivi des paiements SasPay : lecture du statut, billets, tentatives abandonnées.

Le statut fait foi seulement après lecture auprès de SasPay. Trois déclencheurs l'appellent :
le webhook, GET /payments/{reference}, et un rattrapage périodique (reconcile_open_payments).
Ce dernier est indispensable : SasPay n'envoie aucun webhook quand un client abandonne la page
de paiement, et sans lui la commande bloquerait ses places indéfiniment.
"""
import asyncio
import logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

from fastapi import BackgroundTasks
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.session import AsyncSessionLocal
from app.models.order import Order, OrderStatus
from app.models.payment import Payment, PaymentStatus
from app.services.saspay_client import SasPayClientError, get_saspay_client
from app.services.ticket_pdf import send_tickets_email
from app.services.ticket_service import create_tickets_for_order

logger = logging.getLogger(__name__)

# Durée de validité d'une page de paiement.
CHECKOUT_LIFETIME = timedelta(minutes=15)
RECONCILE_INTERVAL_SECONDS = 120
RECONCILE_BATCH_SIZE = 50

OPEN_PAYMENT_STATUSES = (PaymentStatus.pending, PaymentStatus.processing)
CLOSED_WITHOUT_PAYMENT = (PaymentStatus.failed, PaymentStatus.cancelled)
# Une tentative payée ne change plus de statut.
SETTLED_STATUSES = (PaymentStatus.completed, PaymentStatus.refunded)


def current_environment() -> str:
    settings = get_settings()
    return "simulation" if settings.saspay_simulation else settings.saspay_environment


def local_status(remote: dict[str, Any]) -> PaymentStatus | None:
    """Traduit le statut d'une session SasPay (None : statut inconnu, à ignorer).

    Une transaction FAILED ne ferme pas la session : le client peut réessayer sur la page
    SasPay. La tentative reste donc en attente jusqu'à expiration de la session.
    """
    session, transaction = remote.get("status"), remote.get("transaction_status")
    if session == "PAID" or transaction == "SUCCESS":
        return PaymentStatus.completed
    if transaction == "PENDING":
        # Le client valide sur son téléphone, même si la session vient d'expirer.
        return PaymentStatus.processing
    return {
        "PENDING": PaymentStatus.pending,
        "EXPIRED": PaymentStatus.cancelled,
        "CANCELLED": PaymentStatus.cancelled,
    }.get(session or "")


def _is_past_expiry(payment: Payment) -> bool:
    created_at = payment.created_at
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) > created_at + CHECKOUT_LIFETIME


def _decimal(value: Any) -> Decimal | None:
    try:
        return Decimal(str(value)) if value is not None else None
    except InvalidOperation:
        return None


async def sync_payment(payment: Payment, db: AsyncSession, background_tasks: BackgroundTasks) -> Order:
    """Lit le statut chez SasPay puis l'applique. Lève SasPayClientError si la lecture échoue."""
    client = get_saspay_client()
    remote = await client.get_checkout_status(payment.provider_session_id)
    new_status = local_status(remote)

    if new_status == PaymentStatus.pending and _is_past_expiry(payment):
        # Délai dépassé sans paiement en cours : on ferme la session, pour que le client ne
        # puisse plus payer une commande dont les places vont être libérées. Si SasPay refuse
        # (409, un paiement vient d'arriver), l'erreur remonte et on relira plus tard.
        remote = {**remote, **await client.cancel_checkout_session(payment.provider_session_id)}
        new_status = local_status(remote)

    transaction_id = remote.get("transaction_id")
    if transaction_id:
        payment.provider_transaction_id = transaction_id
    if new_status == PaymentStatus.completed and transaction_id and payment.net_amount is None:
        try:
            details = await client.verify_payment(transaction_id)
            payment.fee = _decimal(details.get("client_fee"))
            payment.net_amount = _decimal(details.get("net_amount"))
        except SasPayClientError as exc:
            # Les frais sont informatifs : ils ne doivent pas retarder les billets.
            logger.warning("Frais du paiement %s illisibles : %s", payment.reference, exc)

    return await _apply_status(payment, new_status, db, background_tasks)


async def _apply_status(
    payment: Payment,
    new_status: PaymentStatus | None,
    db: AsyncSession,
    background_tasks: BackgroundTasks,
) -> Order:
    """Applique un statut à la tentative et à sa commande.

    La commande est verrouillée : un webhook et une consultation simultanés ne peuvent
    pas émettre deux séries de billets.
    """
    await db.flush()
    order = (
        await db.execute(
            select(Order).where(Order.id == payment.order_id).with_for_update().execution_options(populate_existing=True)
        )
    ).scalar_one()
    # Relu sous verrou : un autre appel a pu conclure la tentative entre-temps.
    await db.refresh(payment, attribute_names=["status"])

    if new_status is None or new_status == payment.status or payment.status in SETTLED_STATUSES:
        await db.commit()
        return order

    payment.status = new_status
    if new_status not in OPEN_PAYMENT_STATUSES:
        payment.completed_at = datetime.now(timezone.utc)

    tickets = None
    if new_status == PaymentStatus.completed:
        if order.status == OrderStatus.paid:
            # Déjà payée par une autre tentative : pas de seconds billets, mais un trop-perçu.
            logger.error(
                "Commande %s payée deux fois : la tentative %s est à rembourser", order.id, payment.reference
            )
        else:
            order.status = OrderStatus.paid
            order.payment_reference = payment.reference
            tickets = await create_tickets_for_order(order, db)
    elif new_status in CLOSED_WITHOUT_PAYMENT and order.status == OrderStatus.pending:
        # La commande échoue seulement si aucune autre tentative n'est encore ouverte :
        # le client a pu relancer le paiement après expiration du premier lien.
        await db.flush()
        others = await db.execute(
            select(Payment.id).where(
                Payment.order_id == order.id,
                Payment.id != payment.id,
                Payment.status.in_(OPEN_PAYMENT_STATUSES),
            )
        )
        if others.first() is None:
            # Le quota n'a jamais été décrémenté (voir orders.py) : il se libère seul
            # dès que la commande quitte les statuts actifs.
            order.status = OrderStatus.failed

    await db.commit()
    if tickets:
        await db.refresh(order, attribute_names=["ticket_category"])
        send_tickets_email(background_tasks, order, tickets)
    return order


async def reconcile_open_payments(session_factory=AsyncSessionLocal) -> None:
    """Relit chez SasPay les tentatives encore ouvertes, les plus anciennes d'abord."""
    async with session_factory() as db:
        ids = (
            await db.execute(
                select(Payment.id)
                .where(
                    Payment.status.in_(OPEN_PAYMENT_STATUSES),
                    # Une session sandbox n'existe pas en production, et inversement.
                    Payment.environment == current_environment(),
                )
                .order_by(Payment.created_at)
                .limit(RECONCILE_BATCH_SIZE)
            )
        ).scalars().all()

    for payment_id in ids:
        # Hors requête HTTP, personne n'exécute les tâches de fond : on le fait ici.
        background_tasks = BackgroundTasks()
        try:
            async with session_factory() as db:
                payment = await db.get(Payment, payment_id)
                await sync_payment(payment, db, background_tasks)
            await background_tasks()
        except SasPayClientError as exc:
            logger.warning("Rattrapage du paiement %s impossible : %s", payment_id, exc)
        except Exception:
            logger.exception("Rattrapage du paiement %s en erreur", payment_id)


async def reconcile_forever() -> None:
    while True:
        await asyncio.sleep(RECONCILE_INTERVAL_SECONDS)
        try:
            await reconcile_open_payments()
        except Exception:
            logger.exception("Rattrapage des paiements en erreur")
