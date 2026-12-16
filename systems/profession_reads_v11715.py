# -*- coding: utf-8 -*-
"""Current read-only profession and ingredient-pool paths.

No persistent cache: every snapshot lives only inside one synchronous
calculation; the post-timer ingredient reservation reads a fresh snapshot.
"""
from __future__ import annotations


def existing_progress(db, kind, account_id, key):
    # Copy rehearsals retain their historical path and path validation.
    if getattr(db, '_v104_big_number_copy_rehearsal', False):
        return None
    table, key_column = {'profession': ('professions', 'profession'),
                         'tool': ('tools', 'tool_type')}[kind]
    row = db.conn.execute(
        f'SELECT * FROM {table} WHERE account_id=? AND {key_column}=?',
        (account_id, key)).fetchone()
    if row is not None and getattr(db, '_v104_live_exact_keyed_xp', False):
        from storage.big_number_copy_runtime_v10400 import _ExactProgressRow
        from storage.big_number_live_keyed_xp_v10400 import read_live_keyed_xp
        # All checksum, receipt and mirror validations remain mandatory.
        row = _ExactProgressRow(row, {'xp': read_live_keyed_xp(db, account_id, kind, key)})
    return row


def pool_stock(db, account_id, ids, container_for_item):
    """Optional bulk read for large pools on the current Database facade."""
    bulk = getattr(db, 'recipe_stock_v11715', None)
    if not callable(bulk) or len(ids) < 32:
        return None
    return bulk(account_id, {iid: container_for_item(iid) for iid in ids})
