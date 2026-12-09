from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select, func, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.v1.deps import require_role
from app.db.session import get_db
from app.models.ticket import Ticket, TicketStatus
from app.models.ticket_category import TicketCategory
from app.models.order import Order, OrderStatus, INACTIVE_ORDER_STATUSES
from app.models.user import UserRole
from app.schemas.tickets import TicketCategoryRead, TicketVerifyResponse
from app.schemas.ticket_category import (
    TicketCategoryCreate,
    TicketCategoryUpdate,
    TicketCategory as TicketCategorySchema,
)

router = APIRouter(prefix="/tickets", tags=["Tickets"])


def _check_sale_period(sale_start: date | None, sale_end: date | None) -> None:
    if sale_start and sale_end and sale_end < sale_start:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La fin de la vente doit être après son ouverture",
        )


@router.get("/categories", response_model=list[TicketCategoryRead])
async def list_ticket_categories(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(TicketCategory))
    categories = result.scalars().all()

    # Quota déjà réservé par les commandes actives (ni annulées, ni en échec) —
    # même logique que dans orders.py, pour que les deux endpoints s'accordent.
    reserved_result = await db.execute(
        select(Order.ticket_category_id, func.coalesce(func.sum(Order.quantity), 0))
        .where(Order.status.notin_(INACTIVE_ORDER_STATUSES))
        .group_by(Order.ticket_category_id)
    )
    reserved_map = dict(reserved_result.all())

    # Billets réellement émis après paiement confirmé — statistique informative,
    # distincte du calcul du restant.
    sold_result = await db.execute(
        select(Order.ticket_category_id, func.count(Ticket.id))
        .join(Order, Ticket.order_id == Order.id)
        .where(
            Ticket.status != TicketStatus.cancelled,
            Order.status.notin_(INACTIVE_ORDER_STATUSES),
        )
        .group_by(Order.ticket_category_id)
    )
    sold_map = dict(sold_result.all())

    return [
        TicketCategoryRead(
            id=category.id,
            name=category.name,
            price=float(category.price),
            currency=category.currency,
            quota=category.quota,
            sale_start=category.sale_start,
            sale_end=category.sale_end,
            remaining_quota=max(category.quota - reserved_map.get(category.id, 0), 0),
            sold=sold_map.get(category.id, 0),
        )
        for category in categories
    ]


@router.post(
    "/{qr_code}/verify",
    response_model=TicketVerifyResponse,
    summary="Scanner un billet à l'entrée",
    description=(
        "Valide le billet et le marque « utilisé » : un second scan renvoie valid=false. "
        "À n'appeler que pour un vrai passage à l'entrée. Aucun corps de requête."
    ),
)
async def verify_ticket(
    qr_code: str,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_role(UserRole.admin, UserRole.staff)),
):
    # UPDATE atomique : ne passe à "used" QUE si le statut est encore "valid".
    # Évite la race condition en cas de double-scan simultané du même billet.
    result = await db.execute(
        update(Ticket)
        .where(Ticket.qr_code == qr_code, Ticket.status == TicketStatus.valid)
        .values(status=TicketStatus.used)
        .returning(Ticket)
    )
    valid = result.scalar_one_or_none() is not None
    if valid:
        await db.commit()
    else:
        await db.rollback()

    query = await db.execute(
        select(Ticket)
        .options(selectinload(Ticket.order).selectinload(Order.ticket_category))
        .filter_by(qr_code=qr_code)
    )
    ticket = query.scalar_one_or_none()

    if not ticket:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Billet introuvable")

    return TicketVerifyResponse(
        ticket_id=ticket.id,
        status=ticket.status.value,
        order_id=ticket.order_id,
        valid=valid,
        message="Billet validé avec succès" if valid else "Billet invalide ou déjà utilisé",
        customer_name=ticket.order.customer_name,
        category_name=ticket.order.ticket_category.name,
        note=ticket.note,
    )


@router.post("/categories", response_model=TicketCategorySchema, status_code=status.HTTP_201_CREATED)
async def creer_categorie(
    categorie_in: TicketCategoryCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    _user=Depends(require_role(UserRole.admin)),
):
    _check_sale_period(categorie_in.sale_start, categorie_in.sale_end)
    categorie = TicketCategory(**categorie_in.model_dump())
    db.add(categorie)
    await db.commit()
    await db.refresh(categorie)
    return categorie


@router.put("/categories/{category_id}", response_model=TicketCategorySchema)
async def modifier_categorie(
    category_id: int,
    categorie_in: TicketCategoryUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    _user=Depends(require_role(UserRole.admin)),
):
    categorie = await db.get(TicketCategory, category_id)
    if not categorie:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Catégorie non trouvée")

    changes = categorie_in.model_dump(exclude_unset=True)
    _check_sale_period(changes.get("sale_start", categorie.sale_start), changes.get("sale_end", categorie.sale_end))
    if changes.get("quota") is not None:
        reserved = (
            await db.execute(
                select(func.coalesce(func.sum(Order.quantity), 0)).where(
                    Order.ticket_category_id == categorie.id,
                    Order.status.notin_(INACTIVE_ORDER_STATUSES),
                )
            )
        ).scalar_one()
        if changes["quota"] < reserved:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Le quota ne peut pas être inférieur aux {reserved} places déjà réservées",
            )

    for champ, valeur in changes.items():
        setattr(categorie, champ, valeur)

    await db.commit()
    await db.refresh(categorie)
    return categorie