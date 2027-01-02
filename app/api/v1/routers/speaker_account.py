"""Espace speaker depuis un compte connecté. Le compte désigne le profil : aucun identifiant à fournir."""
from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import get_current_user
from app.core.limiter import limiter
from app.db.session import get_db
from app.models.speaker import Speaker
from app.models.user import User
from app.schemas.speaker import SpeakerProfile, SpeakerProfileUpdate
from app.services.speaker_service import ensure_speaker_for_user, is_speaker, save_photo, save_presentation

router = APIRouter(
    prefix="/speaker",
    tags=["Speaker connecté"],
    responses={403: {"description": "Ce compte n'est pas celui d'un speaker"}},
)


async def _my_speaker(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> Speaker:
    if not await is_speaker(user, db):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Ce compte n'est pas celui d'un speaker")
    speaker = await ensure_speaker_for_user(user, db)
    await db.commit()
    return speaker


@router.get("/profile", response_model=SpeakerProfile, summary="Lire son profil speaker")
async def read_profile(speaker: Speaker = Depends(_my_speaker)):
    return speaker


@router.put(
    "/profile",
    response_model=SpeakerProfile,
    summary="Modifier son profil speaker",
    description="name est obligatoire. Un champ absent n'est pas modifié ; un champ à null est vidé.",
)
async def update_profile(
    profile: SpeakerProfileUpdate, speaker: Speaker = Depends(_my_speaker), db: AsyncSession = Depends(get_db)
):
    for field, value in profile.model_dump(exclude_unset=True).items():
        setattr(speaker, field, value)
    await db.commit()
    return speaker


@router.post("/photo", response_model=SpeakerProfile, summary="Déposer sa photo (JPEG, PNG ou WebP, 5 Mo)")
@limiter.limit("60/hour")
async def upload_photo(
    request: Request, file: UploadFile, speaker: Speaker = Depends(_my_speaker), db: AsyncSession = Depends(get_db)
):
    await save_photo(speaker, file, db)
    return speaker


@router.post(
    "/presentation", response_model=SpeakerProfile, summary="Déposer sa présentation (PDF, PPTX, PPT ou ODP, 20 Mo)"
)
@limiter.limit("60/hour")
async def upload_presentation(
    request: Request, file: UploadFile, speaker: Speaker = Depends(_my_speaker), db: AsyncSession = Depends(get_db)
):
    await save_presentation(speaker, file, db)
    return speaker
