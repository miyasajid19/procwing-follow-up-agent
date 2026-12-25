from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import DB_SCHEMA, Base

if TYPE_CHECKING:
    from app.models.customer import Customer
    from app.models.customer_reply import CustomerReply


class Invoice(Base):
    __tablename__ = "invoices"
    __table_args__ = (
        UniqueConstraint("invoice_no", name="uq_followup_invoice_no"),
        Index("ix_followup_invoice_due_start", "status", "chasing_status", "due_date"),
        Index("ix_followup_invoice_next_action", "chasing_status", "next_action_at"),
        {"schema": DB_SCHEMA},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey(f"{DB_SCHEMA}.customers.id", ondelete="CASCADE"),
        nullable=False,
    )
    invoice_no: Mapped[str] = mapped_column(String(40), nullable=False)
    invoice_date: Mapped[date] = mapped_column(Date, nullable=False)
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    amount_inr: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="overdue")
    chase_started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    chasing_status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="not_started", server_default="not_started"
    )
    current_stage: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    next_action_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    promised_payment_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    promised_amount: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 2), nullable=True
    )
    dispute_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    human_review_required: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    human_review_reason: Mapped[str | None] = mapped_column(String(200), nullable=True)

    customer: Mapped["Customer"] = relationship("Customer", back_populates="invoices")
    replies: Mapped[list["CustomerReply"]] = relationship(
        "CustomerReply",
        back_populates="invoice",
        cascade="all, delete-orphan",
    )
