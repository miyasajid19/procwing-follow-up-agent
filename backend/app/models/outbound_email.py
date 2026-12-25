from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import DB_SCHEMA, Base


class OutboundEmail(Base):
    """A record of an email simulated by this application; never delivered externally."""

    __tablename__ = "outbound_emails"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_outbound_email_idempotency_key"),
        {"schema": DB_SCHEMA},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    invoice_id: Mapped[int] = mapped_column(
        ForeignKey(f"{DB_SCHEMA}.invoices.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    recipient: Mapped[str] = mapped_column(String(320), nullable=False)
    subject: Mapped[str] = mapped_column(String(300), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    stage_name: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="simulated")
    idempotency_key: Mapped[str] = mapped_column(String(160), nullable=False)
    provider_message_id: Mapped[str] = mapped_column(
        String(80), nullable=False, unique=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    invoice = relationship("Invoice")
