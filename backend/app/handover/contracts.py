from datetime import date
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Transfer(Input):
    type: Literal["temporary", "permanent"]
    outgoing: UUID
    incoming: UUID | None = None
    starts: date
    ends: date | None = None

    @model_validator(mode="after")
    def valid(self) -> Self:
        if (
            self.outgoing == self.incoming
            or (not self.ends and self.type == "temporary")
            or (self.ends and self.ends <= self.starts)
        ):
            raise ValueError("Check participants and transfer dates")
        return self


class Draft(Input):
    digest: str = Field(pattern="^[a-f0-9]{64}$")


class Version(Input):
    seq: int = Field(gt=0, strict=True)


class Edit(Version):
    section: str
    changes: str = Field(min_length=1, max_length=1500)
    reason: str = Field(min_length=1, max_length=300)
    flag: bool = False


class Approval(Version):
    decision: Literal["confirmed", "mark_unknown"]


class Publish(Version):
    recipient: UUID
