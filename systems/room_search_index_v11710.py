# -*- coding: utf-8 -*-
"""Live room search index: bounded journal fast path, allocation-light repair.

Only names, zones and stable room IDs are indexed. No route, seasonal access,
player data or danger decisions are cached here. All changes are synchronous.
"""
from itertools import islice


def _signature(room):
    return room['name'], room.get('zone', '')


def _row(actor, rid, room, signature):
    return (signature, actor.normalize_room_query(signature[1] or ''),
            tuple(a for a in actor.room_search_aliases(rid, room) if a),
            actor.normalize_room_query(signature[0]))


def _append(actor, rooms, data, rows, keys):
    zones, exact, aliases = data
    touched = set()
    for rid in keys:
        row = rows[rid] = _row(actor, rid, rooms[rid], _signature(rooms[rid]))
        _, zone, names, _ = row
        if zone:
            zones.setdefault(zone, []).append(rid)
            touched.add(zone)
        aliases[rid] = names
        for name in names:
            exact.setdefault(name, []).append(rid)
    for zone in touched:
        zones[zone].sort(key=lambda rid: rows[rid][3])


def _repair_names(actor, rooms, data, rows, changed):
    """Existing keys retain order. Replace only affected alias/zone buckets."""
    zones, exact, aliases = data
    touched_zones, touched_names = set(), set()
    rank = {rid: i for i, rid in enumerate(rows)}
    drop_zones, drop_names = {}, {}
    for rid, signature in changed:
        _, old_zone, old_names, _ = rows[rid]
        if old_zone:
            drop_zones.setdefault(old_zone, set()).add(rid)
        for name in old_names:
            drop_names.setdefault(name, set()).add(rid)
    for zone, removed in drop_zones.items():
        zones[zone][:] = [rid for rid in zones[zone] if rid not in removed]
        touched_zones.add(zone)
    for name, removed in drop_names.items():
        exact[name][:] = [rid for rid in exact[name] if rid not in removed]
        touched_names.add(name)
    for rid, signature in changed:
        row = rows[rid] = _row(actor, rid, rooms[rid], signature)
        _, zone, names, _ = row
        aliases[rid] = names
        if zone:
            zones.setdefault(zone, []).append(rid)
            touched_zones.add(zone)
        for name in names:
            exact.setdefault(name, []).append(rid)
            touched_names.add(name)
    for zone in touched_zones:
        if zones[zone]:
            zones[zone].sort(key=lambda rid: (rows[rid][3], rank[rid]))
        else:
            del zones[zone]
    for name in touched_names:
        if exact[name]:
            exact[name].sort(key=rank.__getitem__)
        else:
            del exact[name]


def refresh_room_index(actor, rooms, stamp, now, cache, journal):
    from core.perf_diagnostics_v11320 import performance_phase
    same = cache is not None and cache[4] is rooms
    previous = cache[3] if same else {}
    if same:
        old_stamp, built, data, rows, _, memo = cache
        # Shortcut values are looked up directly, never included in the index.
        fresh = now - built < 3600.0 and stamp[4] == old_stamp[4]
        if fresh and stamp[1] == old_stamp[1] and stamp[3] == old_stamp[3]:
            return stamp, built, data, rows, rooms, memo
        if fresh and stamp[3] > old_stamp[3]:
            count = stamp[3] - old_stamp[3]
            if count <= len(journal):
                records = list(reversed(list(islice(reversed(journal), count))))
                if (all(rec[0] == old_stamp[3] + i + 1 for i, rec in enumerate(records))
                        and all(cid == id(rooms) and rid in rooms for _, cid, rid in records)):
                    keys = list(dict.fromkeys(rid for _, _, rid in records if rid not in rows))
                    touched = dict.fromkeys(rid for _, _, rid in records if rid in rows)
                    changed = [(rid, _signature(rooms[rid])) for rid in touched
                               if rows[rid][0] != _signature(rooms[rid])]
                    if len(changed) <= 128 and len(rooms) == len(rows) + len(keys):
                        tail = list(islice(reversed(rooms), len(keys)))
                        if set(tail) == set(keys):
                            if not keys and not changed:
                                return stamp, built, data, rows, rooms, memo
                            if changed:
                                with performance_phase('guide_index_journal_repair'):
                                    _repair_names(actor, rooms, data, rows, changed)
                            if keys:
                                with performance_phase('guide_index_append'):
                                    _append(actor, rooms, data, rows, reversed(tail))
                            # Keep the original hourly safety deadline: journal
                            # repairs must never postpone a full verification.
                            rebound = (data[0], data[1], data[2]) if changed else data
                            return stamp, built, rebound, rows, rooms, {}
        # Missing/overflowed journal, hourly safety refresh or actual rename.
        # Verify the original prefix and collect ONLY changes in one scan.
        with performance_phase('guide_index_verify'):
            order = iter(rows)
            changed, added = [], []
            prefix_ok = len(rooms) >= len(rows)
            if prefix_ok:
                for rid, room in rooms.items():
                    old_rid = next(order, None)
                    if old_rid is None:
                        added.append(rid)
                    elif old_rid != rid:
                        prefix_ok = False
                        break
                    else:
                        signature = _signature(room)
                        if rows[rid][0] != signature:
                            changed.append((rid, signature))
            if prefix_ok and len(changed) <= 128:
                if not changed and not added:
                    return stamp, now, data, rows, rooms, memo
                with performance_phase('guide_index_repair'):
                    if changed:
                        _repair_names(actor, rooms, data, rows, changed)
                    _append(actor, rooms, data, rows, added)
                # New tuple on a real mutation; invalidate every search memo.
                return stamp, now, (data[0], data[1], data[2]), rows, rooms, {}
    # Deletion, reordered keys, wholesale replacement or a large rename.
    # Rebuild in original insertion order; reuse unchanged normalized rows.
    with performance_phase('guide_index_rebuild'):
        rows, zones, exact, aliases = {}, {}, {}, {}
        for rid, room in rooms.items():
            signature = _signature(room)
            row = previous.get(rid)
            if row is None or row[0] != signature:
                row = _row(actor, rid, room, signature)
            rows[rid] = row
            _, zone, names, _ = row
            if zone:
                zones.setdefault(zone, []).append(rid)
            aliases[rid] = names
            for name in names:
                exact.setdefault(name, []).append(rid)
        for ids in zones.values():
            ids.sort(key=lambda rid: rows[rid][3])
    return stamp, now, (zones, exact, aliases), rows, rooms, {}
