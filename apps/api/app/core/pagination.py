from __future__ import annotations

from typing import Annotated

from fastapi import Query
from pydantic import BaseModel

Limit = Annotated[int, Query(ge=1, le=200)]
Offset = Annotated[int, Query(ge=0, le=1_000_000_000)]


class Page[T](BaseModel):
    items: list[T]
    total: int
    limit: int
    offset: int
