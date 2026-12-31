from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text, true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class Speaker(Base):
    __tablename__ = "speakers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True, unique=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    bio: Mapped[str | None] = mapped_column(Text, nullable=True)
    photo_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    social_links: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Privé : jamais renvoyé par les routes publiques.
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Un speaker accepté au CFP reste masqué du site jusqu'à ce que l'admin le publie.
    is_published: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=true())
    # Jeton du lien personnel vers l'espace speaker : il donne accès au profil sans compte.
    access_token: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True, index=True)
    # Fichiers dans UPLOAD_DIR.
    photo_file: Mapped[str | None] = mapped_column(String(100), nullable=True)
    presentation_file: Mapped[str | None] = mapped_column(String(100), nullable=True)
    presentation_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Lien vers une présentation en ligne (Google Slides, Canva…), à la place ou en plus du fichier.
    presentation_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    info_emailed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    user: Mapped[Optional["User"]] = relationship("User", back_populates="speaker_profile")
    sessions: Mapped[list["Session"]] = relationship("Session", back_populates="speaker")
