from sqlalchemy import Column, Integer, String

from app.core.database import Base


class EmployeeIdSequence(Base):
    __tablename__ = "employee_id_sequences"

    prefix = Column(String(3), primary_key=True)
    year = Column(Integer, primary_key=True)
    next_value = Column(Integer, nullable=False, default=1)
