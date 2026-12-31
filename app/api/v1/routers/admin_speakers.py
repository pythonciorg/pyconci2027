from fastapi import APIRouter, Depends, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import require_role
from app.db.session import get_db
from app.models.cfp_submission import CFPSubmission, SubmissionStatus
from app.models.speaker import Speaker
from app.models.user import User, UserRole
from app.schemas.cfp import CFPSubmissionRead
from app.schemas.speaker import AdminSpeakerRead, Speaker as SpeakerSchema, TalkCreate
from app.services.speaker_service import (
    add_talk,
    ensure_access_token,
    ensure_speaker_for_user,
    file_path,
    save_photo,
    save_presentation,
    speaker_link,
    talks_by_speaker,
)

router = APIRouter(prefix="/admin/speakers", tags=["Admin - Speakers"])


async def _get(speaker_id: int, db: AsyncSession) -> Speaker:
    speaker = await db.get(Speaker, speaker_id)
    if not speaker:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Speaker non trouvé")
    return speaker


@router.get("", response_model=list[AdminSpeakerRead], summary="Lister tous les speakers, même masqués du site")
async def list_speakers(db: AsyncSession = Depends(get_db), _user=Depends(require_role(UserRole.admin, UserRole.staff))):
    speakers = (await db.execute(select(Speaker).order_by(Speaker.name, Speaker.id))).scalars().all()
    for speaker in speakers:
        ensure_access_token(speaker)
    await db.commit()
    talks = await talks_by_speaker(speakers, db)
    return [
        AdminSpeakerRead(
            **SpeakerSchema.model_validate(speaker).model_dump(),
            email=speaker.email,
            is_published=speaker.is_published,
            presentation_name=speaker.presentation_name,
            presentation_url=speaker.presentation_url,
            info_emailed_at=speaker.info_emailed_at,
            link=speaker_link(speaker),
            talks=talks[speaker.id],
        )
        for speaker in speakers
    ]


@router.post(
    "/import-accepted",
    summary="Créer les profils des speakers acceptés au CFP",
    description="Sans effet pour ceux qui ont déjà un profil. Les profils créés sont masqués du site.",
)
async def import_accepted(db: AsyncSession = Depends(get_db), _user=Depends(require_role(UserRole.admin))):
    users = (
        await db.execute(
            select(User).where(
                User.id.in_(select(CFPSubmission.speaker_id).where(CFPSubmission.status == SubmissionStatus.accepted)),
                User.id.notin_(select(Speaker.user_id).where(Speaker.user_id.is_not(None))),
            )
        )
    ).scalars().all()
    for user in users:
        await ensure_speaker_for_user(user, db)
    await db.commit()
    return {"created": len(users)}


@router.post(
    "/{speaker_id}/talks",
    response_model=CFPSubmissionRead,
    status_code=status.HTTP_201_CREATED,
    summary="Ajouter le sujet d'un speaker (candidature tardive, invité)",
    description="Crée une proposition déjà acceptée. Aucun email n'est envoyé.",
)
async def create_talk(
    speaker_id: int,
    talk: TalkCreate,
    db: AsyncSession = Depends(get_db),
    _user=Depends(require_role(UserRole.admin)),
):
    return await add_talk(await _get(speaker_id, db), talk, db)


@router.post("/{speaker_id}/photo", response_model=SpeakerSchema, summary="Déposer la photo d'un speaker")
async def upload_photo(
    speaker_id: int,
    file: UploadFile,
    db: AsyncSession = Depends(get_db),
    _user=Depends(require_role(UserRole.admin)),
):
    speaker = await _get(speaker_id, db)
    await save_photo(speaker, file, db)
    return speaker


@router.post("/{speaker_id}/presentation", response_model=SpeakerSchema, summary="Déposer la présentation d'un speaker")
async def upload_presentation(
    speaker_id: int,
    file: UploadFile,
    db: AsyncSession = Depends(get_db),
    _user=Depends(require_role(UserRole.admin)),
):
    speaker = await _get(speaker_id, db)
    await save_presentation(speaker, file, db)
    return speaker


@router.get("/{speaker_id}/presentation", summary="Télécharger la présentation d'un speaker", response_class=FileResponse)
async def download_presentation(
    speaker_id: int,
    db: AsyncSession = Depends(get_db),
    _user=Depends(require_role(UserRole.admin, UserRole.staff)),
):
    speaker = await _get(speaker_id, db)
    if not speaker.presentation_file or not file_path(speaker.presentation_file).is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Aucun fichier déposé")
    # Toujours en téléchargement : le fichier vient de l'extérieur.
    return FileResponse(
        file_path(speaker.presentation_file),
        filename=speaker.presentation_name,
        media_type="application/octet-stream",
        headers={"X-Content-Type-Options": "nosniff"},
    )
