# -*- coding: utf-8 -*-
"""Bounded atlas index and synchronous, account-local EQ report snapshots."""
from collections import defaultdict
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps


def _add_token(mapping, key, singleton):
    # Most rooms belong to just one place. Share a single immutable tuple
    # across its rooms instead of allocating one tracked set per room.
    old = mapping.get(key)
    if old is None:
        mapping[key] = singleton
    elif singleton[0] not in old:
        mapping[key] = old + singleton


class AtlasIndex:
    def __init__(self, catalog):
        self.catalog = catalog
        self.rooms = {}
        self.prefixes = {}
        self.collections = defaultdict(dict)
        for category, places in catalog.items():
            for i, place in enumerate(places):
                singleton = ((category, i),)
                collection = place.get('collection')
                if collection:
                    key = str(place.get('collection_key'))
                    _add_token(self.collections[collection], key, singleton)
                    continue
                for rid in place.get('room_ids', ()):
                    _add_token(self.rooms, rid, singleton)
                for prefix in place.get('prefixes', ()):
                    _add_token(self.prefixes, prefix, singleton)
        self.prefix_lengths = tuple(sorted({len(p) for p in self.prefixes}))

    def add_rooms(self, found, rooms):
        for rid in rooms:
            found.update(self.rooms.get(rid, ()))
            for size in self.prefix_lengths:
                if size > len(rid):
                    break
                found.update(self.prefixes.get(rid[:size], ()))


_latest_index = None


def prepare_atlas_index(catalog):
    """One shared immutable-match index; retain it across identical refreshes."""
    from core.perf_diagnostics_v11320 import performance_phase
    global _latest_index
    index = _latest_index
    if index is None or index.catalog is not catalog:
        with performance_phase('atlas_index_verify'):
            same = index is not None and index.catalog == catalog
        if same:
            index.catalog = catalog
        else:
            with performance_phase('atlas_index_build'):
                index = _latest_index = AtlasIndex(catalog)
    return index


def atlas_state_v11707(actor, catalog, categories):
    """Fresh SQLite history, with compact shared geometry and private views."""
    from core.perf_diagnostics_v11320 import performance_phase
    index = prepare_atlas_index(catalog)
    db, aid = actor.server.db, actor.account_id
    with performance_phase('atlas_history'):
        discovered = set(db.discovered_room_ids(aid))
        previous = getattr(actor, '_atlas_rooms_v11707', None)
        if (previous is not None and previous[0] is index and previous[1] is db
                and previous[2] == aid and previous[3].issubset(discovered)):
            found = previous[4].copy()
            index.add_rooms(found, discovered - previous[3])
        else:
            found = set()
            index.add_rooms(found, discovered)
        actor._atlas_rooms_v11707 = (index, db, aid, discovered, found)
        all_found = found.copy()
        for category, entries in index.collections.items():
            for entry in db.collection_entry_ids(aid, category):
                all_found.update(entries.get(entry, ()))
    with performance_phase('atlas_render'):
        state = {}
        for key, places in catalog.items():
            rows = [dict(place, found=(key, i) in all_found) for i, place in enumerate(places)]
            count = sum(row['found'] for row in rows)
            state[key] = dict(label=categories[key]['label'], rows=rows, found=count,
                              total=len(rows), complete=bool(rows) and count == len(rows))
    return state


_EQ = ContextVar('sb_eq_report_v11707', default=None)


class EqReport:
    def __init__(self, db, account):
        self.db = db
        self.account = account
        self.conn = db.conn
        self.changes = self.conn.total_changes
        self.transaction = self.conn.in_transaction
        self.reads = {}
        self.ledger = {}
        self.closed = False

    def valid(self, db, account):
        return (not self.closed and self.db is db and self.account == account
                and db.conn is self.conn and self.conn.total_changes == self.changes
                and self.conn.in_transaction == self.transaction)


@contextmanager
def eq_report_v11707(actor):
    """Use only from synchronous report rendering; never around an await/write."""
    from core.perf_diagnostics_v11320 import profile_reads_v11693
    keys = ('_read_only_equipment_cache_v1262', '_burst_reads_v11681')
    saved = {k: (k in vars(actor), vars(actor).get(k)) for k in keys}
    db = actor.server.db
    scope = EqReport(db, actor.account_id)
    token = _EQ.set(scope)
    try:
        for key in keys:
            vars(actor).pop(key, None)
        with profile_reads_v11693(actor):
            yield
    finally:
        scope.closed = True
        _EQ.reset(token)
        for key, (had, value) in saved.items():
            if had:
                vars(actor)[key] = value
            else:
                vars(actor).pop(key, None)


def _copy_result(value):
    # sqlite.Row and ints are immutable; copy all containers returned by reads.
    if isinstance(value, list):
        return list(value)
    if isinstance(value, set):
        return set(value)
    if isinstance(value, dict):
        return dict(value)
    return value


def eq_report_read_v11707(method):
    @wraps(method)
    def read(db, account_id, *args, **kwargs):
        scope = _EQ.get()
        if scope is None or not scope.valid(db, account_id):
            return method(db, account_id, *args, **kwargs)
        key = (method, args, tuple(sorted(kwargs.items())))
        if key not in scope.reads:
            scope.reads[key] = _copy_result(method(db, account_id, *args, **kwargs))
        return _copy_result(scope.reads[key])
    return read


def eq_ledger_snapshot_v11707(db, account_id, fallback):
    scope = _EQ.get()
    if scope is not None and scope.valid(db, account_id):
        return scope.ledger
    return fallback
