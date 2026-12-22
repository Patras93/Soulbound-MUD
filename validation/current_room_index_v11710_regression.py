# -*- coding: utf-8 -*-
"""Verify live room-index repair and routing parity under catalogue churn."""
from collections import deque
from time import perf_counter
from unittest.mock import patch


def run():
    from core import classes_skills, mines_threat
    from data import catalog_mutations as cm
    from player.session_mixins import guide_navigation as nav
    from validation.current_sale_discovery_guide_v11691_regression import methods
    from core import perf_diagnostics_v11320 as perf
    count = 0
    def ck(ok, label):
        nonlocal count
        assert ok, label
        count += 1
    class Counted(dict):
        scans = 0
        def items(self):
            self.scans += 1
            return super().items()
    class Guide(nav.SessionGuideNavigationMixin):
        calls = 0
        def room_search_aliases(self, rid, room):
            self.calls += 1
            return super().room_search_aliases(rid, room)
    G = methods('player/session.py', 'Session', {'_v11644_get_room_index',
        '_find_room_matches_v11691', 'find_room_matches', 'rooms_in_exact_zone'}, {}, Guide)
    G._v11644_room_index = None
    a, b = G(), G()
    rooms = Counted({f'r{i}': {'name': f'Komnata {i:05d}', 'zone': f'Las {i % 100}'} for i in range(40284)})
    shortcuts = {'wejscie': 'r0'}
    with patch.object(classes_skills, 'ROOMS', rooms), patch.object(nav, 'ROOMS', rooms), \
         patch.object(mines_threat, 'GUIDE_DESTINATION_ALIASES', shortcuts), \
         patch.object(nav, 'GUIDE_DESTINATION_ALIASES', shortcuts), \
         patch.object(cm, 'ROOM_NAME_MUTATIONS_V11693', deque(maxlen=32)):
        start = perf_counter(); first = a._v11644_get_room_index(); cold = perf_counter()-start
        ck(a.calls == len(rooms) and rooms.scans == 1, 'one initial full build')
        ck(b._v11644_get_room_index() is first and b.calls == 0, 'shared world index')
        ck(a.find_room_matches('wejscie') == ['r0'], 'shortcut')
        ck(a.find_room_matches('Komnata 00004') == ['r4'], 'exact')
        memo = G._v11644_room_index[5]
        ck(('exact', 'komnata 00004') in memo, 'exact result memo')
        r = a.find_room_matches('Komnata 00004'); r.clear()
        ck(b.find_room_matches('Komnata 00004') == ['r4'], 'private result list')
        ck(a.find_room_matches('omnata 00004') == ['r4'], 'partial')
        before = rooms.scans; shortcuts['wejscie2'] = 'r1'
        ck(a.find_room_matches('wejscie2') == ['r1'] and a._v11644_get_room_index() is first and rooms.scans == before, 'shortcut changes no rebuild')
        base_calls = a.calls
        for i in range(100):
            cm.catalog_assign({'name':f'Dodana {i}', 'zone':'Nowy las'}, 'ROOMS', rooms, (f'a{i}',))
        start = perf_counter(); repaired = a._v11644_get_room_index(); repair = perf_counter()-start
        ck(rooms.scans == before+1 and a.calls == base_calls+100, 'overflowed journal repairs only new rooms')
        ck(repaired[0] is first[0] and repaired[1] is first[1] and repaired[2] is first[2], 'reuse whole existing index structures')
        ck(a.rooms_in_exact_zone('Nowy las') == sorted((f'a{i}' for i in range(100)), key=lambda rid: a.normalize_room_query(rooms[rid]['name'])), 'new zone complete and sorted')
        ck(not G._v11644_room_index[5], 'old memos cleared')
        old = nav.SessionGuideNavigationMixin()
        for q in ('Dodana 4','omnata 00004','Nowy las','Las 1','krypta 10','wieza 12','kopalnia 20','deep dungeon floor 0'):
            ck(a.find_room_matches(q) == old.find_room_matches(q), ('historical query',q))
        base_calls = a.calls; before = rooms.scans
        cm.catalog_assign('Zmieniona', 'ROOMS', rooms, ('r4','name'))
        cm.catalog_assign('Nowy las', 'ROOMS', rooms, ('r4','zone'))
        next_index = a._v11644_get_room_index()
        ck(next_index[1] is first[1] and a.calls == base_calls+1 and rooms.scans == before, 'journal rename repairs one row without full scan')
        ck(a.find_room_matches('Komnata 00004') == [] and a.find_room_matches('Zmieniona') == ['r4'], 'rename removes old aliases')
        ck(a.rooms_in_exact_zone('Nowy las') == old.rooms_in_exact_zone('Nowy las'), 'zone movement')
        cm.catalog_assign('Zmieniona', 'ROOMS', rooms, ('r5','name'))
        cm.catalog_assign('Nowy las', 'ROOMS', rooms, ('r5','zone'))
        ck(a.rooms_in_exact_zone('Nowy las') == old.rooms_in_exact_zone('Nowy las'), 'equal-name stable ordering')
        item = cm.catalog_pop_path('ROOMS', rooms, (), 'r4')
        cm.catalog_assign(item, 'ROOMS', rooms, ('r4',))
        ck(a.rooms_in_exact_zone('Nowy las') == old.rooms_in_exact_zone('Nowy las'), 'delete/reinsert changes stable order')
        cm.catalog_pop_path('ROOMS', rooms, (), 'r4')
        ck(a.find_room_matches('Zmieniona') == ['r5'], 'deletion removes stale alias')
        rooms['r5']['name'] = 'Bez dziennika'
        old_time = G._v11644_room_index[1]
        with patch('time.monotonic', return_value=old_time+3601):
            ck(a.find_room_matches('Bez dziennika') == ['r5'], 'hourly detects untracked edit')
            ck(a.find_room_matches('Zmieniona') == [], 'hourly invalidates stale result')
        scope, token = perf.begin('fixture')
        try:
            cm.catalog_assign({'name':'Nowe wejście','zone':'Test'}, 'ROOMS',rooms,('last',))
            ck(a.find_room_matches('Nowe wejście') == ['last'], 'incremental append after repair')
            ck('guide_index_refresh' in scope.phases and 'guide_index_append' in scope.phases, 'separate diagnostic phases')
        finally:
            perf.finish(scope, token, minimum=float('inf'))
        # Same generation but replacement catalogue must not reuse old rows.
        other = Counted({'only':{'name':'Tylko','zone':'Test'}})
        with patch.object(classes_skills,'ROOMS',other), patch.object(nav,'ROOMS',other):
            ck(a.find_room_matches('Tylko')==['only'] and not a.find_room_matches('Nowe wejście'), 'catalog identity')
    print(f'v117.00.10 room index: {count}/{count} PASS; 40284 rooms initial {cold:.4f}s, 100 additions after journal overflow {repair:.4f}s', flush=True)
    return count


if __name__ == '__main__':
    run()
