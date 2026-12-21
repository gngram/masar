"""PuDbContext — ContextVar-scoped active Production Unit database alias.

Ensures async-safe, thread-safe per-request database routing without leaking
connections or aliases across concurrent requests.
"""
from contextlib import contextmanager
from contextvars import ContextVar

_ACTIVE_PU_DB_ALIAS: ContextVar[str | None] = ContextVar('masar_active_pu_db_alias', default=None)
_ACTIVE_PU_ID: ContextVar[str | None] = ContextVar('masar_active_pu_id', default=None)


class PuDbContext:
    """Manages the active Production Unit database alias for the current execution context."""

    @staticmethod
    def get_alias() -> str | None:
        return _ACTIVE_PU_DB_ALIAS.get()

    @staticmethod
    def get_pu_id() -> str | None:
        return _ACTIVE_PU_ID.get()

    @staticmethod
    def set(alias: str | None, pu_id: str | None = None):
        t_alias = _ACTIVE_PU_DB_ALIAS.set(alias)
        t_id = _ACTIVE_PU_ID.set(str(pu_id) if pu_id else None)
        return (t_alias, t_id)

    @staticmethod
    def reset(tokens) -> None:
        if not tokens:
            return
        t_alias, t_id = tokens
        _ACTIVE_PU_DB_ALIAS.reset(t_alias)
        _ACTIVE_PU_ID.reset(t_id)

    @classmethod
    @contextmanager
    def use(cls, alias: str | None, pu_id: str | None = None):
        tokens = cls.set(alias, pu_id)
        try:
            yield alias
        finally:
            cls.reset(tokens)
