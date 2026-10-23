from typing import Annotated, List

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import require_role
from app.core.config import get_settings
from app.db.session import get_db
from app.models.conduct_report import ConductReport
from app.models.user import User, UserRole
from app.tasks.email_tasks import send_notification_email
from app.schemas.conduct_report import (
    ConductReportCreate,
    ConductReportPublicResponse,
    ConductReportUpdate,
    ConductReport as ConductReportSchema,
)
from fastapi import Request
from app.core.limiter import limiter
router = APIRouter(prefix="/conduct-reports", tags=["Code de conduite"])
settings = get_settings()


@router.post("/", response_model=ConductReportPublicResponse, status_code=status.HTTP_201_CREATED)
@limiter.limit("3/hour")
async def soumettre_signalement(
    request:Request,
    report_in: ConductReportCreate,
    background_tasks: BackgroundTasks,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    # Aucune authentification requise : soumission anonyme ouverte à tous
    report = ConductReport(**report_in.model_dump())
    db.add(report)
    await db.commit()

    # Alerte les admins actifs. Le contenu reste dans le back-office : il ne circule pas par email.
    admins = await db.execute(select(User.email).where(User.role == UserRole.admin, User.is_active.is_(True)))
    for email in admins.scalars().all():
        send_notification_email(
            background_tasks,
            recipient=email,
            subject=f"Nouveau signalement (code de conduite) n° {report.id}",
            message=(
                f"Un nouveau signalement a été reçu (n° {report.id}).\n\n"
                f"Consultez-le dans le back-office : {settings.admin_url}/reports\n\n"
                "Pour préserver la confidentialité, son contenu n'est pas recopié dans cet email."
            ),
        )
    return ConductReportPublicResponse()


@router.get("/", response_model=List[ConductReportSchema])
async def lister_signalements(
    db: Annotated[AsyncSession, Depends(get_db)],
    _user=Depends(require_role(UserRole.admin)),
):
    result = await db.execute(select(ConductReport).order_by(ConductReport.created_at.desc()))
    return result.scalars().all()


@router.get("/{report_id}", response_model=ConductReportSchema)
async def get_signalement(
    report_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    _user=Depends(require_role(UserRole.admin)),
):
    report = await db.get(ConductReport, report_id)
    if not report:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Signalement non trouvé")
    return report


@router.put("/{report_id}", response_model=ConductReportSchema)
async def modifier_statut_signalement(
    report_id: int,
    update_in: ConductReportUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    _user=Depends(require_role(UserRole.admin)),
):
    report = await db.get(ConductReport, report_id)
    if not report:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Signalement non trouvé")

    if update_in.status is not None:
        report.status = update_in.status
    if "internal_note" in update_in.model_fields_set:
        report.internal_note = update_in.internal_note or None
    await db.commit()
    await db.refresh(report)
    return report