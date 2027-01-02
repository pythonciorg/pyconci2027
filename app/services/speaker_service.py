"""Profils des speakers : lien personnel, photo et présentation."""
import io
import secrets
from pathlib import Path

from fastapi import HTTPException, UploadFile, status
from PIL import Image, ImageOps
from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.core.config import get_settings
from app.core.security import get_password_hash
from app.models.cfp_submission import CFPSubmission, SubmissionStatus
from app.models.session import Session
from app.models.speaker import Speaker
from app.models.topic import Topic
from app.models.user import User, UserRole
from app.schemas.speaker import Talk, TalkCreate

MAX_PHOTO_SIZE = 5 * 1024 * 1024
MAX_PRESENTATION_SIZE = 20 * 1024 * 1024
MAX_PHOTO_PIXELS = 40_000_000
PHOTO_SIDE = 1000
# Extension acceptée -> premiers octets attendus.
PRESENTATION_TYPES = {
    ".pdf": b"%PDF",
    ".pptx": b"PK\x03\x04",
    ".odp": b"PK\x03\x04",
    ".ppt": b"\xd0\xcf\x11\xe0",
}


def ensure_access_token(speaker: Speaker) -> None:
    if not speaker.access_token:
        speaker.access_token = secrets.token_urlsafe(32)


def speaker_link(speaker: Speaker) -> str:
    return f"{get_settings().public_api_url.rstrip('/')}/espace-speaker/{speaker.access_token}"


async def find_speaker(user: User, db: AsyncSession) -> Speaker | None:
    """Profil relié au compte, sinon profil ajouté par l'admin avec la même adresse email.

    L'adresse suffit : la connexion exige un code envoyé à cette adresse.
    """
    result = await db.execute(
        select(Speaker)
        .where(
            or_(
                Speaker.user_id == user.id,
                and_(Speaker.user_id.is_(None), func.lower(Speaker.email) == user.email.lower()),
            )
        )
        .order_by(Speaker.user_id.is_(None), Speaker.id)
        .limit(1)
    )
    return result.scalar_one_or_none()


async def is_speaker(user: User, db: AsyncSession) -> bool:
    """A un profil speaker, ou une proposition acceptée dont le profil n'est pas encore créé."""
    if await find_speaker(user, db):
        return True
    accepted = select(CFPSubmission.id).where(
        CFPSubmission.speaker_id == user.id, CFPSubmission.status == SubmissionStatus.accepted
    )
    return (await db.execute(accepted.limit(1))).first() is not None


async def ensure_speaker_for_user(user: User, db: AsyncSession) -> Speaker:
    """Profil d'un speaker accepté. Masqué du site tant que l'admin ne l'a pas publié."""
    speaker = await find_speaker(user, db)
    if not speaker:
        speaker = Speaker(user_id=user.id, name=user.full_name or user.email.split("@")[0], is_published=False)
        try:
            async with db.begin_nested():
                db.add(speaker)
        except IntegrityError:
            # Une autre requête du même compte vient de créer le profil.
            speaker = (await db.execute(select(Speaker).where(Speaker.user_id == user.id))).scalar_one()
    speaker.user_id = user.id
    if not speaker.email:
        speaker.email = user.email
    ensure_access_token(speaker)
    await db.flush()
    return speaker


async def talks_by_speaker(speakers: list[Speaker], db: AsyncSession) -> dict[int, list[Talk]]:
    """Sessions au programme, puis propositions acceptées qui n'y sont pas encore."""
    talks: dict[int, list[Talk]] = {speaker.id: [] for speaker in speakers}
    sessions = await db.execute(select(Session).where(Session.speaker_id.in_(talks)).order_by(Session.start_at))
    for session in sessions.scalars():
        talks[session.speaker_id].append(Talk.model_validate(session))

    by_user = {speaker.user_id: speaker.id for speaker in speakers if speaker.user_id}
    submissions = await db.execute(
        select(CFPSubmission)
        .where(CFPSubmission.speaker_id.in_(by_user), CFPSubmission.status == SubmissionStatus.accepted)
        .order_by(CFPSubmission.id)
    )
    for submission in submissions.scalars():
        known = talks[by_user[submission.speaker_id]]
        planned = next((talk for talk in known if talk.title == submission.title), None)
        if planned:
            planned.format = submission.format.value
        else:
            known.append(Talk.model_validate(submission))
    return talks


