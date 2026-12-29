"""Paiement des commandes via SasPay (checkout hébergé).

Parcours :
1. POST /payments crée une tentative de paiement et renvoie checkout_url.
2. Le front redirige le client vers checkout_url ; après un paiement réussi, SasPay le renvoie
   sur success_url, avec ?reference=... ajouté par ce module. Après un échec ou un abandon,
   SasPay ne renvoie PAS le client.
3. SasPay prévient le backend par webhook ; GET /payments/{reference} interroge aussi SasPay
   tant que le paiement est en attente, au cas où le webhook tarde.
Dans tous les cas, le statut est relu chez SasPay avant d'être appliqué (payment_service).
"""
import html
import json
import logging
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from fastapi import APIRouter, BackgroundTasks, Depends, Form, Header, HTTPException, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.limiter import limiter
from app.db.session import get_db
from app.models.order import Order, OrderStatus
from app.models.payment import Payment, PaymentMethod, PaymentStatus
from app.models.ticket_category import TicketCategory
from app.schemas.payments import PaymentCreateRequest, PaymentStatusRead
from app.services import payment_service
from app.services.saspay_client import SasPayClientError, verify_webhook_signature

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/payments", tags=["Payments"])

CURRENCY = "XOF"
COUNTRY_CODE = "CI"


def _with_reference(url: str, reference: str) -> str:
    """Ajoute ?reference=... à l'URL de retour : SasPay n'en ajoute aucun."""
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k != "reference"]
    query.append(("reference", reference))
    return urlunsplit(parts._replace(query=urlencode(query)))


def _status_read(payment: Payment, order: Order, checkout_url: str | None = None) -> PaymentStatusRead:
    return PaymentStatusRead(
        reference=payment.reference,
        status=payment.status.value,
        amount=float(payment.amount),
        currency=CURRENCY,
        order_id=order.id,
        order_status=order.status.value,
        checkout_url=checkout_url,
    )


