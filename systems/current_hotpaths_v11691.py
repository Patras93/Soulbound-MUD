# -*- coding: utf-8 -*-
"""Pure catalogue lookups: no account state, prices or eligibility cached."""
from functools import lru_cache
import re
from data import catalog_mutations as mutations
from storage.db_shared import normalize_lookup_text

# Same normalization for common ASCII/Polish names, canonical fallback for
# every other Unicode spelling (including compatibility characters).
_POLISH = str.maketrans('ąćęłńóśźż', 'acelnoszz')
_NON_WORD = re.compile(r'[^a-z0-9 ]+')


def fast_normalize(value):
    text = str(value or '').strip().lower()
    if not text.isascii():
        text = text.translate(_POLISH)
        if not text.isascii():
            return normalize_lookup_text(value)
    return ' '.join(_NON_WORD.sub(' ', text.replace('_', ' ').replace('-', ' ')).split())


@lru_cache(maxsize=131072)
def _normalized_text(text):
    return fast_normalize(text)


def cached_normalize(value):
    return _normalized_text(str(value or ''))


_sale_index = None


def prepare_sale_index(items):
    """Preserve first exact (ID/name/alias), then unique partial match.

    Controlled, append-only generation changes extend the existing index.
    Any other change, missing history or different catalogue rebuilds it.
    """
    global _sale_index
    generation = mutations.ITEMS_GENERATION_V11320
    old = _sale_index
    if old is not None and old['items'] is items and old['generation'] == generation and old['size'] == len(items):
        index = old
    else:
        append_keys = None
        if old is not None and old['items'] is items and generation > old['generation']:
            entries = [e for e in mutations.ITEM_MUTATIONS_V11691 if e[0] > old['generation']]
            count = generation - old['generation']
            if (len(entries) == count and entries[0][0] == old['generation'] + 1
                    and entries[-1][0] == generation and len(items) == old['size'] + count
                    and all(cid == id(items) and action in ('set', 'update', 'setdefault')
                            and path == (key,) and key in items and key not in old['rows']
                            for _, cid, key, action, path in entries)):
                keys = [e[2] for e in entries]
                if len(set(keys)) == count:
                    append_keys = keys
        index = old if append_keys is not None else {'items': items, 'rows': {}, 'exact': {}}
        source = ((key, items[key]) for key in append_keys) if append_keys is not None else items.items()
        for key, value in source:
            tokens = (fast_normalize(key), cached_normalize(value.get('name', key)),
                      *(cached_normalize(a) for a in (value.get('aliases') or ()) if str(a or '').strip()))
            index['rows'][key] = tokens
            for token in tokens:
                if token:
                    index['exact'].setdefault(token, key)
        index.update(generation=generation, size=len(items))
        _sale_index = index
    return index


def sale_item_lookup(items, query):
    q = fast_normalize(query)
    if not q:
        return None
    index = prepare_sale_index(items)
    key = index['exact'].get(q)
    if key is not None:
        return key, items[key]
    result = None
    for key, tokens in index['rows'].items():
        if q in tokens[0] or q in tokens[1] or any(q in token for token in tokens[2:]):
            if result is not None:
                return None
            result = key, items[key]
    return result


def sale_find_by_name(mapping, query, name_field='name'):
    from data.items import ITEMS
    from network.protocol_gameplay_utils import find_by_name
    from core.perf_diagnostics_v11320 import performance_phase
    if mapping is ITEMS and name_field == 'name':
        with performance_phase('sale_catalog'):
            return sale_item_lookup(mapping, query)
    return find_by_name(mapping, query, name_field)
