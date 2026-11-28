from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import Date, DateTime, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from database import Base


def utcnow():
    return datetime.now(timezone.utc)


class Claim(Base):
    __tablename__ = "claims"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    client_name: Mapped[str] = mapped_column(String(150), index=True)
    project_name: Mapped[str] = mapped_column(String(150))
    expense_title: Mapped[str] = mapped_column(String(150))
    merchant: Mapped[str] = mapped_column(String(150))
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    currency: Mapped[str] = mapped_column(String(3))
    category: Mapped[str] = mapped_column(String(150))
    expense_date: Mapped[date] = mapped_column(Date)
    contract_clause: Mapped[str] = mapped_column(String(250))
    contract_excerpt: Mapped[str] = mapped_column(Text)
    justification: Mapped[str] = mapped_column(Text)
    receipt_reference: Mapped[str] = mapped_column(String(250))
    eligibility: Mapped[str] = mapped_column(String(24))
    status: Mapped[str] = mapped_column(String(24), index=True)
    source: Mapped[str] = mapped_column(String(24))
    due_date: Mapped[date | None] = mapped_column(Date)
    response_comment: Mapped[str | None] = mapped_column(Text)
    response_decision: Mapped[str | None] = mapped_column(String(24))
    share_token: Mapped[str | None] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    version: Mapped[int] = mapped_column(Integer, default=1)
    __mapper_args__ = {"version_id_col": version}