@router.post(
    "",
    response_model=PaymentStatusRead,
    summary="Démarrer le paiement d'une commande",
    description=(
        "Crée une tentative de paiement SasPay et renvoie `checkout_url`, vers laquelle le front "
        "redirige le client. Le lien expire au bout de 15 minutes ; on peut rappeler cette route "
        "tant que la commande est en attente. Après un paiement réussi, SasPay renvoie le client "
        "sur `success_url`, à laquelle le backend ajoute `?reference=...`. Après un échec ou un "
        "abandon, SasPay ne renvoie pas le client : garder la `reference` avant de rediriger."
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

    reference = f"PYCONCI-{order.id}-{uuid.uuid4().hex[:10].upper()}"
    created_at = datetime.now(timezone.utc)
    try:
        session = await payment_service.get_saspay_client().create_checkout_session(
            amount=Decimal(str(order.total_amount)),
            currency=CURRENCY,
            country=COUNTRY_CODE,
            description=f"{order.quantity} x {ticket_category.name} ({reference})",
            customer_email=order.customer_email,
            customer_name=order.customer_name,
            customer_phone=order.customer_phone,
            return_url=_with_reference(payment_in.success_url, reference),
            expires_at=created_at + payment_service.CHECKOUT_LIFETIME,
            metadata={"reference": reference, "order_id": order.id},
        )
    except SasPayClientError as exc:
        logger.warning("Création du paiement SasPay refusée pour la commande %s : %s", order.id, exc)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Le service de paiement est indisponible, réessayez")

    session_id, checkout_url = session.get("id"), session.get("checkout_url")
    if not session_id or not checkout_url:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Le service de paiement n'a pas renvoyé de lien")
    if checkout_url.startswith("/"):
        # Mode simulation : la fausse page de paiement est servie par cette API.
        checkout_url = str(request.base_url).rstrip("/") + checkout_url

    payment = Payment(
        order_id=order.id,
        provider_session_id=session_id,
        reference=reference,
        amount=order.total_amount,
        # Frais et montant net sont connus seulement une fois le paiement réussi.
        status=PaymentStatus.pending,
        method=PaymentMethod.unknown,
        environment=payment_service.current_environment(),
        created_at=created_at,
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
        "À appeler avec la `reference` reçue de `POST /payments` (ou lue dans l'URL de retour). "
        "Tant que le paiement est en attente, le backend interroge SasPay. "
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
    payment = (await db.execute(select(Payment).filter_by(reference=reference))).scalar_one_or_none()
    if not payment:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Paiement introuvable")

    if payment.status in payment_service.OPEN_PAYMENT_STATUSES:
        try:
            order = await payment_service.sync_payment(payment, db, background_tasks)
            return _status_read(payment, order)
        except SasPayClientError as exc:
            # On renvoie le dernier statut connu ; le webhook ou un prochain appel prendra le relais.
            logger.warning("Lecture du paiement %s chez SasPay impossible : %s", reference, exc)

    order = await db.get(Order, payment.order_id)
    return _status_read(payment, order)


# Issue choisie -> (statut de la session, statut de la transaction), comme les renverrait SasPay.
SIMULATION_OUTCOMES = {
    "completed": ("Paiement réussi", "PAID", "SUCCESS"),
    "failed": ("Paiement échoué", "PENDING", "FAILED"),
    "cancelled": ("Paiement abandonné", "CANCELLED", None),
}


def _simulated_session_or_404(session_id: str):
    from app.services.saspay_simulator import get_simulated_session

    session = get_simulated_session(session_id) if get_settings().saspay_simulation else None
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Paiement simulé introuvable")
    return session


def _simulation_page(session, message: str = "") -> str:
    amount = f"{int(session.amount):,}".replace(",", " ")
    buttons = "".join(
        f'<button name="outcome" value="{key}" class="{key}">{label}</button>'
        for key, (label, _, _) in SIMULATION_OUTCOMES.items()
    )
    form = f'<form method="post">{buttons}</form>' if session.status == "PENDING" else ""
    notice = f"<p><strong>{html.escape(message)}</strong></p>" if message else ""
    return f"""<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Paiement simulé</title>
<style>
 body {{ font-family: system-ui, sans-serif; background: #f4f5f7; display: grid; place-items: center; min-height: 100vh; margin: 0; }}
 main {{ background: #fff; padding: 2rem; border-radius: 12px; max-width: 26rem; box-shadow: 0 2px 12px #0001; }}
 .warn {{ background: #fff4e5; color: #8a4b00; padding: .75rem; border-radius: 8px; font-size: .9rem; }}
 .amount {{ font-size: 2rem; font-weight: 700; margin: 1rem 0 .25rem; }}
 form {{ display: grid; gap: .5rem; margin-top: 1.5rem; }}
 button {{ padding: .8rem; border: 0; border-radius: 8px; font-size: 1rem; cursor: pointer; color: #fff; }}
 .completed {{ background: #1f8f4e; }} .failed {{ background: #c0392b; }} .cancelled {{ background: #6b7280; }}
</style></head>
<body><main>
 <p class="warn">Mode simulation : aucun argent n'est débité. Cette page remplace SasPay pendant les tests.</p>
 <div class="amount">{amount} {html.escape(session.currency)}</div>
 {notice}
 {form}
</main></body></html>"""


@router.get("/simulation/{session_id}", response_class=HTMLResponse, include_in_schema=False)
async def simulation_checkout_page(session_id: str):
    """Fausse page de paiement (SASPAY_SIMULATION=true uniquement)."""
    return _simulation_page(_simulated_session_or_404(session_id))


@router.post("/simulation/{session_id}", include_in_schema=False)
async def simulation_checkout_submit(
    session_id: str,
    background_tasks: BackgroundTasks,
    outcome: str = Form(...),
    db: AsyncSession = Depends(get_db),
):
    """Applique l'issue choisie. Comme SasPay, ne renvoie sur le site qu'en cas de succès."""
    session = _simulated_session_or_404(session_id)
    if outcome not in SIMULATION_OUTCOMES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Issue inconnue")
    if session.status != "PENDING":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Paiement simulé déjà terminé")
    _, session.status, session.transaction_status = SIMULATION_OUTCOMES[outcome]

    payment = (await db.execute(select(Payment).filter_by(provider_session_id=session_id))).scalar_one_or_none()
    if payment:
        # Équivalent du webhook : le statut est appliqué tout de suite.
        await payment_service.sync_payment(payment, db, background_tasks)

    if outcome == "completed":
        return RedirectResponse(session.return_url, status_code=status.HTTP_303_SEE_OTHER)
    message = (
        "Paiement échoué. Le client peut réessayer ici, comme sur la page SasPay."
        if outcome == "failed"
        else "Paiement abandonné. Fermez cet onglet : SasPay ne renvoie pas le client sur le site."
    )
    return HTMLResponse(_simulation_page(session, message))


async def _payment_for_transaction(transaction_id: str, db: AsyncSession) -> Payment | None:
    """Tentative correspondant à une transaction SasPay (None si elle n'est pas de cette application)."""
    query = select(Payment)
    payment = (await db.execute(query.filter_by(provider_transaction_id=transaction_id))).scalars().first()
    if payment:
        return payment
    session_id = await payment_service.get_saspay_client().find_session_id(transaction_id)
    if not session_id:
        return None
    return (await db.execute(query.filter_by(provider_session_id=session_id))).scalar_one_or_none()


def _webhook_event(body: bytes) -> str:
    try:
        payload = json.loads(body)
    except ValueError:
        return ""
    return str(payload.get("event") or "") if isinstance(payload, dict) else ""


@router.api_route("/webhook/saspay", methods=["GET", "HEAD"], include_in_schema=False)
async def saspay_webhook_ping():
    """Vérification de l'adresse par SasPay à la création du webhook."""
    return {"ok": True}


@router.post(
    "/webhook/saspay",
    summary="Webhook SasPay (appelé par SasPay uniquement)",
    description=(
        "Signature vérifiée avec SASPAY_WEBHOOK_SECRET (en-têtes X-Webhook-Signature et "
        "X-Webhook-Timestamp, 5 minutes de tolérance). Le statut est relu chez SasPay avant "
        "d'être appliqué. Un webhook rejoué ne produit aucun effet."
    ),
)
async def saspay_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    x_webhook_signature: str | None = Header(None),
    x_webhook_timestamp: str | None = Header(None),
    db: AsyncSession = Depends(get_db),
):
    body = await request.body()
    if not verify_webhook_signature(
        get_settings().saspay_webhook_secret, body, x_webhook_signature, x_webhook_timestamp
    ):
        # SasPay n'affiche le secret qu'après avoir vérifié que l'adresse répond : ce contrôle
        # arrive donc forcément avant que le secret soit configuré. On répond 200 à ce qui n'est
        # pas signé ou n'annonce pas une transaction, mais RIEN n'est traité. Une transaction mal
        # signée reste refusée, pour que SasPay la renvoie une fois le bon secret configuré.
        event = _webhook_event(body)
        if x_webhook_signature and event.startswith("transaction."):
            logger.warning("Webhook SasPay refusé : signature invalide (vérifier SASPAY_WEBHOOK_SECRET)")
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Signature webhook invalide")
        logger.info("Webhook SasPay sans signature valide : ignoré")
        return {"received": True, "ignored": True}

    try:
        payload: Any = json.loads(body)
    except ValueError:
        payload = None
    if not isinstance(payload, dict):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Corps JSON invalide")

    # L'événement est lu dans le corps signé, pas dans l'en-tête X-Webhook-Event, qui ne l'est pas.
    event = str(payload.get("event") or "")
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    transaction_id = data.get("id")
    if not event.startswith("transaction.") or not isinstance(transaction_id, str):
        # webhook.test, retraits, transferts : rien à faire ici.
        return {"received": True, "event": event, "ignored": True}

    try:
        payment = await _payment_for_transaction(transaction_id, db)
        if not payment:
            # Transaction d'une autre application du même compte SasPay.
            logger.info("Webhook %s : transaction %s sans paiement connu", event, transaction_id)
            return {"received": True, "event": event, "ignored": True}

        payment.raw_webhook_payload = body.decode("utf-8", errors="replace")
        if payment.status in payment_service.SETTLED_STATUSES:
            await db.commit()
            return {"received": True, "event": event, "already_processed": True}
        await payment_service.sync_payment(payment, db, background_tasks)
    except SasPayClientError as exc:
        # 503 : SasPay réessaiera le webhook plus tard. Rien n'a été enregistré.
        logger.warning("Webhook %s : transaction %s illisible : %s", event, transaction_id, exc)
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Statut du paiement illisible, réessayer")

    return {"received": True, "event": event}
