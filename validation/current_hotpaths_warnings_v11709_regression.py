# -*- coding: utf-8 -*-
"""Production boundary advisory, plain/detailed exits, and short read scopes."""
import asyncio
import sqlite3
from collections import deque
from types import SimpleNamespace
from unittest.mock import patch


def run():
    from systems import terrain_warnings_v11709 as w, hotpaths_v11709 as hot
    from systems.atlas_eq_reads_v11707 import _EQ, eq_report_read_v11707
    from core import classes_skills, mines_threat
    from data import rooms as room_catalog, catalog_mutations as cm
    from player.session_mixins import movement, guide_navigation as nav
    from validation.current_party_follow_regression import FakeServer, FakeSession
    from validation.current_sale_discovery_guide_v11691_regression import methods
    checks = 0
    def ck(ok, label):
        nonlocal checks
        assert ok, label
        checks += 1
    rooms = {'start': {'name':'Miasto','zone':'Miasto','exits':{'east':'middle'}},
             'middle': {'name':'Wejście','zone':'Las','recommended_mastery':80,'exits':{'east':'end','west':'start'}},
             'end': {'name':'Środek','zone':'Las','recommended_mastery':90,'exits':{'west':'middle'}},
             'other': {'name':'Inne','zone':'Inne','exits':{}},
             'unknown': {'name':'Nieznane','exits':{}}}
    ck(w.entered_terrain(rooms,'start','middle'),'entry')
    ck(not w.entered_terrain(rooms,'middle','end'),'same terrain')
    ck(w.entered_terrain(rooms,'end','start') and w.entered_terrain(rooms,'start','middle'),'return and reentry')
    ck(not w.entered_terrain(rooms,'middle','middle') and not w.entered_terrain(rooms,'middle','unknown'),'no false boundary')
    class Actor(FakeSession):
        def party_key(self): return None
        def character_progression_power(self): return 10
        def normalize_room_query(self,s):return s.lower().strip()
        def route_direction_name(self,d):return d
        def giant_fortress_ascent_blocked_for_player(self,*a):return False
        def crypt_descent_blocked_for_player(self,room,direction):return direction=='west' and room=='middle'
        def astral_ascent_blocked_for_player(self,*a):return False
        def astral_entry_blocked(self,*a):return False
        async def show_exits(self,args=''):self.messages.append('detailed:'+args)
    Session=methods('player/session.py','Session',{'show_exits'},{},Actor)
    actor=Session(FakeServer(),1);actor.server.sessions=[actor];actor.character.character_level=1
    actor.server.db.mercenary_contracts=lambda aid:[]
    def danger(rid,fallback=1):return {'target':100 if rid=='other' else 1}
    async def route():
        with patch.object(movement,'ROOMS',rooms), patch.object(room_catalog,'ROOMS',rooms),patch.object(mines_threat,'v0866_room_threat_profile',side_effect=danger) as prof:
            ck('Ostrzeżenie' in w.entry_warning(actor,rooms,'start','middle'),'recommended level')
            ck(not w.entry_warning(actor,rooms,'middle','end') and prof.call_count==0,'no threat work on interior')
            ck('gwałtowny' in w.entry_warning(actor,rooms,'start','other'),'danger jump')
            ck(await actor.walk_room_transition('east','middle',guided=True,show_room=True),'guided real transition')
            ck(sum(m.startswith('Ostrzeżenie:') for m in actor.messages)==1,'one warning on entry')
            ck(await actor.walk_room_transition('east','end',show_room=True),'manual real transition')
            ck(sum(m.startswith('Ostrzeżenie:') for m in actor.messages)==1,'no repeat on interior')
            ck(await actor.walk_room_transition('west','start',show_room=True),'leave terrain')
            ck(await actor.walk_room_transition('east','middle',show_room=True),'reentry')
            ck(sum(m.startswith('Ostrzeżenie:') for m in actor.messages)==2,'warn again')
            actor.messages.clear();await actor.show_exits()
            ck(actor.messages[:2]==['Kierunki: east, west.','Wyjścia:'],'all directions retained')
            ck(any('zablokowane przez bossa Krypty' in m for m in actor.messages),'real gate retained')
            ck(not any('trudny teren' in m or 'zalecany' in m.lower() for m in actor.messages),'plain exits no repeated warning')
            await actor.show_exits('info');ck(actor.messages[-1]=='detailed:info','explicit detailed exits preserved')
    asyncio.run(route())
    # Same actual index and journal, including redundant controlled writes.
    class Guide(nav.SessionGuideNavigationMixin):
        def room_search_aliases(self,rid,room):
            self.alias_calls+=1;return super().room_search_aliases(rid,room)
    G=methods('player/session.py','Session',{'_v11644_get_room_index'},{},Guide)
    a=G();a.alias_calls=0;G._v11644_room_index=None
    index_rooms={f'r{i}':{'name':f'Komnata {i}','zone':'Las'} for i in range(500)}
    with patch.object(classes_skills,'ROOMS',index_rooms),patch.object(cm,'ROOM_NAME_MUTATIONS_V11693',deque(maxlen=8192)):
        initial=a._v11644_get_room_index();calls=a.alias_calls
        cm.catalog_assign(dict(index_rooms['r1']),'ROOMS',index_rooms,('r1',))
        ck(a._v11644_get_room_index() is initial and a.alias_calls==calls,'unchanged catalog reused')
        from time import monotonic
        with patch('time.monotonic',return_value=monotonic()+3601):
            ck(a._v11644_get_room_index() is initial,'hourly verification preserves unchanged index')
        cm.catalog_assign('Zmieniona','ROOMS',index_rooms,('r1','name'))
        ck(a._v11644_get_room_index() is not initial and a.alias_calls==calls+1,'real rename invalidates')
    # New read scopes use the real EQ context and remain account-local.
    con=sqlite3.connect(':memory:');con.row_factory=sqlite3.Row
    con.execute('CREATE TABLE stats(account_id INTEGER,value INTEGER)');con.executemany('INSERT INTO stats VALUES(?,?)',[(1,10),(2,99)]);con.commit()
    class DB:
        conn=con
        @eq_report_read_v11707
        def read(self,aid):return self.conn.execute('SELECT value FROM stats WHERE account_id=?',(aid,)).fetchone()[0]
    db=DB();a=SimpleNamespace(server=SimpleNamespace(db=db),account_id=1);b=SimpleNamespace(server=a.server,account_id=2)
    trace=[];con.set_trace_callback(trace.append)
    with hot.stats_scope(a):
        ck([db.read(1) for i in range(10)]==[10]*10 and len(trace)==1,'ten EQ reads to one')
        ck(db.read(2)==99 and len(trace)==2,'account isolation')
        with hot.stats_scope(a):ck(db.read(1)==10 and len(trace)==2,'nested scope')
    ck(_EQ.get() is None and not hasattr(a,'_read_only_equipment_cache_v1262'),'clean read scope')
    con.execute('UPDATE stats SET value=20 WHERE account_id=1');con.commit()
    with hot.stats_scope(a):ck(db.read(1)==20,'next read fresh')
    with hot.entry_scope(a):
        cache=hot.entry_cache(a);cache['x']=1
        with hot.entry_scope(a):ck(hot.entry_cache(a) is cache,'nested recommendation reuse')
        ck(hot.entry_cache(b) is None,'recommendation actor isolation')
        with hot.entry_scope(b):ck(hot.entry_cache(b)=={} and hot.entry_cache(a) is None,'independent scope')
        ck(hot.entry_cache(a) is cache,'restore parent scope')
    ck(hot.entry_cache(a) is None,'no stale recommendation')
    con.close()
    import sys
    NemesisAscensionV109Mixin = methods(
        "storage/db_world_parts_v109/nemesis_ascension.py", "NemesisAscensionV109Mixin",
        {"world_tier_v021"}, {})
    Db = methods('storage/database.py','Database',{'world_tier_v021','achievement_exists_v11709'},
                 {'eq_report_read_v11707':eq_report_read_v11707},NemesisAscensionV109Mixin)
    con=sqlite3.connect(':memory:');con.row_factory=sqlite3.Row
    con.executescript('CREATE TABLE world_tier_settings_v021(account_id INTEGER PRIMARY KEY,tier INTEGER); CREATE TABLE achievements(account_id INTEGER,achievement_id TEXT); INSERT INTO world_tier_settings_v021 VALUES(1,4),(2,8); INSERT INTO achievements VALUES(1,"x");')
    db=Db();db.conn=con;trace=[];con.set_trace_callback(trace.append)
    with patch.dict(sys.modules, {'world.runtime_progression':SimpleNamespace(V021_WORLD_TIER_MAX=10)}):
        ck(db.world_tier_v021(1)==4 and len(trace)==1 and trace[0].startswith('SELECT'),'existing world tier read only')
        ck(db.world_tier_v021(2)==8,'separate world tiers')
        ck(db.world_tier_v021(3)==1 and con.execute('SELECT tier FROM world_tier_settings_v021 WHERE account_id=3').fetchone()[0]==1,'missing tier initializes as before')
    ck(db.achievement_exists_v11709(1,'x') and not db.achievement_exists_v11709(2,'x'),'achievement account isolation')
    con.close()
    from core import perf_diagnostics_v11320 as perf
    @hot.measured_sync('reward_fixture')
    def measured(value):
        if value is None:raise ValueError('fixture')
        return value+1
    scope,token=perf.begin('test')
    try:
        ck(measured(10)==11,'diagnostic wrapper result')
        try: measured(None)
        except ValueError as exc: ck(str(exc)=='fixture','diagnostic wrapper propagates errors')
        else: raise AssertionError('missing failure')
        ck(scope.phases['reward_fixture'][0]==2,'phase measured on both outcomes')
    finally: perf.finish(scope,token,minimum=float('inf'))
    print(f'v117.00.9 hot paths / terrain warnings: {checks}/{checks} PASS',flush=True)
    return checks

if __name__=='__main__':run()
