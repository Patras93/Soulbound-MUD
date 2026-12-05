# -*- coding: utf-8 -*-
"""Short, synchronous read scopes. No reward or game-state caching across awaits."""
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps

_ENTRY = ContextVar('sb_entry_v11709', default=None)


@contextmanager
def entry_scope(actor):
    previous = _ENTRY.get()
    if previous is not None and previous[0] is actor:
        yield
        return
    token = _ENTRY.set((actor, {}))
    try:
        yield
    finally:
        _ENTRY.reset(token)


def entry_cache(actor):
    scope = _ENTRY.get()
    return scope[1] if scope is not None and scope[0] is actor else None


@contextmanager
def stats_scope(actor):
    from systems.atlas_eq_reads_v11707 import _EQ, eq_report_v11707
    db = getattr(getattr(actor, 'server', None), 'db', None)
    conn = getattr(db, 'conn', None)
    # Historical synthetic fixtures need not expose SQLite. Preserve their
    # original behavior; actual players always have a connection.
    if conn is None or not hasattr(conn, 'total_changes'):
        yield
        return
    scope = _EQ.get()
    if scope is not None and scope.valid(db, actor.account_id):
        yield
        return
    with eq_report_v11707(actor):
        yield


def measured_sync(name):
    """Fixed phase name, no player data and no change to exception behavior."""
    def decorate(fn):
        @wraps(fn)
        def call(*args, **kw):
            from core.perf_diagnostics_v11320 import performance_phase
            with performance_phase(name):
                return fn(*args, **kw)
        return call
    return decorate
