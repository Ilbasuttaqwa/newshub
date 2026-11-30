from math import ceil

from sqlalchemy import func, select

from ...extensions import db
from ...models import ExternalItem, Source

PAGE_SIZE = 20
MAX_SEARCH_LENGTH = 100


def _public_item_query(category: str | None = None, query: str | None = None):
    statement = (
        select(ExternalItem)
        .join(Source)
        .where(
            Source.enabled.is_(True),
            Source.permission_verified.is_(True),
            Source.robots_allowed.is_(True),
        )
    )
    count_statement = (
        select(func.count(ExternalItem.id))
        .join(Source)
        .where(
            Source.enabled.is_(True),
            Source.permission_verified.is_(True),
            Source.robots_allowed.is_(True),
        )
    )
    if category:
        statement = statement.where(ExternalItem.category == category)
        count_statement = count_statement.where(ExternalItem.category == category)
    if query:
        escaped = (
            query[:MAX_SEARCH_LENGTH]
            .replace("\\", "\\\\")
            .replace("%", "\\%")
            .replace("_", "\\_")
        )
        pattern = f"%{escaped}%"
        search_filter = ExternalItem.title.ilike(pattern, escape="\\") | (
            ExternalItem.summary.ilike(pattern, escape="\\")
        )
        statement = statement.where(search_filter)
        count_statement = count_statement.where(search_filter)
    return statement, count_statement


def list_public_items(
    *, page: int = 1, category: str | None = None, query: str | None = None
) -> tuple[list[ExternalItem], int]:
    statement, count_statement = _public_item_query(category, query)
    total = db.session.execute(count_statement).scalar_one()
    items = db.session.execute(
        statement.order_by(
            ExternalItem.published_at.desc().nullslast(),
            ExternalItem.fetched_at.desc(),
        )
        .limit(PAGE_SIZE)
        .offset((page - 1) * PAGE_SIZE)
    ).scalars()
    return list(items), ceil(total / PAGE_SIZE)


def latest_public_items(limit: int = 50) -> list[ExternalItem]:
    statement, _ = _public_item_query()
    return list(
        db.session.execute(
            statement.order_by(
                ExternalItem.published_at.desc().nullslast(),
                ExternalItem.fetched_at.desc(),
            ).limit(limit)
        ).scalars()
    )


def list_public_sources() -> list[Source]:
    return list(
        db.session.execute(
            select(Source)
            .where(
                Source.enabled.is_(True),
                Source.permission_verified.is_(True),
                Source.robots_allowed.is_(True),
            )
            .order_by(Source.name.asc())
        ).scalars()
    )
