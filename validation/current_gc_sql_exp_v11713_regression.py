# -*- coding: utf-8 -*-
"""Adaptive GC, privacy-safe SQLite latency, exact terrain index and output parity."""
import asyncio
import ast
from pathlib import Path
import io
import sqlite3
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import patch, Mock
from time import perf_counter


def run():
    from systems import gc_policy_v11712 as gc, sqlite_latency_v11713 as sql
    from core import perf_diagnostics_v11320 as perf, mines_threat as threat
    from data import catalog_mutations as cm, rooms as room_module, mobs as mob_module
    from storage.database import _DeferredCommitConnection
    from validation.current_sale_discovery_guide_v11691_regression import methods
    checks = 0
    def ck(ok, label):
        nonlocal checks
        assert ok, label
        checks += 1
    p = gc.GCPolicy(0, 100*gc.MIB, (700,10,10))
    m = p.baseline
    ck(p.full_age_limit == gc.MAX_FULL_AGE, 'initial age')
    p.collected(2, 120, m, idle=True, recovered=0, reason='idle')
    ck(p.full_age_limit == 180*60, 'first zero recovery doubles')
    ck(p.choose(120+90*60,m,0,idle=False) is None,'defer unnecessary full collection')
    ck(p.choose(120+180*60,m,0,idle=False)==(2,'age'),'next full deadline')
    p.collected(2, 120+180*60, m, recovered=0, reason='age')
    ck(p.full_age_limit==360*60,'second zero recovery doubles')
    p.collected(2, 20000, m, recovered=0, reason='age')
    ck(p.full_age_limit==360*60,'bounded six-hour ceiling')
    ck(p.choose(20000+90*60,None,0,idle=False)==(2,'age'),'missing telemetry restores deadline')
    ck(p.choose(20001,m+gc.PRESSURE_BYTES,0,idle=False)==(2,'memory'),'pressure still immediate')
    ck(p.choose(20001,m+gc.PRESSURE_BYTES,0,idle=False,transaction=True) is None,'transaction remains protected')
    ck(p.choose(20001,m,700,idle=False)==(0,'young'),'young collection still active')
    p.collected(2,20002,m,recovered=0,reason='memory')
    ck(p.full_age_limit==90*60,'pressure resets backoff')
    p.collected(2,20003,m,recovered=0,reason='age')
    p.collected(2,20004,m,recovered=3,reason='age')
    ck(p.full_age_limit==90*60,'nonzero yield resets backoff')
    p.collected(2,20005,None,recovered=0,reason='idle')
    ck(p.full_age_limit==90*60,'no memory never extends')

    raw=sqlite3.connect(':memory:');db=_DeferredCommitConnection(raw)
    old_last, old_suppressed=sql._last.copy(),sql._suppressed.copy()
    try:
        sql._last.clear();sql._suppressed.clear()
        buf=io.StringIO()
        with redirect_stdout(buf), patch.object(sql,'perf_counter',side_effect=[0,0.2,0.3,0.6,6,6.2,7,7.3,8,8.2,9,9.3]):
            cur=db.execute('CREATE TABLE private_test (x TEXT)')
            ck(isinstance(cur,sqlite3.Cursor),'real cursor unchanged')
            db.executemany('INSERT INTO private_test VALUES (?)',[('secret-data',),('secret-data-2',)])
            scope,token=perf.begin('fixture')
            try:
                rows=db.execute('SELECT x FROM private_test').fetchall()
                db.commit()
                ck(scope.sql_queries==1 and scope.sql_commits==1,'command accounting preserved')
            finally:perf.finish(scope,token,minimum=float('inf'))
            try: db.execute('SELECT private-secret FROM nowhere')
            except sqlite3.OperationalError: ck(True,'SQLite error not masked')
            else: raise AssertionError('missing error')
            db.execute('SELECT 1')
        output=buf.getvalue()
        ck('scope=background' in output and 'scope=command' in output,'background and command diagnostics')
        ck('op=commit' in output and 'op=executemany' in output,'fixed operation labels')
        ck('private_test' not in output and 'secret-data' not in output and 'nowhere' not in output,'no SQL or values in diagnostics')
        ck(rows==[('secret-data',),('secret-data-2',)] and not raw.in_transaction,'SQL results and commit intact')
        ck(sql._suppressed.get('execute')==2,'per-operation rate limit')
        with redirect_stdout(buf), patch.object(sql,'perf_counter',side_effect=[14,14.2]):db.execute('SELECT 1')
        ck('pominiete=2' in buf.getvalue(),'suppressed count reported')
        sql._last.clear()
        with redirect_stdout(buf), patch.object(sql,'perf_counter',side_effect=[20,20.2]):
            try: db.execute('SELECT * FROM missing')
            except sqlite3.OperationalError: ck(True,'unthrottled failure propagates')
        ck('failed=1' in buf.getvalue(),'failure flag without error text')
        with db.deferred_commits():
            db.execute('INSERT INTO private_test VALUES (?)',('third',));db.commit()
            ck(raw.in_transaction,'deferred commit preserved')
        ck(not raw.in_transaction and db.execute('SELECT COUNT(*) FROM private_test').fetchone()[0]==3,'deferred final commit')
    finally:
        raw.close();sql._last.clear();sql._last.update(old_last);sql._suppressed.clear();sql._suppressed.update(old_suppressed)

    # Execute exact backup wrapper with a fake clock and no production files.
    source=Path(__file__).resolve().parents[1]/'host_windows.py'
    node=next(n for n in ast.parse(source.read_bytes()).body if isinstance(n,ast.FunctionDef) and n.name=='_backup_safely')
    env={'logging':SimpleNamespace(Logger=object),'perf_counter':iter((1.0,1.4,2.0,2.6)).__next__,'create_backup':Mock(return_value='fixture')}
    exec(compile(ast.Module(body=[node],type_ignores=[]),str(source),'exec'),env)
    all_log,error_log=Mock(),Mock()
    ck(env['_backup_safely']('hourly',all_log,error_log) is True,'backup success unchanged')
    ck(any(c.args[0]=='[PERF BACKUP v11713] reason=%s; wall_ms=%.1f' and c.args[1]=='hourly' and round(c.args[2])==400 for c in all_log.info.call_args_list),'backup duration logged')
    env['create_backup'].side_effect=OSError('fixture')
    ck(env['_backup_safely']('stop',all_log,error_log) is False and error_log.error.called,'backup failure unchanged')

    class Counted(dict):
        scans=0
        def items(self):self.scans+=1;return super().items()
    rooms=Counted({f'r{i}':{'name':f'R{i}','zone':f'Z{i%100}'} for i in range(40284)})
    # Exact string groups, normal/variant/boss contributions same as old full scan.
    old_index=threat._ZONE_ROOM_INDEX_V11713
    old_zone=threat._ZONE_THREAT_CACHE.copy()
    try:
        threat._ZONE_ROOM_INDEX_V11713=None
        zones=[f'Z{i}' for i in range(100)]
        start=perf_counter();expected={z:[rid for rid,room in rooms.items() if room.get('zone')==z] for z in zones};baseline=perf_counter()-start
        before=rooms.scans
        start=perf_counter();got={z:threat.zone_room_index_v11713(rooms)[z] for z in zones};optimized=perf_counter()-start
        ck(got==expected,'exact zone ordering parity')
        ck(rooms.scans-before==1,'100 full map scans replaced with one')
        ck(threat.zone_room_index_v11713(rooms).get('z0') is None,'not normalized')
        cm.catalog_assign('Z1','ROOMS',rooms,('r0','zone'))
        groups=threat.zone_room_index_v11713(rooms)
        ck('r0' not in groups['Z0'] and groups['Z1'][0]=='r0','tracked move invalidates index')
        cm.catalog_assign({'name':'Nowy','zone':'Z0'},'ROOMS',rooms,('last',))
        ck(threat.zone_room_index_v11713(rooms)['Z0'][-1]=='last','append visible')
        cm.catalog_pop_path('ROOMS',rooms,(),'last')
        ck('last' not in threat.zone_room_index_v11713(rooms)['Z0'],'deletion visible')
        ck(threat.zone_room_index_v11713({'only':{'zone':'Z0'}})=={'Z0':['only']},'catalogue identity isolation')
        small={'a':{'zone':'X'},'b':{'zone':'X'},'c':{'zone':'Y'},'d':{'zone':'X'}}
        profiles={'a':dict(target=10,normal_count=1,variant_count=0,boss_max=None),
                  'b':dict(target=20,normal_count=0,variant_count=1,boss_max=90),
                  'c':dict(target=50,normal_count=1,variant_count=0,boss_max=None),
                  'd':dict(target=100,normal_count=0,variant_count=0,boss_max=100)}
        with patch.object(room_module,'ROOMS',small),patch.object(threat,'v0866_room_spawn_index',return_value={}),patch.object(threat,'v0866_room_threat_profile',side_effect=lambda rid,**kw:profiles[rid]) as prof:
            ck(threat.v0866_zone_threat_profile('X')==dict(min=10,median=10,p80=20,max=20,boss_min=90,boss_max=100,rooms=2),'original threat statistics')
            ck(prof.call_count==3,'only local rooms evaluated')
            ck(threat.v0866_zone_threat_profile('X')['min']==10 and prof.call_count==3,'warm profile retained')
            cm.catalog_assign('Y','ROOMS',small,('a','zone'))
            ck(threat.v0866_zone_threat_profile('X')['min']==20,'zone move invalidates statistics')
            ck(threat.v0866_zone_threat_profile('missing')['rooms']==0,'empty zone')
    finally:
        threat._ZONE_ROOM_INDEX_V11713=old_index
        threat._ZONE_THREAT_CACHE.clear();threat._ZONE_THREAT_CACHE.update(old_zone)
    # Extract actual expareas method to test text and yield without startup or TCP.
    areas=[{'name':f'Area {i}','description':'Opis','id':str(i)} for i in range(20)]
    mix=methods('player/session_mixins/exp_terrain.py','SessionExpTerrainMixin',{'show_exp_areas'}, {'EXP_AREAS':areas,'CHARACTER_MAX_LEVEL':800})
    class Actor(mix):
        character=SimpleNamespace(soul_level=2,character_level=3)
        def __init__(self):self.output=[]
        def character_progression_power(self):return 4
        def exp_area_recommended(self,area):return int(area['id'])%2==0
        def exp_area_category_text(self,area):return 'Kategoria'
        async def send(self,line):self.output.append(line)
    async def report():
        a=Actor();ticks=[]
        async def tick():ticks.append(True)
        t=asyncio.create_task(tick());scope,token=perf.begin('fixture')
        try:await a.show_exp_areas();ck(t.done() and ticks==[True],'cooperative output')
        finally:perf.finish(scope,token,minimum=float('inf'))
        ck(len(a.output)==23 and a.output[2]=='1. Area 0. Kategoria. Opis Polecane dla ciebie.' and a.output[3]=='2. Area 1. Kategoria. Opis','line order and text')
        ck(scope.phases['exp_area_row'][0]==20 and scope.phases['exp_area_send'][0]==20,'row and send diagnostics')
    asyncio.run(report())
    print(f'v117.00.13 GC / SQLite / expareas: {checks}/{checks} PASS; 40284 rooms, 100 zone scans -> 1; {baseline:.4f}s -> {optimized:.4f}s',flush=True)
    return checks

if __name__=='__main__':run()
