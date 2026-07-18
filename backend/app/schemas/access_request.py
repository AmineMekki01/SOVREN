from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class AccessRequestCreate(BaseModel):
    """Submitted from the public site by a prospective customer."""

    company: str = Field(min_length=1, max_length=200)
    full_name: str = Field(min_length=1, max_length=200)
    email: EmailStr
    job_title: str | None = Field(default=None, max_length=200)
    message: str | None = Field(default=None, max_length=2000)
    locale: Literal["fr", "en"] = "fr"


class AccessRequestAck(BaseModel):
    """Deliberately returns nothing about the stored record - this is a public
    endpoint, so it confirms receipt and nothing more."""

    received: bool = True


AccessRequestStatus = Literal["new", "contacted", "provisioned", "declined"]


class AccessRequestOut(BaseModel):
    """Full record - only ever returned to Sovren staff."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    company: str
    full_name: str
    email: str
    job_title: str | None
    message: str | None
    locale: str
    status: AccessRequestStatus
    created_at: datetime


class AccessRequestStatusUpdate(BaseModel):
    status: AccessRequestStatus
