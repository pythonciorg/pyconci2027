from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class PromoCode(Base):
    """Code d'invitation : donne un billet gratuit (100 % de réduction) de sa catégorie."""

    __tablename__ = "promo_codes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(40), nullable=False, unique=True, index=True)
    label: Mapped[str | None] = mapped_column(String(150), nullable=True)
    ticket_category_id: Mapped[int] = mapped_column(ForeignKey("ticket_categories.id"), nullable=False, index=True)
    max_uses: Mapped[int] = mapped_column(Integer, nullable=False)
    # Réservé aux adresses des speakers : acceptés au CFP ou ajoutés par l'admin.
    speakers_only: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    expires_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    ticket_category: Mapped["TicketCategory"] = relationship("TicketCategory")
