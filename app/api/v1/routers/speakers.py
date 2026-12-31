from typing import Annotated, List

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import get_current_user, require_role
from app.db.session import get_db
from app.models.session import Session
from app.models.speaker import Speaker
from app.models.user import UserRole
from app.schemas.speaker import SpeakerCreate, SpeakerPublic, SpeakerUpdate, Speaker as SpeakerSchema
from app.services.speaker_service import delete_file, file_path, talks_by_speaker
from app.services.translation_service import auto_translate_and_store
router = APIRouter(prefix="/speakers", tags=["Speakers"])


async def _public(speakers: list[Speaker], db: AsyncSession) -> list[SpeakerPublic]:
    talks = await talks_by_speaker(speakers, db)
    return [SpeakerPublic.model_validate(s).model_copy(update={"talks": talks[s.id]}) for s in speakers]


@router.get("/", response_model=List[SpeakerPublic])
async def lister_speakers(db: Annotated[AsyncSession, Depends(get_db)]):
    result = await db.execute(select(Speaker).where(Speaker.is_published).order_by(Speaker.id))
    return await _public(result.scalars().all(), db)


@router.get("/{speaker_id}", response_model=SpeakerPublic)
async def get_speaker(speaker_id: int, db: Annotated[AsyncSession, Depends(get_db)]):
    speaker = await db.get(Speaker, speaker_id)
    if not speaker or not speaker.is_published:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Speaker non trouvé")
    return (await _public([speaker], db))[0]


@router.get("/{speaker_id}/photo", response_class=FileResponse, summary="Photo du speaker (adresse donnée par photo_url)")
async def get_speaker_photo(speaker_id: int, db: Annotated[AsyncSession, Depends(get_db)], v: str = ""):
    speaker = await db.get(Speaker, speaker_id)
    name = speaker.photo_file if speaker else None
    # Un speaker masqué n'est visible qu'avec l'adresse exacte de sa photo.
    if not name or not (speaker.is_published or name == f"photo-{v}.jpg") or not file_path(name).is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Photo non trouvée")
    return FileResponse(file_path(name), media_type="image/jpeg", headers={"Cache-Control": "public, max-age=86400"})


@router.post("/", response_model=SpeakerSchema, status_code=status.HTTP_201_CREATED)
async def creer_speaker(
    speaker_in: SpeakerCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    _user=Depends(require_role(UserRole.admin)),
):
    speaker = Speaker(**speaker_in.model_dump())
    db.add(speaker)
    await db.commit()
    await db.refresh(speaker)
    await auto_translate_and_store(
        db,
        entity_type="speaker",
        entity_id=speaker.id,
        fields={
            "bio": speaker.bio or "",
        },
    )
    return speaker


@router.put("/{speaker_id}", response_model=SpeakerSchema)
async def modifier_speaker(
    speaker_id: int,
    speaker_in: SpeakerUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    _user=Depends(require_role(UserRole.admin)),
):
    speaker = await db.get(Speaker, speaker_id)
    if not speaker:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Speaker non trouvé")

    for champ, valeur in speaker_in.model_dump(exclude_unset=True).items():
        if valeur is None and champ in ("name", "is_published"):
            continue
        setattr(speaker, champ, valeur)

    await db.commit()
    await db.refresh(speaker)
    return speaker


@router.delete("/{speaker_id}", status_code=status.HTTP_204_NO_CONTENT)
async def supprimer_speaker(
    speaker_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    _user=Depends(require_role(UserRole.admin)),
):
    speaker = await db.get(Speaker, speaker_id)
    if not speaker:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Speaker non trouvé")

    sessions = await db.execute(select(func.count(Session.id)).where(Session.speaker_id == speaker_id))
    if sessions.scalar_one():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Ce speaker est au programme : retirez-le d'abord de ses sessions",
        )
    files = (speaker.photo_file, speaker.presentation_file)
    await db.delete(speaker)
    await db.commit()
    for name in files:
        delete_file(name)