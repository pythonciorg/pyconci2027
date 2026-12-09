"""Paiement des commandes via GeniusPay (API v2, checkout hébergé).

Parcours :
1. POST /payments crée une tentative de paiement et renvoie checkout_url.
2. Le front redirige le client vers checkout_url ; GeniusPay le renvoie ensuite sur
   success_url ou cancel_url, avec ?reference=... ajouté par ce module.
3. GeniusPay prévient le backend par webhook ; GET /payments/{reference} interroge aussi
   GeniusPay tant que le paiement est en attente, au cas où le webhook tarde.
Dans les deux cas, le statut fait foi seulement après lecture auprès de GeniusPay.
"""
import json
import logging
import uuid
from datetime import datetime
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.limiter import limiter
from app.db.session import get_db
from app.models.order import Order, OrderStatus
from app.models.payment import Payment, PaymentMethod, PaymentStatus
from app.models.ticket_category import TicketCategory
from app.schemas.payments import PaymentCreateRequest, PaymentStatusRead
from app.services.geniuspay_client import GeniusPayClientError, get_geniuspay_client, verify_webhook_signature
from app.services.ticket_pdf import send_tickets_email
from app.services.ticket_service import create_tickets_for_order

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/payments", tags=["Payments"])

CURRENCY = "XOF"
COUNTRY_CODE = "CI"

# Statuts GeniusPay -> statuts de paiement locaux.
REMOTE_STATUS_MAP: dict[str, PaymentStatus] = {
    "pending_checkout": PaymentStatus.pending,
    "pending": PaymentStatus.pending,
    "initiated": PaymentStatus.pending,
    "awaiting_otp": PaymentStatus.pending,
    "processing": PaymentStatus.processing,
    "completed": PaymentStatus.completed,
    "failed": PaymentStatus.failed,
    "cancelled": PaymentStatus.cancelled,
    "expired": PaymentStatus.cancelled,
    "refunded": PaymentStatus.refunded,
    "partially_refunded": PaymentStatus.refunded,
}
OPEN_PAYMENT_STATUSES = (PaymentStatus.pending, PaymentStatus.processing)
CLOSED_WITHOUT_PAYMENT = (PaymentStatus.failed, PaymentStatus.cancelled)


def _with_reference(url: str, reference: str) -> str:
    """Ajoute ?reference=... à l'URL de retour : GeniusPay n'en ajoute aucun."""
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k != "reference"]
    query.append(("reference", reference))
    return urlunsplit(parts._replace(query=urlencode(query)))


def _status_read(payment: Payment, order: Order, checkout_url: str | None = None) -> PaymentStatusRead:
    return PaymentStatusRead(
        reference=payment.geniuspay_reference,
        status=payment.status.value,
        amount=float(payment.amount),
        currency=CURRENCY,
        order_id=order.id,
        order_status=order.status.value,
        checkout_url=checkout_url,
    )


async def _apply_remote_status(
    payment: Payment,
    remote_status: str | None,
    db: AsyncSession,
    background_tasks: BackgroundTasks,
) -> Order:
    """Applique le statut lu chez GeniusPay à la tentative et à sa commande.

    La commande est verrouillée : un webhook et une consultation simultanés ne peuvent
    pas émettre deux séries de billets.
    """
    order = (
        await db.execute(
            select(Order).where(Order.id == payment.order_id).with_for_update().execution_options(populate_existing=True)
        )
    ).scalar_one()

    new_status = REMOTE_STATUS_MAP.get(remote_status or "")
    if new_status is None or new_status == payment.status:
        await db.commit()
        return order

    payment.status = new_status
    if new_status in (PaymentStatus.completed, *CLOSED_WITHOUT_PAYMENT):
        payment.completed_at = datetime.utcnow()

    tickets = None
    if new_status == PaymentStatus.completed and order.status != OrderStatus.paid:
        # Une commande déjà payée (par une autre tentative) ne reçoit pas de nouveaux billets.
        order.status = OrderStatus.paid
        order.payment_reference = payment.geniuspay_reference
        tickets = await create_tickets_for_order(order, db)
    elif new_status in CLOSED_WITHOUT_PAYMENT and order.status == OrderStatus.pending:
        # La commande échoue seulement si aucune autre tentative n'est encore ouverte :
        # le client a pu relancer le paiement après expiration du premier lien.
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


async def _sync_from_geniuspay(payment: Payment, db: AsyncSession, background_tasks: BackgroundTasks) -> Order:
    """Lit le statut chez GeniusPay (source de vérité) puis l'applique."""
    remote = await get_geniuspay_client().get_payment(payment.geniuspay_reference)
    if remote.get("transaction_id") and payment.geniuspay_id != remote["transaction_id"]:
        payment.geniuspay_id = remote["transaction_id"]
    return await _apply_remote_status(payment, remote.get("status"), db, background_tasks)


