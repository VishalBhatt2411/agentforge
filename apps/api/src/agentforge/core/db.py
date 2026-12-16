"""Database engines and tenant-scoped sessions (ADR-0006, ADR-0011).

Every unit of work is one transaction with ``app.current_org`` / ``app.current_user`` set transaction-locally.
If a transaction ends (commit/rollback) the GUCs vanish and RLS fails *closed*; :meth:`TenantSession.commit`
re-applies them for continued use.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Literal
from uuid import UUID

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from agentforge.core.config import get_settings

Role = Literal["app", "worker"]

_engines: dict[Role, Engine] = {}
_factories: dict[Role, sessionmaker[Session]] = {}


def _make_engine(url: str) -> Engine:
    s = get_settings()
    return create_engine(
        url,
        pool_size=s.db_pool_size,
        max_overflow=10,
        pool_pre_ping=True,
        pool_recycle=1800,
        connect_args={
            "options": f"-c statement_timeout={s.db_statement_timeout_ms} -c idle_in_transaction_session_timeout=120000 "
            "-c timezone=UTC"
        },
    )


def get_engine(role: Role = "app") -> Engine:
    if role not in _engines:
        s = get_settings()
        _engines[role] = _make_engine(s.database_url if role == "app" else s.effective_worker_database_url)
    return _engines[role]


def session_factory(role: Role = "app") -> sessionmaker[Session]:
    if role not in _factories:
        _factories[role] = sessionmaker(get_engine(role), expire_on_commit=False, autoflush=False)
    return _factories[role]


def dispose_engines() -> None:
    for e in _engines.values():
        e.dispose()
    _engines.clear()
    _factories.clear()


def apply_context(session: Session, *, org_id: UUID | None, user_id: UUID | None) -> None:
    session.execute(
        text("SELECT set_config('app.current_org', :o, true), set_config('app.current_user', :u, true)"),
        {"o": str(org_id) if org_id else "", "u": str(user_id) if user_id else ""},
    )


class TenantSession:
    """Thin wrapper keeping the tenant context attached to the session across explicit commits."""

    def __init__(self, session: Session, org_id: UUID | None, user_id: UUID | None) -> None:
        self.session = session
        self.org_id = org_id
        self.user_id = user_id
        apply_context(session, org_id=org_id, user_id=user_id)

    def commit(self) -> None:
        self.session.commit()
        apply_context(self.session, org_id=self.org_id, user_id=self.user_id)

    def rollback(self) -> None:
        self.session.rollback()
        apply_context(self.session, org_id=self.org_id, user_id=self.user_id)


@contextmanager
def scoped_session(
    *, org_id: UUID | None, user_id: UUID | None, role: Role = "app", commit: bool = True
) -> Iterator[TenantSession]:
    """One transaction scoped to a tenant/user. Commits on success, rolls back on error."""
    session = session_factory(role)()
    try:
        ts = TenantSession(session, org_id, user_id)
        yield ts
        if commit:
            session.commit()
        else:
            session.rollback()
    except BaseException:
        session.rollback()
        raise
    finally:
        session.close()


def check_database() -> bool:
    with get_engine("app").connect() as conn:
        conn.execute(text("SELECT 1"))
    return True
