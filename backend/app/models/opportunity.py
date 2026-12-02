from datetime import datetime
from enum import Enum

from sqlalchemy import Column, DateTime, Enum as SqlEnum, ForeignKey, Integer, Numeric, String
from sqlalchemy.orm import relationship

from app.core.database import Base


class OpportunityStage(str, Enum):
    QUALIFICATION = "qualification"
    PROPOSAL = "proposal"
    NEGOTIATION = "negotiation"
    WON = "won"
    LOST = "lost"


class Opportunity(Base):
    __tablename__ = "opportunities"

    id = Column(Integer, primary_key=True)
    name = Column(String(255), nullable=False)
    amount = Column(Numeric(12, 2), nullable=True)
    stage = Column(SqlEnum(OpportunityStage), default=OpportunityStage.QUALIFICATION, nullable=False)
    probability = Column(Integer, default=0, nullable=False)
    expected_close_date = Column(DateTime, nullable=True)
    source = Column(String(100), nullable=True, index=True)
    lost_reason = Column(String(255), nullable=True)
    solution_type = Column(String(40), nullable=True, index=True)
    oem_vendor = Column(String(120), nullable=True, index=True)
    sku_reference = Column(String(120), nullable=True)
    license_seats = Column(Integer, nullable=True)
    contract_term_months = Column(Integer, nullable=True)
    renewal_date = Column(DateTime, nullable=True, index=True)
    tender_due_date = Column(DateTime, nullable=True, index=True)
    quote_reference = Column(String(120), nullable=True)
    gross_margin_percent = Column(Numeric(5, 2), nullable=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=True)
    contact_id = Column(Integer, ForeignKey("contacts.id"), nullable=True)
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    company = relationship("Company", back_populates="opportunities")
