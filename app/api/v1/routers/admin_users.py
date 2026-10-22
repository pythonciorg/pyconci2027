from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import require_role
from app.db.session import get_db
from app.models.user import User, UserRole
from app.schemas.admin import AdminUserRead, AdminUserUpdate, Page

router = APIRouter(prefix="/admin/users", tags=["Admin - Utilisateurs"])


@router.get(
    "/",
    response_model=Page[AdminUserRead],
    summary="Lister les comptes",
    description="Recherche par email ou nom (q), filtre par rôle et par état, résultats paginés.",
)
async def list_users(
    db: Annotated[AsyncSession, Depends(get_db)],
    _admin: User = Depends(require_role(UserRole.admin)),
    q: str | None = Query(None, description="Recherche dans l'email et le nom"),
    role: UserRole | None = None,
    is_active: bool | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
):
    query = select(User)
    if q:
        pattern = f"%{q.strip()}%"
        query = query.where(or_(User.email.ilike(pattern), User.full_name.ilike(pattern)))
    if role:
        query = query.where(User.role == role)
    if is_active is not None:
        query = query.where(User.is_active == is_active)

    total = (await db.execute(select(func.count()).select_from(query.subquery()))).scalar_one()
    result = await db.execute(
        query.order_by(User.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
    )
    return Page(items=result.scalars().all(), total=total)


@router.patch(
    "/{user_id}",
    response_model=AdminUserRead,
    summary="Changer le rôle ou l'état d'un compte",
    description="Un admin ne peut ni retirer son propre rôle admin, ni désactiver son propre compte.",
)
async def update_user(
    user_id: int,
    payload: AdminUserUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    admin: User = Depends(require_role(UserRole.admin)),
):
    user = await db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Utilisateur introuvable")

    # Garde-fou : l'admin connecté ne peut pas se bloquer lui-même hors du back-office.
    if user.id == admin.id:
        if payload.role is not None and payload.role != UserRole.admin:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Vous ne pouvez pas retirer votre propre rôle admin")
        if payload.is_active is False:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Vous ne pouvez pas désactiver votre propre compte")

    for field, value in payload.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(user, field, value)
    await db.commit()
    await db.refresh(user)
    return user
