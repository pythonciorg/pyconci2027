from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.v1.deps import require_role
from app.db.session import get_db
from app.models.order import INACTIVE_ORDER_STATUSES, Order
from app.models.promo_code import PromoCode
from app.models.ticket_category import TicketCategory
from app.models.user import UserRole
from app.schemas.promo_code import PromoCodeCreate, PromoCodeRead, PromoCodeUpdate
from app.services.promo_service import generate_code

router = APIRouter(prefix="/admin/promo-codes", tags=["Admin - Codes d'invitation"])


async def _rows(db: AsyncSession, *conditions) -> list[PromoCodeRead]:
    codes = (
        await db.execute(
            select(PromoCode)
            .options(selectinload(PromoCode.ticket_category))
            .where(*conditions)
            .order_by(PromoCode.id.desc())
        )
    ).scalars().all()
    uses = dict(
        (
            await db.execute(
                select(Order.promo_code_id, func.sum(Order.quantity))
                .where(Order.promo_code_id.is_not(None), Order.status.notin_(INACTIVE_ORDER_STATUSES))
                .group_by(Order.promo_code_id)
            )
        ).all()
    )
    return [
        PromoCodeRead(
            id=promo.id,
            code=promo.code,
            label=promo.label,
            ticket_category_id=promo.ticket_category_id,
            category_name=promo.ticket_category.name,
            max_uses=promo.max_uses,
            uses=uses.get(promo.id, 0),
            speakers_only=promo.speakers_only,
            is_active=promo.is_active,
            expires_on=promo.expires_on,
            created_at=promo.created_at,
        )
        for promo in codes
    ]


@router.get("", response_model=list[PromoCodeRead], summary="Lister les codes d'invitation")
async def list_codes(db: AsyncSession = Depends(get_db), _user=Depends(require_role(UserRole.admin))):
    return await _rows(db)


@router.post(
    "",
    response_model=PromoCodeRead,
    status_code=status.HTTP_201_CREATED,
    summary="Créer un code d'invitation (billet gratuit)",
)
async def create_code(
    code_in: PromoCodeCreate, db: AsyncSession = Depends(get_db), _user=Depends(require_role(UserRole.admin))
):
    if not await db.get(TicketCategory, code_in.ticket_category_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Catégorie non trouvée")
    promo = PromoCode(**{**code_in.model_dump(), "code": code_in.code or generate_code()})
    db.add(promo)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Ce code existe déjà")
    return (await _rows(db, PromoCode.id == promo.id))[0]


@router.patch("/{promo_id}", response_model=PromoCodeRead, summary="Modifier ou désactiver un code")
async def update_code(
    promo_id: int,
    code_in: PromoCodeUpdate,
    db: AsyncSession = Depends(get_db),
    _user=Depends(require_role(UserRole.admin)),
):
    promo = await db.get(PromoCode, promo_id)
    if not promo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Code non trouvé")
    for field, value in code_in.model_dump(exclude_unset=True).items():
        # Seuls le libellé et la date de fin peuvent être vidés.
        if value is not None or field in ("label", "expires_on"):
            setattr(promo, field, value)
    await db.commit()
    return (await _rows(db, PromoCode.id == promo_id))[0]
