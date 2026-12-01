# -*- coding: utf-8 -*-
"""NPC room index: cold allocation, exact results and mutation safety."""
from unittest.mock import patch
from time import perf_counter


def run():
    from data import npcs, catalog_mutations as mutations
    from world import generation_systems as gen
    checks = 0

    def ck(ok, label):
        nonlocal checks
        assert ok, label
        checks += 1

    class Counted(dict):
        scans = 0
        def items(self):
            self.scans += 1
            return super().items()

    fake = Counted({f'npc{i}': {'room': f'r{i%1000}', 'name': str(i)}
                    for i in range(30000)})
    fake['unplaced'] = {'name': 'Unplaced'}
    lookup = gen.v0160_static_npcs_in_room_v11650
    previous = gen._V016_NPCS_ROOM_INDEX_V11650
    gen._V016_NPCS_ROOM_INDEX_V11650 = None
    try:
        with patch.object(npcs, 'NPCS', fake):
            start = perf_counter()
            for _ in range(6):
                for i in range(20):
                    result = lookup(f'r{i}')
                    assert len(result) == 30
            indexed = perf_counter() - start
            start = perf_counter()
            for _ in range(6):
                for i in range(20):
                    result = {k:v for k,v in dict.items(fake) if v.get('room') == f'r{i}'}
                    assert len(result) == 30
            linear = perf_counter() - start
            # Same cold/warm timing requirement as the original mandatory gate.
            ck(indexed < linear * .5, (indexed, linear))
            ck(fake.scans == 1, '120 lookups, one scan')
            for room in ('r0', 'r9', 'r999', 'missing', None):
                expected = {k:v for k,v in dict.items(fake) if v.get('room') == room}
                actual = lookup(room)
                ck(list(actual) == list(expected) and all(actual[k] is v for k,v in expected.items()), room)
            ck(all(type(bucket) is dict for bucket in gen._V016_NPCS_ROOM_INDEX_V11650[2].values()), 'no retained pair tuples')
            result = lookup('r0'); result.clear()
            ck(len(lookup('r0')) == 30, 'independent return')
            mutations.catalog_set_path('NPCS', fake, ('npc0','room'), 'r9')
            ck('npc0' not in lookup('r0') and lookup('r9')['npc0'] is fake['npc0'], 'same size move')
            ck(fake.scans == 2, 'one rebuild after mutation')
            mutations.catalog_assign({'room':'r9','name':'new'}, 'NPCS', fake, ('npc0',))
            ck(lookup('r9')['npc0'] is fake['npc0'], 'same size replacement')
            fake['extra'] = {'room':'r9'}
            ck('extra' in lookup('r9'), 'size increase')
            del fake['extra']
            ck('extra' not in lookup('r9'), 'size decrease')
            other = dict(fake); other['npc0'] = {'room':'r0'}
            with patch.object(npcs, 'NPCS', other):
                ck('npc0' in lookup('r0') and 'npc0' not in lookup('r9'), 'new catalog identity')
            ck('npc0' in lookup('r9'), 'original catalog restored')
            # The dynamic resolver still returns live travelers independently.
            with patch.object(gen, 'V016_TRAVELERS', {'moving': {'name':'Traveler'}}), \
                    patch.object(gen, 'v0160_traveler_room', side_effect=lambda nid, now: now):
                ck('moving' in gen.v0160_npcs_in_room('r0','r0'), 'traveler present')
                ck('moving' not in gen.v0160_npcs_in_room('r0','r9'), 'traveler moved')
                ck('moving' not in lookup('r0'), 'static index untouched')
    finally:
        gen._V016_NPCS_ROOM_INDEX_V11650 = previous
    print(f'NPC ROOM INDEX v11692: {checks}/{checks} PASS; cold+120 lookups={indexed:.4f}s, linear={linear:.4f}s, speedup={linear/indexed:.2f}x',flush=True)
    return checks


if __name__ == '__main__':
    run()
