from datetime import datetime, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response, status
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.v1.deps import get_current_user, get_current_user_optional
from app.core.limiter import limiter
from app.db.session import get_db
from app.models.order import Order, OrderStatus
from app.models.ticket import TicketStatus
from app.models.ticket_category import TicketCategory
from app.models.user import User, UserRole
from app.schemas.tickets import MyOrderRead, MyTicketRead, OrderCreate, OrderRead
from app.schemas.promo_code import InvitationRequest
from app.services.promo_service import redeem_code
from app.services.ticket_pdf import build_tickets_pdf, tickets_pdf_filename

router = APIRouter(prefix="/orders", tags=["Orders"])

# Statuts qui ne "bloquent" plus de places : une commande annulée ou dont le
# paiement a échoué libère le quota qu'elle occupait.
INACTIVE_ORDER_STATUSES = (OrderStatus.cancelled, OrderStatus.failed)


def _owned_by(user: User):
    """Les commandes d'un compte : passées connecté, ou sans compte avec son adresse email.

    Rattacher les achats sans compte par l'email est sûr : on ne se connecte qu'avec un
    code reçu à cette adresse, et aucune route ne permet de changer l'email d'un compte.
    """
    return or_(
        Order.user_id == user.id,
        and_(Order.user_id.is_(None), func.lower(Order.customer_email) == user.email.lower()),
    )


def _is_owner(order: Order, user: User) -> bool:
    if order.user_id is not None:
        return order.user_id == user.id
    return order.customer_email.lower() == user.email.lower()


def _my_order_row(order: Order) -> MyOrderRead:
    return MyOrderRead(
        id=order.id,
        ticket_category_id=order.ticket_category_id,
        category_name=order.ticket_category.name,
        quantity=order.quantity,
        total_amount=float(order.total_amount),
        currency=order.ticket_category.currency,
        status=order.status.value,
        payment_reference=order.payment_reference,
        created_at=order.created_at,
        tickets=[
            MyTicketRead(id=t.id, qr_code=t.qr_code, status=t.status.value, issued_at=t.issued_at)
            for t in sorted(order.tickets, key=lambda t: t.id)
        ],
    )


# Ces routes doivent être déclarées avant /orders/{order_id}, sinon « me » serait lu comme un id.
@router.get(
    "/me",
    response_model=list[MyOrderRead],
    summary="Mes commandes et mes billets",
    description=(
        "Toutes les commandes du compte connecté, de la plus récente à la plus ancienne, avec "
        "leurs billets. Inclut les achats faits sans compte avec la même adresse email."
    ),
)
async def list_my_orders(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = await db.execute(
        select(Order)
        .where(_owned_by(current_user))
        .options(selectinload(Order.ticket_category), selectinload(Order.tickets))
        .order_by(Order.created_at.desc(), Order.id.desc())
    )
    return [_my_order_row(order) for order in result.scalars().all()]


@router.get(
    "/me/{order_id}/tickets.pdf",
    summary="Télécharger mes billets en PDF",
    description="Le même PDF que celui reçu par email (billets annulés exclus).",
    response_class=Response,
)
async def download_my_tickets(
    order_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = await db.execute(
        select(Order)
        .where(Order.id == order_id)
        .options(selectinload(Order.ticket_category), selectinload(Order.tickets))
    )
    order = result.scalar_one_or_none()
    # Même réponse pour une commande inexistante ou appartenant à un autre compte :
    # on ne révèle pas l'existence des commandes des autres.
    if not order or not _is_owner(order, current_user):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Commande introuvable")
    tickets = sorted((t for t in order.tickets if t.status != TicketStatus.cancelled), key=lambda t: t.id)
    if order.status != OrderStatus.paid or not tickets:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cette commande n'a aucun billet à télécharger")
    return Response(
        content=build_tickets_pdf(order, tickets),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{tickets_pdf_filename(order)}"'},
    )


@router.post("", response_model=OrderRead)
async def create_order(
    order_in: OrderCreate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user_optional),
):
    # Verrou de ligne : empêche deux commandes simultanées de lire le même
    # quota "pas encore à jour" et de survendre les dernières places.
    ticket_category = (
        await db.execute(
            select(TicketCategory)
            .where(TicketCategory.id == order_in.ticket_category_id)
            .with_for_update()
        )
    ).scalar_one_or_none()

    if not ticket_category:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Catégorie de billet introuvable")

    # Période de vente, bornes incluses (Abidjan est à UTC+0 : la date UTC est la date locale).
    today = datetime.now(timezone.utc).date()
    if ticket_category.sale_start and today < ticket_category.sale_start:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"La vente de cette catégorie ouvre le {ticket_category.sale_start:%d/%m/%Y}",
        )
    if ticket_category.sale_end and today > ticket_category.sale_end:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="La vente de cette catégorie est terminée")

    # Quota déjà pris par les commandes encore actives de cette catégorie
    # (ni annulées, ni en échec de paiement).
    sold_result = await db.execute(
        select(func.coalesce(func.sum(Order.quantity), 0)).where(
            Order.ticket_category_id == ticket_category.id,
            Order.status.notin_(INACTIVE_ORDER_STATUSES),
        )
    )
    already_sold = sold_result.scalar_one()
    remaining = ticket_category.quota - already_sold

    if order_in.quantity > remaining:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Quantité dépasse le quota disponible",
        )

    order = Order(
        # user_id déduit de l'utilisateur connecté (ou None pour un achat sans compte),
        # jamais fourni tel quel par le client pour éviter l'usurpation.
        user_id=current_user.id if current_user else None,
        customer_name=order_in.customer_name,
        customer_email=order_in.customer_email,
        customer_phone=order_in.customer_phone,
        ticket_category_id=ticket_category.id,
        quantity=order_in.quantity,
        total_amount=float(ticket_category.price * order_in.quantity),
        status=OrderStatus.pending,  # à adapter si ta valeur par défaut porte un autre nom
    )
    db.add(order)
    # Important : on NE touche PLUS à ticket_category.quota ici.
    # Le quota reste la valeur totale fixe ; le "restant" est toujours recalculé
    # dynamiquement depuis les commandes/tickets réels (cf. tickets.py).
    await db.commit()
    await db.refresh(order)
    return order


@router.post(
    "/invitation",
    response_model=OrderRead,
    summary="Obtenir un billet gratuit avec un code d'invitation",
    description="Un billet par adresse email. Le billet est envoyé tout de suite par email, sans paiement.",
)
@limiter.limit("30/minute")
async def redeem_invitation(
    request: Request,
    invitation: InvitationRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user_optional),
):
    return await redeem_code(
        invitation.code,
        invitation.customer_name,
        invitation.customer_email,
        invitation.customer_phone,
        current_user,
        db,
        background_tasks,
    )


@router.get("/{order_id}", response_model=OrderRead)
async def read_order(
    order_id: int,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    order = await db.get(Order, order_id)
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Commande introuvable")

    is_staff = current_user.role in (UserRole.admin, UserRole.staff)
    if not (_is_owner(order, current_user) or is_staff):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Accès refusé")

    return order