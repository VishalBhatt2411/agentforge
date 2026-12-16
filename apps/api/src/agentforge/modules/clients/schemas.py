from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)]


class ClientCreate(BaseModel):
    name: Name
    notes: Annotated[str, StringConstraints(max_length=4000)] | None = None


class ClientUpdate(BaseModel):
    name: Name | None = None
    notes: Annotated[str, StringConstraints(max_length=4000)] | None = None


class ClientOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    notes: str | None
    created_at: datetime
    updated_at: datetime
