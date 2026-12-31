import re
import unicodedata

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import require_role
from app.db.session import get_db
from app.models.cfp_submission import CFPSubmission
from app.models.session import Session
from app.models.topic import Topic
from app.models.user import UserRole
from app.schemas.topic import TopicRead, TopicWrite

router = APIRouter(prefix="/topics", tags=["Thématiques"])


def _slug(name: str) -> str:
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", ascii_name).strip("-") or "theme"


async def _get(topic_id: int, db: AsyncSession) -> Topic:
    topic = await db.get(Topic, topic_id)
    if not topic:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Thématique introuvable")
    return topic


async def _check_name(name: str, db: AsyncSession, except_id: int | None = None) -> None:
    query = select(Topic.id).where(func.lower(Topic.name) == name.lower())
    if except_id is not None:
        query = query.where(Topic.id != except_id)
    if (await db.execute(query)).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Cette thématique existe déjà")


@router.get("", response_model=list[TopicRead], summary="Lister les thématiques")
async def list_topics(db: AsyncSession = Depends(get_db)):
    return (await db.execute(select(Topic).order_by(Topic.id))).scalars().all()


@router.post("", response_model=TopicRead, status_code=status.HTTP_201_CREATED, summary="Ajouter une thématique")
async def create_topic(
    topic_in: TopicWrite, db: AsyncSession = Depends(get_db), _user=Depends(require_role(UserRole.admin))
):
    await _check_name(topic_in.name, db)
    base = slug = _slug(topic_in.name)
    number = 2
    while (await db.execute(select(Topic.id).where(Topic.slug == slug))).first():
        slug, number = f"{base}-{number}", number + 1
    topic = Topic(slug=slug, **topic_in.model_dump())
    db.add(topic)
    await db.commit()
    return topic


@router.put("/{topic_id}", response_model=TopicRead, summary="Renommer une thématique")
async def update_topic(
    topic_id: int,
    topic_in: TopicWrite,
    db: AsyncSession = Depends(get_db),
    _user=Depends(require_role(UserRole.admin)),
):
    topic = await _get(topic_id, db)
    await _check_name(topic_in.name, db, except_id=topic_id)
    topic.name, topic.name_en = topic_in.name, topic_in.name_en
    await db.commit()
    return topic


@router.delete("/{topic_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Supprimer une thématique inutilisée")
async def delete_topic(
    topic_id: int, db: AsyncSession = Depends(get_db), _user=Depends(require_role(UserRole.admin))
):
    topic = await _get(topic_id, db)
    for model in (CFPSubmission, Session):
        if (await db.execute(select(model.id).where(model.topic == topic.slug).limit(1))).first():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cette thématique est utilisée : changez d'abord celle des propositions et des sessions concernées",
            )
    await db.delete(topic)
    await db.commit()
