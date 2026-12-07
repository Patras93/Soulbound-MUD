# -*- coding: utf-8 -*-
"""Compact atlas parity, deterministic room event layout and GC diagnostics."""
import asyncio
import gc
import random
from copy import deepcopy
from sys import getsizeof
from time import perf_counter
from types import SimpleNamespace
from unittest.mock import patch


def reference_events(mod, rooms, spawns, templates, seed, now):
    """The pre-v117.00.11 selection algorithm and canonical eligible list."""
    slot = mod.event_slot(now)
    eligible = mod._eligible_rooms(rooms, spawns, templates)
    if not eligible:
        return ()
    used, result = set(), []
    for index in range(mod.EVENT_COUNT):
        kind, title, rank, count = mod.EVENT_KINDS[(slot + index) % len(mod.EVENT_KINDS)]
        rng = random.Random(mod._hash_int(seed, 'v029-event', slot, index, kind))
        choices = [row for row in eligible if row[0] not in used] or eligible
        room_id, meta = choices[rng.randrange(len(choices))]
        used.add(room_id)
        result.append(dict(type=kind, title=title, rank=rank, count=count,
                           room_id=room_id, stage=int(meta['stage']),
                           base_templates=tuple(meta['templates']), slot=slot,
                           token=f'{slot}:{kind}:{room_id}',
                           expires_at=(slot + 1) * mod.EVENT_ROTATION_SECONDS))
    return tuple(result)


