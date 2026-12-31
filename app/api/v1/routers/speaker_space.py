"""Espace speaker : accessible avec le lien personnel reçu par email, sans compte.

GET /espace-speaker/{token} affiche la page ; les autres routes sont celles qu'elle appelle.
"""
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile, status
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.limiter import limiter
from app.db.session import get_db
from app.models.speaker import Speaker
from app.schemas.speaker import SpeakerProfile, SpeakerProfileUpdate
from app.services.speaker_service import save_photo, save_presentation

router = APIRouter(prefix="/espace-speaker", tags=["Espace speaker"])

_PAGE = Path(__file__).resolve().parents[3] / "templates" / "speaker_space.html"
_HEADERS = {
    # Le lien contient le jeton d'accès : il ne doit fuiter ni par le référent, ni par un cache.
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
    "X-Robots-Tag": "noindex",
    "X-Frame-Options": "DENY",
}


async def _speaker(token: str, db: AsyncSession = Depends(get_db)) -> Speaker:
    speaker = (await db.execute(select(Speaker).where(Speaker.access_token == token))).scalar_one_or_none()
    if not speaker:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lien invalide : demandez-en un nouveau à l'organisation")
    return speaker


@router.get("/{token}", response_class=HTMLResponse, include_in_schema=False)
async def speaker_page(token: str):
    return HTMLResponse(_PAGE.read_text(encoding="utf-8"), headers=_HEADERS)


@router.get("/{token}/profile", response_model=SpeakerProfile, summary="Lire son profil")
async def read_profile(speaker: Speaker = Depends(_speaker)):
    return speaker


@router.put("/{token}/profile", response_model=SpeakerProfile, summary="Modifier son profil")
async def update_profile(
    profile: SpeakerProfileUpdate, speaker: Speaker = Depends(_speaker), db: AsyncSession = Depends(get_db)
):
    for field, value in profile.model_dump(exclude_unset=True).items():
        setattr(speaker, field, value)
    await db.commit()
    return speaker


@router.post("/{token}/photo", response_model=SpeakerProfile, summary="Déposer sa photo (JPEG, PNG ou WebP, 5 Mo)")
@limiter.limit("60/hour")
async def upload_photo(
    request: Request, file: UploadFile, speaker: Speaker = Depends(_speaker), db: AsyncSession = Depends(get_db)
):
    await save_photo(speaker, file, db)
    return speaker


@router.post(
    "/{token}/presentation", response_model=SpeakerProfile, summary="Déposer sa présentation (PDF, PPTX, PPT ou ODP, 20 Mo)"
)
@limiter.limit("60/hour")
async def upload_presentation(
    request: Request, file: UploadFile, speaker: Speaker = Depends(_speaker), db: AsyncSession = Depends(get_db)
):
    await save_presentation(speaker, file, db)
    return speaker
