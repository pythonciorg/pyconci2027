from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.v1.deps import require_role, get_current_user
from app.db.session import get_db
from app.models.cfp_submission import CFPSubmission, SubmissionStatus
from app.models.session import Session
from app.models.speaker import Speaker
from app.models.topic import Topic
from app.models.user import UserRole
from app.schemas.cfp import (
    CFPSubmissionCreate,
    CFPSubmissionDetail,
    CFPSubmissionRead,
    CFPSubmissionStatusUpdate,
    CFPSubmissionUpdate,
    CFPTopicUpdate,
)
from app.tasks.email_tasks import send_notification_email

router = APIRouter(prefix="/cfp", tags=["CFP"])

REVIEWER_ROLES = (UserRole.admin, UserRole.moderator, UserRole.staff)


@router.post("/submissions", response_model=CFPSubmissionRead)
async def create_submission(
    submission_in: CFPSubmissionCreate,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not current_user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication requise")

    submission = CFPSubmission(
        speaker_id=current_user.id,
        title=submission_in.title,
        description=submission_in.description,
        topic=submission_in.topic,
        level=submission_in.level,
        format=submission_in.format,
    )
    db.add(submission)
    await db.commit()
    await db.refresh(submission)
    return submission


@router.get("/submissions", response_model=list[CFPSubmissionDetail])
async def list_submissions(
    status_filter: SubmissionStatus | None = Query(None, alias="status"),
    current_user=Depends(require_role(*REVIEWER_ROLES)),
    db: AsyncSession = Depends(get_db),
):
    query = select(CFPSubmission).options(selectinload(CFPSubmission.speaker))
    if status_filter:
        query = query.where(CFPSubmission.status == status_filter)
    result = await db.execute(query.order_by(CFPSubmission.created_at.desc()))
    return result.scalars().all()


@router.get("/submissions/{submission_id}", response_model=CFPSubmissionDetail)
async def get_submission(
    submission_id: int,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(CFPSubmission).options(selectinload(CFPSubmission.speaker)).where(CFPSubmission.id == submission_id)
    )
    submission = result.scalar_one_or_none()
    if not submission:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Soumission introuvable")

    is_owner = submission.speaker_id == current_user.id
    is_reviewer = current_user.role in REVIEWER_ROLES
    if not (is_owner or is_reviewer):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Accès refusé")

    if not is_reviewer:
        # Le speaker voit sa proposition, mais pas la note interne des reviewers.
        return CFPSubmissionDetail.model_validate(CFPSubmissionRead.model_validate(submission).model_dump())
    return submission


@router.patch("/submissions/{submission_id}", response_model=CFPSubmissionRead)
async def update_submission(
    submission_id: int,
    submission_in: CFPSubmissionUpdate,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    submission = await db.get(CFPSubmission, submission_id)
    if not submission:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Soumission introuvable")

    if submission.speaker_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Accès refusé")

    if submission.status != SubmissionStatus.submitted:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Soumission déjà en revue, modification impossible",
        )

    for field, value in submission_in.model_dump(exclude_unset=True).items():
        setattr(submission, field, value)

    await db.commit()
    await db.refresh(submission)
    return submission


@router.patch(
    "/submissions/{submission_id}/topic",
    response_model=CFPSubmissionDetail,
    summary="Changer la thématique d'une proposition (équipe)",
    description="Le titre et le contenu restent ceux du speaker, qui n'est pas prévenu.",
)
async def update_submission_topic(
    submission_id: int,
    topic_update: CFPTopicUpdate,
    current_user=Depends(require_role(*REVIEWER_ROLES)),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(CFPSubmission).options(selectinload(CFPSubmission.speaker)).where(CFPSubmission.id == submission_id)
    )
    submission = result.scalar_one_or_none()
    if not submission:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Soumission introuvable")
    if not (await db.execute(select(Topic.id).where(Topic.slug == topic_update.topic))).first():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Thématique inconnue")

    submission.topic = topic_update.topic
    # Déjà au programme : la session suit.
    await db.execute(
        update(Session)
        .where(
            Session.title == submission.title,
            Session.speaker_id.in_(select(Speaker.id).where(Speaker.user_id == submission.speaker_id)),
        )
        .values(topic=topic_update.topic)
        .execution_options(synchronize_session="fetch")
    )
    await db.commit()
    return submission


@router.patch("/submissions/{submission_id}/status", response_model=CFPSubmissionDetail)
async def update_submission_status(
    submission_id: int,
    status_update: CFPSubmissionStatusUpdate,
    background_tasks: BackgroundTasks,
    current_user=Depends(require_role(*REVIEWER_ROLES)),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(CFPSubmission).options(selectinload(CFPSubmission.speaker)).where(CFPSubmission.id == submission_id)
    )
    submission = result.scalar_one_or_none()
    if not submission:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Soumission introuvable")

    # La note interne peut être enregistrée seule, sans changer le statut.
    if "review_comment" in status_update.model_fields_set:
        submission.review_comment = status_update.review_comment or None

    status_changed = status_update.status is not None and submission.status != status_update.status
    if status_changed:
        submission.status = status_update.status

    await db.commit()
    # Acceptation et refus : l'admin envoie le courrier type quand il le décide (admin_emails.py).
    if status_changed and submission.status not in (SubmissionStatus.accepted, SubmissionStatus.rejected):
        send_notification_email(
            background_tasks,
            recipient=submission.speaker.email,
            subject=f"Statut CFP mis à jour : {submission.status.value}",
            message=f"Votre proposition '{submission.title}' a changé de statut vers {submission.status.value}.",
        )
    return submission