async def add_talk(speaker: Speaker, talk: TalkCreate, db: AsyncSession) -> CFPSubmission:
    """Sujet ajouté par l'admin (candidature tardive, invité) : une proposition déjà acceptée.

    Une proposition appartient à un compte. S'il n'existe pas, il est créé avec un mot de passe
    inconnu : le speaker peut en choisir un avec « mot de passe oublié ».
    """
    if not (await db.execute(select(Topic.id).where(Topic.slug == talk.topic))).first():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Thématique inconnue")
    if not speaker.user_id:
        if not speaker.email:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="Ajoutez d'abord l'adresse email de ce speaker"
            )
        user = (
            await db.execute(select(User).where(func.lower(User.email) == speaker.email.lower()).order_by(User.id))
        ).scalars().first()
        if not user:
            user = User(
                email=speaker.email,
                full_name=speaker.name,
                hashed_password=get_password_hash(secrets.token_urlsafe(32)),
                role=UserRole.participant,
            )
            db.add(user)
            await db.flush()
        elif (await db.execute(select(Speaker.id).where(Speaker.user_id == user.id))).first():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="Un autre speaker utilise déjà cette adresse email"
            )
        speaker.user_id = user.id
    submission = CFPSubmission(
        speaker_id=speaker.user_id, status=SubmissionStatus.accepted, **{**talk.model_dump(), "format": talk.format.value}
    )
    db.add(submission)
    await db.commit()
    return submission


def file_path(name: str) -> Path:
    return Path(get_settings().upload_dir) / name


def delete_file(name: str | None) -> None:
    if name:
        file_path(name).unlink(missing_ok=True)


def _write(name: str, content: bytes) -> None:
    path = file_path(name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


async def _read_limited(upload: UploadFile, limit: int) -> bytes:
    content = await upload.read(limit + 1)
    if len(content) > limit:
        raise HTTPException(
            status_code=413,
            detail=f"Fichier trop volumineux ({limit // (1024 * 1024)} Mo maximum)",
        )
    if not content:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Fichier vide")
    return content


def _normalize_photo(content: bytes) -> bytes:
    """Réencode la photo en JPEG : vérifie que c'en est une et retire la position GPS."""
    with Image.open(io.BytesIO(content), formats=("JPEG", "PNG", "WEBP")) as image:
        if image.width * image.height > MAX_PHOTO_PIXELS:
            raise ValueError("image trop grande")
        photo = ImageOps.exif_transpose(image).convert("RGBA")
    photo.thumbnail((PHOTO_SIDE, PHOTO_SIDE))
    background = Image.new("RGB", photo.size, "white")
    background.paste(photo, mask=photo.getchannel("A"))
    output = io.BytesIO()
    background.save(output, "JPEG", quality=88)
    return output.getvalue()


async def save_photo(speaker: Speaker, upload: UploadFile, db: AsyncSession) -> None:
    content = await _read_limited(upload, MAX_PHOTO_SIZE)
    try:
        photo = await run_in_threadpool(_normalize_photo, content)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Photo illisible : envoyez une image JPEG, PNG ou WebP"
        )
    previous = speaker.photo_file
    name = f"photo-{secrets.token_hex(16)}.jpg"
    await run_in_threadpool(_write, name, photo)
    speaker.photo_file = name
    # Le nom change à chaque envoi : les navigateurs n'affichent pas l'ancienne photo.
    speaker.photo_url = f"{get_settings().public_api_url.rstrip('/')}/speakers/{speaker.id}/photo?v={name[6:-4]}"
    await db.commit()
    delete_file(previous)


async def save_presentation(speaker: Speaker, upload: UploadFile, db: AsyncSession) -> None:
    original = Path((upload.filename or "").replace("\\", "/")).name
    suffix = Path(original).suffix.lower()
    if suffix not in PRESENTATION_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Format non accepté : envoyez un PDF, PPTX, PPT ou ODP"
        )
    content = await _read_limited(upload, MAX_PRESENTATION_SIZE)
    if not content.startswith(PRESENTATION_TYPES[suffix]):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Le contenu du fichier ne correspond pas à son format"
        )
    previous = speaker.presentation_file
    name = f"presentation-{secrets.token_hex(16)}{suffix}"
    await run_in_threadpool(_write, name, content)
    speaker.presentation_file = name
    speaker.presentation_name = original[-255:]
    await db.commit()
    delete_file(previous)
