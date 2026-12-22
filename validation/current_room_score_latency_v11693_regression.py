# -*- coding: utf-8 -*-
"""Append-only room indexing, live profile snapshots and privacy-safe lag context."""
import asyncio
import ast
import contextlib
import io
import sqlite3
from collections import deque
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
from time import perf_counter


def run():
    from data import catalog_mutations as m
    from core import classes_skills, mines_threat
    from player.session_mixins import guide_navigation as nav
    from player.session_mixins.character_profile import SessionCharacterProfileMixin
    from core.perf_diagnostics_v11320 import profile_reads_v11693
    from validation.current_performance_v11681_regression import methods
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
    class Guide(nav.SessionGuideNavigationMixin):
        calls = 0
        def room_search_aliases(self,rid,room):
            self.calls += 1
            return super().room_search_aliases(rid,room)
    env={}
    Session=methods('player/session.py','Session',{'_v11644_get_room_index','_find_room_matches_v11691','find_room_matches','rooms_in_exact_zone'},env,(Guide,))
    Session._v11644_room_index=None
    a=Session()
    rooms=Counted({f'r{i}':{'name':f'Komnata {i:05d}','zone':f'Las {i%100}'} for i in range(38627)})
    aliases={'wejscie':'r0'}
    with patch.object(classes_skills,'ROOMS',rooms),patch.object(nav,'ROOMS',rooms),patch.object(nav,'GUIDE_DESTINATION_ALIASES',aliases),patch.object(mines_threat,'GUIDE_DESTINATION_ALIASES',aliases),patch.object(m,'ROOM_NAME_MUTATIONS_V11693',deque(maxlen=8192)):
        start=perf_counter();a._v11644_get_room_index();cold=perf_counter()-start
        ck(rooms.scans==1 and a.calls==38627,'one initial scan')
        old_scans=rooms.scans;old_calls=a.calls
        start=perf_counter()
        for i in range(114):m.catalog_assign({'name':f'Nowa komnata {i:03d}','zone':'Las 1'},'ROOMS',rooms,(f'new{i}',))
        a._v11644_get_room_index();incremental=perf_counter()-start
        ck(rooms.scans==old_scans and a.calls-old_calls==114,'114 new rooms without full scan')
        ck(len(a.rooms_in_exact_zone('Las 1'))==len([r for r in rooms.values() if r['zone']=='Las 1']),'zone membership')
        ck(a.find_room_matches('Nowa komnata 001')==['new1'],'new exact room')
        ck(a.find_room_matches('wejscie')==['r0'],'safe alias first')
        old=nav.SessionGuideNavigationMixin()
        for q in ('Nowa komnata 005','Las 1','komnata 001','krypta 10','wieza 12','deep dungeon floor 0','kopalnia 20'):
            ck(a.find_room_matches(q)==old.find_room_matches(q),('historical match',q))
        a.find_room_matches('owa komnata 001')
        memo=Session._v11644_room_index[5]
        ck('owa komnata 001' in memo,'partial cache')
        result=a.find_room_matches('owa komnata 001');result.clear()
        ck(a.find_room_matches('owa komnata 001')==['new1'],'independent result')
        before=rooms.scans
        m.catalog_assign('Renamed','ROOMS',rooms,('new1','name'))
        ck(a.find_room_matches('renamed')==['new1'] and rooms.scans==before,'old key rename uses journal without full scan')
        ck(a.find_room_matches('owa komnata 001')==[],'partial cache invalidated')
        before=rooms.scans
        m.catalog_pop_path('ROOMS',rooms,(),'new1')
        ck(a.find_room_matches('renamed')==[] and rooms.scans==before+1,'deletion rebuild')
        before=rooms.scans
        m.catalog_assign({'name':'Missing journal','zone':'Test'},'ROOMS',rooms,('lost',));m.ROOM_NAME_MUTATIONS_V11693.clear()
        ck(a.find_room_matches('missing journal')==['lost'] and rooms.scans==before+1,'journal loss rebuild')
        before=rooms.scans
        rooms['direct']={'name':'Direct','zone':'Test'}
        ck(a.find_room_matches('direct')==['direct'] and rooms.scans==before+1,'untracked growth rebuild')
        old_time=Session._v11644_room_index[1]
        with patch('time.monotonic',return_value=old_time+3601):
            before=rooms.scans;ck(a.find_room_matches('direct')==['direct'] and rooms.scans==before+1,'hourly safety refresh retained')
        other=Counted({'only':{'name':'Only','zone':'Test'}})
        with patch.object(classes_skills,'ROOMS',other),patch.object(nav,'ROOMS',other):
            ck(a.find_room_matches('only')==['only'] and not a.find_room_matches('direct'),'catalog identity')
    # Actual profile methods with a real SQLite read to mimic repeated EQ reads.
    raw=sqlite3.connect(':memory:');raw.execute('CREATE TABLE stats(v INTEGER)');raw.execute('INSERT INTO stats VALUES(10)');raw.commit()
    trace=[];raw.set_trace_callback(trace.append)
    class Actor(SessionCharacterProfileMixin):
        current_hp=5;current_mana=4
        def read(self):
            cache=getattr(self,'_read_only_equipment_cache_v1262',None)
            if cache is not None and 'fixture' in cache:return cache['fixture']
            v=raw.execute('SELECT v FROM stats').fetchone()[0]
            if cache is not None:cache['fixture']=v
            return v
        def max_hp(self):return self.read()*10
        def max_mana(self):return self.read()*5
        def effective_strength(self):return self.read()+1
        def effective_dexterity(self):return self.read()+2
        def effective_constitution(self):return self.read()+3
        def effective_intelligence(self):return self.read()+4
        def effective_willpower(self):return self.read()+5
    actor=Actor()
    expected=(f'HP: 5 z {actor.max_hp()}.',f'Mana: 4 z {actor.max_mana()}.',f'Siła: {actor.effective_strength()}.',f'Zręczność: {actor.effective_dexterity()}.',f'Kondycja: {actor.effective_constitution()}.',f'Inteligencja: {actor.effective_intelligence()}.',f'Siła Woli: {actor.effective_willpower()}.')
    baseline=len(trace);trace.clear();before=raw.total_changes
    actual=actor.score_vitals_v11693()+actor.score_attributes_v11693()
    ck(actual==expected,'exact profile messages')
    ck(baseline==7 and len(trace)==2,'7 reads to 2')
    ck(raw.total_changes==before and not raw.in_transaction,'no writes')
    ck(not vars(actor),'no cache survives return')
    raw.execute('UPDATE stats SET v=20');raw.commit()
    ck(actor.score_attributes_v11693()[0]=='Siła: 21.','next group sees new gear')
    actor._burst_reads_v11681={'sentinel':1};actor._read_only_equipment_cache_v1262=None
    try:
        with profile_reads_v11693(actor):
            ck(actor._burst_reads_v11681=={'sentinel':1} and isinstance(actor._read_only_equipment_cache_v1262,dict),'nested scope')
            raise ValueError('fixture')
    except ValueError:
        ck(actor._burst_reads_v11681=={'sentinel':1} and actor._read_only_equipment_cache_v1262 is None,'restore on failure')
    raw.close()
    # Actual show_score orders effect cleanup between snapshot groups and never awaits within them.
    root=Path(__file__).resolve().parents[1]
    tree=ast.parse((root/'player/session_mixins/character_profile.py').read_bytes())
    cls=next(n for n in tree.body if isinstance(n,ast.ClassDef))
    for name in ('score_vitals_v11693','score_attributes_v11693'):
        method=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name==name)
        ck(not any(isinstance(n,ast.Await) for n in ast.walk(method)),'synchronous '+name)
    score=next(n for n in cls.body if isinstance(n,ast.AsyncFunctionDef) and n.name=='show_score')
    calls=[n.func.attr for n in ast.walk(score) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute)]
    ck(all(x in calls for x in ('score_vitals_v11693','score_attributes_v11693','active_effects_status_text_v11331')),'score uses real helpers')
    # Run exact watchdog method with a fake clock: no scheduling policy change.
    tree=ast.parse((root/'server/mud_server.py').read_bytes())
    method=next(n for n in ast.walk(tree) if isinstance(n,ast.AsyncFunctionDef) and n.name=='performance_watchdog_v11320')
    env={'asyncio':asyncio};exec(compile(ast.Module(body=[method],type_ignores=[]),'watchdog_fixture','exec'),env)
    async def simulate():
        times=iter([10.0,12.5]);sleeps=[]
        async def sleep(value):
            sleeps.append(value)
            if len(sleeps)>1:raise asyncio.CancelledError
        with patch.object(asyncio,'get_running_loop',return_value=SimpleNamespace(time=lambda:next(times))),patch.object(asyncio,'sleep',side_effect=sleep),contextlib.redirect_stdout(io.StringIO()) as out:
            try:await env['performance_watchdog_v11320'](SimpleNamespace(_players_in_world_v11645=lambda:False))
            except asyncio.CancelledError:ck(sleeps==[.5,.5],'unchanged watchdog interval')
        ck('blokada petli=2.000s' in out.getvalue() and 'world=idle' in out.getvalue() and 'GC=' in out.getvalue() and 'CPU_procesu=' in out.getvalue(),'idle context without player data')
    asyncio.run(simulate())
    print(f'ROOM / SCORE / LAG v11693: {checks}/{checks} PASS; 38627 rooms cold={cold:.4f}s, 114 appends={incremental:.4f}s; profile reads 7->2',flush=True)
    return checks

if __name__=='__main__':run()