def run():
    from systems import atlas_eq_reads_v11707 as atlas
    from systems.gc_latency_v11711 import GCProbe, gc_latency_probe
    from world import dynamic_world_generator as events
    from core import perf_diagnostics_v11320 as perf
    from validation.current_sale_discovery_guide_v11691_regression import methods
    checks = 0
    def ck(ok, label):
        nonlocal checks
        assert ok, label
        checks += 1
    cat = {'regions': [{'name':str(i), 'room_ids':tuple(f'r{i}_{j}' for j in range(20)),
                        'prefixes':(f'prefix{i}_',)} for i in range(2000)],
           'other':[{'name':'overlap','room_ids':('r0_0','r0_0'), 'prefixes':('prefix0_',)},
                    {'name':'secret', 'collection':'secrets', 'collection_key':'s', 'room_ids':('ignored',)},
                    {'name':'second secret', 'collection':'secrets', 'collection_key':'s'}],
           'empty': []}
    categories = {key:{'label':key} for key in cat}
    class DB:
        history = {1:{'r0_0','prefix1_3'},2:{'r2_3'}}
        secrets = {1:{'s'},2:set()}
        def discovered_room_ids(self, aid): return self.history[aid].copy()
        def collection_entry_ids(self, aid, key): return self.secrets[aid].copy()
    db = DB(); a = SimpleNamespace(server=SimpleNamespace(db=db), account_id=1)
    b = SimpleNamespace(server=a.server, account_id=2)
    old = atlas._latest_index
    try:
        atlas._latest_index = None
        t = perf_counter(); index = atlas.prepare_atlas_index(cat); cold = perf_counter()-t
        ck(len(index.rooms)==40000,'all indexed rooms')
        ck(index.rooms['r0_1'] is index.rooms['r0_2'],'share immutable singleton')
        ck(len(index.rooms['r0_0'])==2 and len(index.prefixes['prefix0_'])==2,'duplicates and overlaps')
        ck(len(index.collections['secrets']['s'])==2 and 'ignored' not in index.rooms,'collection precedence')
        # Compare only the per-key value containers; excludes dictionary and
        # token sizes, which are present in both implementations.
        previous_bytes = sum(getsizeof(set(value)) for value in index.rooms.values())
        compact_bytes = sum(getsizeof(value) for value in {id(v):v for v in index.rooms.values()}.values())
        ck(compact_bytes < previous_bytes / 10,'fewer distinct allocated containers')
        s = atlas.atlas_state_v11707(a,cat,categories)
        ck(s['regions']['found']==2 and s['other']['complete'] and not s['empty']['complete'],'exact/prefix/collection semantics')
        ck(atlas.atlas_state_v11707(b,cat,categories)['regions']['found']==1,'separate character')
        copied = deepcopy(cat)
        ck(atlas.prepare_atlas_index(copied) is index,'equal catalogue refresh reuses index')
        with patch.object(index,'add_rooms',wraps=index.add_rooms) as add:
            ck(atlas.atlas_state_v11707(a,copied,categories)==s and add.call_args.args[1]==set(),'equal refresh keeps room history')
            db.history[1].add('r5_1')
            ck(atlas.atlas_state_v11707(a,copied,categories)['regions']['found']==3 and add.call_args.args[1]=={'r5_1'},'only new room')
        db.history[1].remove('r0_0'); db.secrets[1].clear()
        ck(atlas.atlas_state_v11707(a,copied,categories)['other']['found']==0,'deletion and collection change live')
        copied['regions'][0]['name']='changed'
        changed = deepcopy(copied); changed['regions'][0]['room_ids']=('r5_1',)
        ck(atlas.prepare_atlas_index(changed) is not index,'changed catalogue invalidates')
        state=atlas.atlas_state_v11707(a,changed,categories)
        ck(state['regions']['rows'][0]['found'] and state['regions']['rows'][0]['name']=='changed','new catalogue reflected')
        state['regions']['rows'][0]['found']=False
        ck(atlas.atlas_state_v11707(a,changed,categories)['regions']['rows'][0]['found'],'independent presentation')
        scope, token=perf.begin('fixture')
        try:
            atlas.atlas_state_v11707(a,cat,categories)
            ck(all(k in scope.phases for k in ('atlas_index_verify','atlas_index_build','atlas_history','atlas_render')),'atlas phase timings')
        finally:
            perf.finish(scope,token,minimum=float('inf'))
    finally:
        atlas._latest_index=old

    templates={'m':{'auto_aggro':False},'n':{'auto_aggro':True},'bad':None}
    rooms={f'r{i}':{'generator_level':i-20} for i in range(1000)}
    rooms['fallback']={'recommended_mastery':37}
    spawns=[(r,t) for r in rooms for t in ('m','n','m')]+[('missing','m'),('fallback','bad'),('fallback','missing')]
    for size in (0,1,2,4,5,6,40,len(spawns)):
        for now in (0,3599,3600,17*3600,123456789):
            for seed in ('seed','inna'):
                sample=spawns[:size]
                ck(events.active_events(rooms,sample,templates,seed,now)==reference_events(events,rooms,sample,templates,seed,now),('rotation parity',size,now,seed))
    # Mutation is visible on each independent layout build, including stage,
    # removed template, duplicate spawns and insertion order.
    rooms['r0']['generator_level']=777; templates.pop('n'); spawns.reverse()
    ck(events.active_events(rooms,spawns,templates,'x',3600)==reference_events(events,rooms,spawns,templates,'x',3600),'mutation parity')
    large={f'r{i}':{'generator_level':i%800+1} for i in range(25000)}
    large_spawns=[(r,'m') for r in large]
    t=perf_counter(); before=reference_events(events,large,large_spawns,templates,'x',3600); baseline=perf_counter()-t
    t=perf_counter(); after=events.active_events(large,large_spawns,templates,'x',3600); optimized=perf_counter()-t
    ck(before==after,'large world parity')

    clock=iter((1.0,1.02,2.0,2.3,3.0,3.8)).__next__
    probe=GCProbe(clock)
    probe.callback('stop',{'generation':0})  # no unmatched start measurement
    for gen in (0,1,2):
        probe.callback('start',{'generation':gen});probe.callback('stop',{'generation':gen})
    ck(tuple(round(t,2) for t in probe.take())==(.02,.30,.80),'measure all GC generations')
    ck(probe.take()==(0.0,0.0,0.0),'reset interval')
    callbacks=tuple(gc.callbacks); policy=(gc.isenabled(),gc.get_threshold())
    try:
        with gc_latency_probe() as actual:
            ck(len(gc.callbacks)==len(callbacks)+1,'install one observer')
            gc.collect(0)  # Test only; production never forces collection.
            ck(actual.take()[0]>0,'real collection measured')
            raise ValueError('fixture')
    except ValueError as exc:
        ck(str(exc)=='fixture','preserve original failure')
    ck(tuple(gc.callbacks)==callbacks and (gc.isenabled(),gc.get_threshold())==policy,'remove observer without GC policy changes')
    # Exercise cancellation of actual watchdog without a running game server.
    Watchdog=methods('server/mud_server.py','MudServer',{'performance_watchdog_v11320'},{'asyncio':asyncio})
    async def cancel_watchdog():
        task=asyncio.create_task(Watchdog().performance_watchdog_v11320())
        await asyncio.sleep(0)
        ck(len(gc.callbacks)==len(callbacks)+1,'watchdog observer live')
        task.cancel()
        await asyncio.gather(task,return_exceptions=True)
        ck(tuple(gc.callbacks)==callbacks,'watchdog cancellation cleans observer')
    asyncio.run(cancel_watchdog())
    print(f'v117.00.11 atlas / room latency: {checks}/{checks} PASS; atlas containers {previous_bytes}->{compact_bytes} B; initial {cold:.4f}s; event layout 25k rooms {baseline:.4f}s -> {optimized:.4f}s',flush=True)
    return checks

if __name__=='__main__':run()
