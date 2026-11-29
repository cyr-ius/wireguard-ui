"""Search and sort of the paginated lists."""

from __future__ import annotations

from typing import Any, Literal

from sqlalchemy import ColumnElement, or_
from sqlmodel.sql.expression import SelectOfScalar

_ESCAPE = "\\"


def contains_text(columns: list[Any], text: str) -> ColumnElement[bool]:
    """Return a condition true when one of ``columns`` contains ``text``, ignoring case.

    ``%`` and ``_`` in ``text`` are matched literally, not as LIKE wildcards.
    """
    escaped = (
        text.replace(_ESCAPE, _ESCAPE * 2).replace("%", _ESCAPE + "%").replace("_", _ESCAPE + "_")
    )
    pattern = f"%{escaped}%"
    return or_(*(column.ilike(pattern, escape=_ESCAPE) for column in columns))


def sorted_by[T](
    query: SelectOfScalar[T], column: Any, order: Literal["asc", "desc"], tie_breaker: Any
) -> SelectOfScalar[T]:
    """Return ``query`` ordered by ``column``, then by ``tie_breaker`` for a stable paging."""
    if order == "desc":
        return query.order_by(column.desc(), tie_breaker.desc())
    return query.order_by(column.asc(), tie_breaker.asc())
