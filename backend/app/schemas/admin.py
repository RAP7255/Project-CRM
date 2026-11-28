from datetime import datetime

from pydantic import BaseModel, Field

from app.models.user import UserRole


class TeamCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    department: str | None = Field(default=None, max_length=120)


class TeamUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    department: str | None = Field(default=None, max_length=120)


class TeamResponse(BaseModel):
    id: int
    name: str
    department: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


class AdminUserCreate(BaseModel):
    email: str = Field(min_length=5, max_length=255)
    full_name: str = Field(min_length=2, max_length=255)
    password: str = Field(min_length=8, max_length=128)
    role: str = UserRole.SALES_REPRESENTATIVE
    team_id: int | None = None
    manager_id: int | None = None


class AdminUserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=255)
    role: str | None = None
    team_id: int | None = None
    manager_id: int | None = None
    is_active: bool | None = None


class AdminUserResponse(BaseModel):
    id: int
    email: str
    full_name: str
    role: str
    is_active: bool
    team_id: int | None
    manager_id: int | None
    created_at: datetime

    model_config = {"from_attributes": True}
