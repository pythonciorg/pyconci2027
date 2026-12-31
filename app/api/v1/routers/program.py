from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from app.api.v1.deps import require_role
from app.db.session import get_db
from app.models.room import Room
from app.models.session import Session
from app.models.user import UserRole
from app.schemas.program import ProgramSessionRead, RoomCreate, RoomRead, RoomUpdate, SessionCreate, SessionRead, SessionSpeaker, SessionUpdate
from app.services.translation_service import auto_translate_and_store
router = APIRouter(prefix="/program", tags=["Programme"])

PROGRAM_EDITORS = (UserRole.admin, UserRole.staff)


@router.get("/rooms", response_model=list[RoomRead])
async def list_rooms(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Room).order_by(Room.name))
    return result.scalars().all()


@router.put("/rooms/{room_id}", response_model=RoomRead)
async def update_room(
    room_id: int,
    room_in: RoomUpdate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_role(*PROGRAM_EDITORS)),
):
    room = await db.get(Room, room_id)
    if not room:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Salle introuvable")
    if room_in.name and room_in.name != room.name:
        existing = await db.execute(select(Room).filter_by(name=room_in.name))
        if existing.scalar_one_or_none():
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Salle déjà existante")
    for field, value in room_in.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(room, field, value)
    await db.commit()
    await db.refresh(room)
    return room


@router.delete("/rooms/{room_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_room(
    room_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_role(*PROGRAM_EDITORS)),
):
    room = await db.get(Room, room_id)
    if not room:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Salle introuvable")
    used = await db.execute(select(func.count(Session.id)).where(Session.room_id == room_id))
    if used.scalar_one():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cette salle contient des sessions : déplacez-les ou supprimez-les d'abord",
        )
    await db.delete(room)
    await db.commit()


@router.post("/rooms", response_model=RoomRead)
async def create_room(room_in: RoomCreate, db: AsyncSession = Depends(get_db), current_user=Depends(require_role(UserRole.admin, UserRole.staff))):
    existing = await db.execute(select(Room).filter_by(name=room_in.name))
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Salle déjà existante")
    room = Room(name=room_in.name, capacity=room_in.capacity)
    db.add(room)
    await db.commit()
    await db.refresh(room)
    return room


@router.post("/sessions", response_model=SessionRead)
async def create_session(session_in: SessionCreate, db: AsyncSession = Depends(get_db), current_user=Depends(require_role(UserRole.admin, UserRole.staff))):
    if session_in.end_at <= session_in.start_at:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="La fin doit être après le début")
    overlap_query = select(Session.id).where(
        Session.room_id == session_in.room_id,
        Session.start_at < session_in.end_at,
        Session.end_at > session_in.start_at,
    )
    overlapping = await db.execute(overlap_query)
    if overlapping.first():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Chevauchement horaire dans la salle")

    session = Session(
        title=session_in.title,
        description=session_in.description,
        room_id=session_in.room_id,
        start_at=session_in.start_at,
        end_at=session_in.end_at,
        topic=session_in.topic,
        level=session_in.level,
        speaker_id=session_in.speaker_id,
    )
    db.add(session)
    await db.commit()
    await db.refresh(session)
    await auto_translate_and_store(
        db,
        entity_type="session",
        entity_id=session.id,
        fields={
            "title": session.title,
            "description": session.description or "",
            "topic": session.topic or "",
            "level": session.level or "",
        },
    )
    return session


@router.put("/sessions/{session_id}", response_model=SessionRead)
async def update_session(
    session_id: int,
    session_in: SessionUpdate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_role(*PROGRAM_EDITORS)),
):
    session = await db.get(Session, session_id)
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session introuvable")

    # On vérifie le créneau final avant de toucher à la session.
    changes = session_in.model_dump(exclude_unset=True)
    room_id = changes.get("room_id") or session.room_id
    start_at = changes.get("start_at") or session.start_at
    end_at = changes.get("end_at") or session.end_at

    if end_at <= start_at:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="La fin doit être après le début")

    overlapping = await db.execute(
        select(Session.id).where(
            Session.id != session.id,
            Session.room_id == room_id,
            Session.start_at < end_at,
            Session.end_at > start_at,
        )
    )
    if overlapping.first():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Chevauchement horaire dans la salle")

    for field, value in changes.items():
        setattr(session, field, value)
    await db.commit()
    await db.refresh(session)
    await auto_translate_and_store(
        db,
        entity_type="session",
        entity_id=session.id,
        fields={
            "title": session.title,
            "description": session.description or "",
            "topic": session.topic or "",
            "level": session.level or "",
        },
    )
    return session


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_session(
    session_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_role(*PROGRAM_EDITORS)),
):
    session = await db.get(Session, session_id)
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session introuvable")
    await db.delete(session)
    await db.commit()


@router.get("", response_model=list[ProgramSessionRead])
async def list_sessions(
    day: str | None = Query(None),
    topic: str | None = Query(None),
    level: str | None = Query(None),
    room_id: int | None = Query(None),
    db: AsyncSession = Depends(get_db),
):
    query = select(Session).options(selectinload(Session.speaker)).order_by(Session.start_at, Session.room_id)
    if day:
        query = query.where(func.date(Session.start_at) == day)
    if topic:
        query = query.where(Session.topic == topic)
    if level:
        query = query.where(Session.level == level)
    if room_id:
        query = query.where(Session.room_id == room_id)
    result = await db.execute(query)
    return [
        ProgramSessionRead(
            **SessionRead.model_validate(session).model_dump(),
            speaker=SessionSpeaker.model_validate(session.speaker)
            if session.speaker and session.speaker.is_published
            else None,
        )
        for session in result.scalars()
    ]
