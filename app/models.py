from datetime import date
from typing import Annotated, Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, AwareDatetime, StringConstraints

Uid = Annotated[
    str, StringConstraints(strip_whitespace=True, to_upper=True, min_length=3, max_length=64)
]
Level = Literal["STANDARD", "VIP"]
Name = Annotated[str, Field(min_length=2, max_length=150)]
Phone = Annotated[str, Field(pattern=r"^\+[0-9]{10,15}$")]
Mail = Annotated[str, Field(max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")]
Id = Annotated[int, Field(gt=0, le=9223372036854775807)]


class Form(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Customer(Form):
    full_name: Name
    phone: Phone
    birth_date: date
    email: Mail | None = None


class Lift(Form):
    name: str = Field(min_length=1, max_length=100)
    status: Literal["ACTIVE", "INACTIVE"] = "ACTIVE"


class GateChange(Form):
    lane_type: Level = "STANDARD"
    in_service: bool = True


class Gate(GateChange):
    lift_id: Id
    serial_number: str = Field(min_length=1, max_length=64)


class DocumentChange(Form):
    verification_status: Literal["PENDING", "VERIFIED", "REJECTED"] = "PENDING"
    valid_until: date | None = None


class Document(DocumentChange):
    customer_id: Id
    document_type: Literal["STUDENT_ID", "PENSION_CERTIFICATE", "DISABILITY_CERTIFICATE"]
    document_number: str = Field(min_length=1, max_length=100)


class PassIssue(Form):
    customer_id: Id
    uid: Uid
    usage_type: Literal["RIDES", "DAYS", "UNLIMITED"]
    usage_limit: int | None = Field(default=None, ge=1, le=2147483647)
    valid_from: date
    valid_until: date
    access_level: Level = "STANDARD"
    benefit_document_id: Id | None = None


class PassState(Form):
    status: Literal["ACTIVE", "SUSPENDED", "CANCELLED"]


class Reissue(Form):
    old_uid: Uid
    new_uid: Uid


class Swipe(Form):
    turnstile_id: Id
    uid: Uid
    device_event_id: UUID
    device_time: AwareDatetime


class Block(Form):
    customer_id: Id | None = None
    ski_pass_id: Id | None = None
    credential_id: Id | None = None
    reason: str = Field(min_length=1, max_length=300)
    created_by: str = Field(min_length=1, max_length=100)
    ends_at: AwareDatetime | None = None
