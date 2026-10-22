from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.v1.deps import require_role
from app.db.session import get_db
from app.models.order import Order, OrderStatus
from app.models.ticket import Ticket, TicketStatus
from app.models.user import UserRole
from app.schemas.admin import AdminOrderRead, AdminTicketRead, AdminTicketUpdate, Page

router = APIRouter(prefix="/admin", tags=["Admin - Ventes"])


def _order_row(order: Order) -> AdminOrderRead:
    # Le paiement le plus récent donne l'état et le moyen de paiement affichés.
    payment = max(order.payments, key=lambda p: p.created_at, default=None)
    return AdminOrderRead(
        id=order.id,
        customer_name=order.customer_name,
        customer_email=order.customer_email,
        customer_phone=order.customer_phone,
        ticket_category_id=order.ticket_category_id,
        category_name=order.ticket_category.name,
        quantity=order.quantity,
        total_amount=float(order.total_amount),
        status=order.status.value,
        payment_reference=order.payment_reference,
        payment_status=payment.status.value if payment else None,
        payment_method=payment.method.value if payment else None,
        tickets_count=len(order.tickets),
        created_at=order.created_at,
    )


@router.get(
    "/orders",
    response_model=Page[AdminOrderRead],
    summary="Lister les commandes",
    description="Recherche par nom, email, téléphone ou référence de paiement (q), filtres par statut et catégorie.",
)
async def list_orders(
    db: Annotated[AsyncSession, Depends(get_db)],
    _user=Depends(require_role(UserRole.admin)),
    q: str | None = None,
    status_filter: OrderStatus | None = Query(None, alias="status"),
    category_id: int | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
):
    query = select(Order)
    if q:
        pattern = f"%{q.strip()}%"
        query = query.where(
            or_(
                Order.customer_name.ilike(pattern),
                Order.customer_email.ilike(pattern),
                Order.customer_phone.ilike(pattern),
                Order.payment_reference.ilike(pattern),
            )
        )
    if status_filter:
        query = query.where(Order.status == status_filter)
    if category_id:
        query = query.where(Order.ticket_category_id == category_id)

    total = (await db.execute(select(func.count()).select_from(query.subquery()))).scalar_one()
    result = await db.execute(
        query.options(
            selectinload(Order.ticket_category),
            selectinload(Order.payments),
            selectinload(Order.tickets),
        )
        .order_by(Order.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return Page(items=[_order_row(order) for order in result.scalars().all()], total=total)


def _ticket_row(ticket: Ticket) -> AdminTicketRead:
    return AdminTicketRead(
        id=ticket.id,
        qr_code=ticket.qr_code,
        status=ticket.status.value,
        issued_at=ticket.issued_at,
        note=ticket.note,
        order_id=ticket.order_id,
        customer_name=ticket.order.customer_name,
        customer_email=ticket.order.customer_email,
        category_name=ticket.order.ticket_category.name,
    )


def _ticket_query():
    return select(Ticket).join(Order, Ticket.order_id == Order.id)


@router.get(
    "/tickets",
    response_model=Page[AdminTicketRead],
    summary="Lister les billets émis",
    description="Recherche par nom ou email du client, ou par code du billet (q), filtre par statut.",
)
async def list_tickets(
    db: Annotated[AsyncSession, Depends(get_db)],
    _user=Depends(require_role(UserRole.admin, UserRole.staff)),
    q: str | None = None,
    status_filter: TicketStatus | None = Query(None, alias="status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
):
    query = _ticket_query()
    if q:
        pattern = f"%{q.strip()}%"
        query = query.where(
            or_(
                Order.customer_name.ilike(pattern),
                Order.customer_email.ilike(pattern),
                Ticket.qr_code.ilike(pattern),
            )
        )
    if status_filter:
        query = query.where(Ticket.status == status_filter)

    total = (await db.execute(select(func.count()).select_from(query.subquery()))).scalar_one()
    result = await db.execute(
        query.options(selectinload(Ticket.order).selectinload(Order.ticket_category))
        .order_by(Ticket.issued_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return Page(items=[_ticket_row(ticket) for ticket in result.scalars().all()], total=total)


@router.patch(
    "/tickets/{ticket_id}",
    response_model=AdminTicketRead,
    summary="Changer le statut d'un billet",
    description="Par exemple annuler un billet, ou le remettre « valide » après un scan par erreur.",
)
async def update_ticket(
    ticket_id: int,
    payload: AdminTicketUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    _user=Depends(require_role(UserRole.admin)),
):
    result = await db.execute(
        select(Ticket)
        .options(selectinload(Ticket.order).selectinload(Order.ticket_category))
        .where(Ticket.id == ticket_id)
    )
    ticket = result.scalar_one_or_none()
    if not ticket:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Billet introuvable")

    ticket.status = payload.status
    if payload.note is not None:
        ticket.note = payload.note
    await db.commit()
    return _ticket_row(ticket)
