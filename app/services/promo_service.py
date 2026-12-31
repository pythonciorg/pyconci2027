"""Codes d'invitation : un billet gratuit, émis tout de suite, sans passer par SasPay."""
import secrets
from datetime import datetime, timezone

from fastapi import BackgroundTasks, HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.cfp_submission import CFPSubmission, SubmissionStatus
from app.models.order import INACTIVE_ORDER_STATUSES, Order, OrderStatus
from app.models.promo_code import PromoCode
from app.models.speaker import Speaker
from app.models.ticket_category import TicketCategory
from app.models.user import User
from app.services.ticket_pdf import send_tickets_email
from app.services.ticket_service import create_tickets_for_order

# Sans caractères qui se confondent (0/O, 1/I/L).
_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def generate_code() -> str:
    return "PYCON-" + "".join(secrets.choice(_ALPHABET) for _ in range(8))


async def _is_speaker(email: str, db: AsyncSession) -> bool:
    accepted = (
        select(User.id)
        .join(CFPSubmission, CFPSubmission.speaker_id == User.id)
        .where(CFPSubmission.status == SubmissionStatus.accepted, func.lower(User.email) == email)
    )
    added = select(Speaker.id).where(func.lower(Speaker.email) == email)
    return (await db.execute(select(or_(accepted.exists(), added.exists())))).scalar_one()


def _refuse(detail: str, code: int = status.HTTP_400_BAD_REQUEST):
    raise HTTPException(status_code=code, detail=detail)


async def redeem_code(
    code: str,
    name: str,
    email: str,
    phone: str,
    user: User | None,
    db: AsyncSession,
    background_tasks: BackgroundTasks,
) -> Order:
    # Verrous : deux demandes simultanées ne peuvent dépasser ni le code, ni le quota.
    promo = (
        await db.execute(select(PromoCode).where(PromoCode.code == code.strip().upper()).with_for_update())
    ).scalar_one_or_none()
    if not promo or not promo.is_active:
        _refuse("Code invalide", status.HTTP_404_NOT_FOUND)
    if promo.expires_on and datetime.now(timezone.utc).date() > promo.expires_on:
        _refuse("Ce code a expiré")

    normalized = email.strip().lower()
    if promo.speakers_only and not await _is_speaker(normalized, db):
        _refuse(
            "Ce code est réservé aux speakers : utilisez l'adresse email de votre proposition",
            status.HTTP_403_FORBIDDEN,
        )

    active = (Order.promo_code_id == promo.id, Order.status.notin_(INACTIVE_ORDER_STATUSES))
    already = await db.execute(select(Order.id).where(*active, func.lower(Order.customer_email) == normalized))
    if already.first():
        _refuse("Un billet a déjà été envoyé à cette adresse avec ce code", status.HTTP_409_CONFLICT)
    used = (await db.execute(select(func.coalesce(func.sum(Order.quantity), 0)).where(*active))).scalar_one()
    if used >= promo.max_uses:
        _refuse("Ce code a déjà été utilisé le nombre de fois prévu")

    category = (
        await db.execute(select(TicketCategory).where(TicketCategory.id == promo.ticket_category_id).with_for_update())
    ).scalar_one()
    reserved = (
        await db.execute(
            select(func.coalesce(func.sum(Order.quantity), 0)).where(
                Order.ticket_category_id == category.id, Order.status.notin_(INACTIVE_ORDER_STATUSES)
            )
        )
    ).scalar_one()
    if reserved >= category.quota:
        _refuse("Il n'y a plus de place dans cette catégorie : contactez l'organisation")

    order = Order(
        user_id=user.id if user else None,
        customer_name=name.strip(),
        customer_email=email.strip(),
        customer_phone=phone.strip(),
        ticket_category_id=category.id,
        promo_code_id=promo.id,
        quantity=1,
        total_amount=0,
        status=OrderStatus.paid,
    )
    db.add(order)
    await db.flush()
    order.payment_reference = f"INVITATION-{order.id}"
    tickets = await create_tickets_for_order(order, db)
    for ticket in tickets:
        ticket.note = f"Invitation (code {promo.code})"
    await db.commit()
    await db.refresh(order, attribute_names=["ticket_category"])
    send_tickets_email(background_tasks, order, tickets)
    return order
