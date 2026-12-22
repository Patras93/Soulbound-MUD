# -*- coding: utf-8 -*-
"""Pure catalogue indexes; never cache player progress or inventory."""
from data import catalog_mutations

_resource_index = None
_npc_index = None


def resource_equivalents(items, item_id):
    global _resource_index
    stamp = (len(items), catalog_mutations.ITEMS_GENERATION_V11320)
    cached = _resource_index
    if cached is None or cached[0] is not items or cached[1] != stamp:
        variants = {}
        for candidate, item in items.items():
            base = item.get('base_resource_id')
            if base:
                variants.setdefault(str(base), set()).add(candidate)
        cached = _resource_index = (items, stamp, variants)
    base = str(items.get(item_id, {}).get('base_resource_id') or item_id)
    result = set(cached[2].get(base, ()))
    if base in items and str(items[base].get('base_resource_id') or base) == base:
        result.add(base)
    return result or {item_id}


def guide_npc_match(npcs, rooms, query, normalize):
    global _npc_index
    q = normalize(query)
    if not q:
        return None
    stamp = (len(npcs), catalog_mutations.NPCS_GENERATION_V11650,
             getattr(normalize, '__func__', normalize))
    cached = _npc_index
    if cached is None or cached[0] is not npcs or cached[1] != stamp:
        aliases = {}
        exact = {}
        for npc_id, npc in npcs.items():
            name = normalize(npc.get('name', ''))
            names = frozenset((normalize(npc_id), name, *(word for word in name.split() if len(word) >= 3)))
            aliases[npc_id] = names
            for alias in names:
                if alias:
                    exact.setdefault(alias, []).append(npc_id)
        cached = _npc_index = (npcs, stamp, aliases, exact)
    # Room availability must be live: a destination may materialize later.
    candidates = [(nid, npcs[nid]) for nid in cached[3].get(q, ())
                  if nid in npcs and npcs[nid].get('room') in rooms]
    if candidates:
        return candidates[0] if len(candidates) == 1 else None
    partial = [(nid, npcs[nid]) for nid, names in cached[2].items()
               if nid in npcs and npcs[nid].get('room') in rooms
               and any(q in alias for alias in names if alias)]
    return partial[0] if len(partial) == 1 else None


_quest_npc_index = None


def quest_npc_index(npcs, normalize):
    """Static-only receiver metadata, no player state or inventory is cached."""
    global _quest_npc_index
    stamp = (len(npcs), catalog_mutations.NPCS_GENERATION_V11650,
             getattr(normalize, '__func__', normalize))
    cached = _quest_npc_index
    if cached is None or cached[0] is not npcs or cached[1] != stamp:
        names, linked, rooms = {}, {}, {}
        for npc in npcs.values():
            name = normalize(str(npc.get("name") or ""))
            if name:
                names.setdefault(name, []).append(npc)
            rooms.setdefault(npc.get("room"), []).append(npc)
            quests = set(npc.get("quest_chain") or ()) | set(npc.get("specialist_quests") or ())
            if npc.get("quest"):
                quests.add(npc["quest"])
            for quest in quests:
                linked.setdefault(quest, []).append(npc)
        cached = _quest_npc_index = (npcs, stamp, names, linked, rooms)
    return cached[2:]