@router.post(
    "",
    response_model=PaymentStatusRead,
    summary="Démarrer le paiement d'une commande",
    description=(
        "Crée une tentative de paiement GeniusPay et renvoie `checkout_url`, vers laquelle le front "
        "redirige le client. Le lien expire au bout de 15 minutes ; on peut rappeler cette route "
        "tant que la commande est en attente. GeniusPay renverra le client sur `success_url` ou "
        "`cancel_url`, auxquelles le backend ajoute `?reference=...`."
    ),
)
@limiter.limit("10/minute")
async def create_payment(request: Request, payment_in: PaymentCreateRequest, db: AsyncSession = Depends(get_db)):
    order = await db.get(Order, payment_in.order_id)
    if not order or order.status != OrderStatus.pending:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Commande introuvable ou déjà traitée")

    ticket_category = await db.get(TicketCategory, order.ticket_category_id)
    if not ticket_category:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Catégorie de billet introuvable")

    # Une référence par tentative : GeniusPay refuse de réutiliser une référence.
    reference = f"PYCONCI-{order.id}-{uuid.uuid4().hex[:10].upper()}"
    try:
        response = await get_geniuspay_client().initiate_payment(
            reference=reference,
            amount=int(order.total_amount),
            currency=CURRENCY,
            country_code=COUNTRY_CODE,
            idempotency_key=str(uuid.uuid4()),
            success_url=_with_reference(payment_in.success_url, reference),
            cancel_url=_with_reference(payment_in.cancel_url, reference),
            customer_email=order.customer_email,
            customer_phone=order.customer_phone,
            metadata={
                "order_id": order.id,
                "ticket_category": ticket_category.name,
                "quantity": order.quantity,
            },
        )
    except GeniusPayClientError as exc:
        logger.warning("Création du paiement GeniusPay refusée pour la commande %s : %s", order.id, exc)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Le service de paiement est indisponible, réessayez")

    checkout_url = response.get("checkout_url")
    if not checkout_url:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Le service de paiement n'a pas renvoyé de lien")

    payment = Payment(
        order_id=order.id,
        geniuspay_id=response.get("transaction_id") or reference,
        geniuspay_reference=reference,
        amount=order.total_amount,
        fee=response.get("fee_amount") or 0,
        net_amount=response.get("net_amount") or order.total_amount,
        status=PaymentStatus.pending,
        method=PaymentMethod.unknown,
        environment=response.get("environment") or get_settings().geniuspay_environment,
    )
    order.payment_reference = reference
    db.add(payment)
    await db.commit()
    await db.refresh(payment)
    return _status_read(payment, order, checkout_url=checkout_url)


@router.get(
    "/{reference}",
    response_model=PaymentStatusRead,
    summary="Suivre le statut d'un paiement",
    description=(
        "À appeler depuis la page de retour (success_url / cancel_url) avec la `reference` reçue "
        "en paramètre. Tant que le paiement est en attente, le backend interroge GeniusPay. "
        "Le paiement est réussi seulement quand `status` vaut `completed` ; les billets partent "
        "alors par email."
    ),
)
@limiter.limit("30/minute")
async def get_payment_status(
    request: Request,
    reference: str,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    payment = (await db.execute(select(Payment).filter_by(geniuspay_reference=reference))).scalar_one_or_none()
    if not payment:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Paiement introuvable")

    if payment.status in OPEN_PAYMENT_STATUSES:
        try:
            order = await _sync_from_geniuspay(payment, db, background_tasks)
            return _status_read(payment, order)
        except GeniusPayClientError as exc:
            # On renvoie le dernier statut connu ; le webhook ou un prochain appel prendra le relais.
            logger.warning("Lecture du paiement %s chez GeniusPay impossible : %s", reference, exc)

    order = await db.get(Order, payment.order_id)
    return _status_read(payment, order)


def _webhook_reference(payload: dict[str, Any]) -> str | None:
    """Notre référence, dans les deux formats de webhook GeniusPay.

    Production : corps à plat, {"event_type": "transaction.completed", "transaction_ref": ...}.
    Sandbox : corps imbriqué, {"event": "payment.success", "data": {"reference": ...}}.
    """
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    return payload.get("transaction_ref") or data.get("reference") or payload.get("reference")


@router.post(
    "/webhook/geniuspay",
    summary="Webhook GeniusPay (appelé par GeniusPay uniquement)",
    description=(
        "Signature vérifiée avec GENIUSPAY_WEBHOOK_SECRET (en-tête X-GeniusPay-Signature, "
        "format t=...,v1=..., 5 minutes de tolérance). Le statut est relu chez GeniusPay avant "
        "d'être appliqué. Un webhook rejoué ne produit aucun effet."
    ),
)
async def geniuspay_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    x_geniuspay_signature: str | None = Header(None),
    x_geniuspay_timestamp: str | None = Header(None),
    x_geniuspay_event: str | None = Header(None),
    db: AsyncSession = Depends(get_db),
):
    body = await request.body()
    if not verify_webhook_signature(
        get_settings().geniuspay_webhook_secret, body, x_geniuspay_signature, x_geniuspay_timestamp
    ):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Signature webhook invalide")

    try:
        payload = json.loads(body)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Corps JSON invalide")
    if not isinstance(payload, dict):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Corps JSON invalide")

    event = x_geniuspay_event or payload.get("event_type") or payload.get("event")
    reference = _webhook_reference(payload)
    if not reference:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Référence de paiement manquante")

    payment = (await db.execute(select(Payment).filter_by(geniuspay_reference=reference))).scalar_one_or_none()
    if not payment:
        # Paiement inconnu (autre application, ou base remise à zéro) : rien à faire.
        return {"received": True, "event": event, "ignored": True}

    payment.raw_webhook_payload = body.decode("utf-8", errors="replace")
    order = await db.get(Order, payment.order_id)
    if order.status == OrderStatus.paid and payment.status not in OPEN_PAYMENT_STATUSES:
        await db.commit()
        return {"received": True, "event": event, "already_processed": True}

    try:
        await _sync_from_geniuspay(payment, db, background_tasks)
    except GeniusPayClientError as exc:
        # 503 : GeniusPay réessaiera le webhook plus tard. Rien n'a été enregistré.
        logger.warning("Webhook %s : lecture du paiement %s impossible : %s", event, reference, exc)
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Statut du paiement illisible, réessayer")

    return {"received": True, "event": event}
