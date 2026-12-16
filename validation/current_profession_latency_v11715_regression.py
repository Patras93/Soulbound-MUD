# -*- coding: utf-8 -*-
"""Real SQLite, task-local profession timers, adaptive idle GC and guide repair."""
import asyncio
import io
import sqlite3
import tempfile
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


def run():
    from core import perf_diagnostics_v11320 as perf
    from systems import gc_policy_v11712 as gc
    from systems.room_search_index_v11710 import refresh_room_index
    from storage.database import Database
    from player.session_mixins.crafting import SessionCraftingMixin
    from player.session_mixins.gathering_actions import SessionGatheringActionsMixin
    from systems.equipment_crafting_recipe_v10600 import plan_recipe_ingredients
    from time import perf_counter
    from collections import deque
    checks = 0

    def ck(ok, label):
        nonlocal checks
        assert ok, f'v117.00.15 {label}'
        checks += 1

    # Actual gathering method preserves its wait, then aborts exactly as before
    # if moved to the herbalist workshop while waiting.
    async def timers():
        calls, messages = [], []
        async def send(msg): messages.append(msg)
        actor = SimpleNamespace(character=SimpleNamespace(room_id='meadow'),
            account_id=1, combat_mob_key=None, send=send,
            server=SimpleNamespace(db=SimpleNamespace(item_qty=lambda *a:1,
                                                     tool=lambda *a:{'level':1})),
            profession_ready=lambda:(True,0), profession_level_for_tool=lambda *a:1,
            profession_action_seconds=lambda *a:9)
        async def sleep(seconds):
            calls.append(seconds)
            actor.character.room_id='herbalist_hut'
        scope, token = perf.begin('herb')
        with patch.object(perf, 'perf_counter', side_effect=[10,19,19.02]), patch.object(perf.asyncio, 'sleep', sleep):
            scope.start = 10
            await SessionGatheringActionsMixin.gather_herb(actor)
            elapsed = perf.finish(scope,token,minimum=float('inf'))
        ck(calls==[9],'unchanged gameplay timer')
        ck(abs(scope.intentional_wait-9)<1e-8 and abs(elapsed-.02)<1e-8,'herb work excludes timer')
        ck('Zbiór przerwany' in messages[-1],'after-wait cancellation condition intact')
        scope,token=perf.begin('parent')
        try:
            async def child():
                ck(perf.current() is None,'inherited scope not attributed to background task')
                await perf.intentional_sleep(0)
                perf.note_sql(.5)
            await asyncio.create_task(child())
            ck(scope.intentional_wait==0 and scope.sql_queries==0,'background wait and SQL do not pollute parent')
            await perf.intentional_sleep(0)
            ck(scope.intentional_wait>=0,'own timer recorded')
            async def cancel_sleep(_): raise asyncio.CancelledError
            with patch.object(perf.asyncio,'sleep',cancel_sleep):
                try: await perf.intentional_sleep(9)
                except asyncio.CancelledError: ck(True,'timer propagates cancellation')
                else: raise AssertionError('cancel swallowed')
        finally: perf.finish(scope,token,minimum=float('inf'))
        ck(perf.current() is None,'scope restored')
    asyncio.run(timers())

    model=gc.GCPolicy(0,100*gc.MIB,(700,10,10));m=model.baseline
    model.collected(2,120,m,idle=True,recovered=0,reason='idle')
    model.collected(0,200,m)
    model.choose(201,m,0,idle=False)
    ck(model.choose(300,m,0,idle=True) is None,'zero-yield backoff applies to next idle period')
    ck(model.choose(120+90*60,m,0,idle=True)==(2,'idle'),'first idle half deadline')
    model.collected(2,120+90*60,m,idle=True,recovered=0,reason='idle')
    start=model.last_full
    model.collected(0,start+30,m)
    model.choose(start+31,m,0,idle=False)
    ck(model.choose(start+90*60,m,0,idle=True) is None,'six-hour age uses three-hour idle minimum')
    ck(model.choose(start+180*60,m,0,idle=True)==(2,'idle'),'second half deadline')
    ck(model.choose(start+100,m+gc.PRESSURE_BYTES,0,idle=True)==(2,'memory'),'pressure still overrides')
    ck(model.choose(start+360*60,m,0,idle=False)==(2,'age'),'hard deadline still overrides')
    ck(model.choose(start+300,m,700,idle=True,transaction=True) is None,'no GC in open transaction')
    ck(model.choose(start+300,None,0,idle=True)==(2,'idle'),'missing telemetry restores conservative idle preference')
    model.collected(2,start+310,m,idle=True,recovered=1,reason='idle')
    ck(model.full_age_limit==gc.MAX_FULL_AGE,'recovering objects resets backoff')

    with tempfile.TemporaryDirectory(prefix='sb-current-profession-latency-') as td:
        db=Database(str(Path(td)/'test.sqlite'))
        try:
            a=db.create_account('fixture-one','test-fixture-pass')
            b=db.create_account('fixture-two','test-fixture-pass')
            big=10**30
            for aid in (a,b):
                db.profession(aid,'Zielarstwo')
                db.tool(aid,'herbalism')
                db.save_profession(aid,'Zielarstwo',140,big+aid,99)
                db.save_tool(aid,'herbalism',130,big+aid,100)
                db.set_achievement_metric_max(aid,'fixture_metric',12)
                ck(db.unlock_achievement(aid,'fixture_tier','Fixture','I'),'initial achievement')
            legacy=super(Database,db)
            scope,token=perf.begin('legacy')
            for _ in range(20):
                legacy.profession(a,'Zielarstwo');legacy.tool(a,'herbalism')
                legacy.set_achievement_metric_max(a,'fixture_metric',10)
                legacy.unlock_achievement(a,'fixture_tier','Fixture','I')
            perf.finish(scope,token,minimum=float('inf'))
            old_commits=scope.sql_commits
            before=db.conn.total_changes
            scope,token=perf.begin('optimized')
            for _ in range(20):
                pr=db.profession(a,'Zielarstwo');tool=db.tool(a,'herbalism')
                assert (pr['level'],pr['xp'],pr['actions'])==(140,big+a,99)
                assert (tool['level'],tool['xp'],tool['uses'])==(130,big+a,100)
                assert db.set_achievement_metric_max(a,'fixture_metric',10)==12
                assert not db.unlock_achievement(a,'fixture_tier','Fixture','I')
            perf.finish(scope,token,minimum=float('inf'))
            ck(old_commits==80 and scope.sql_commits==0,'80 redundant commit calls eliminated')
            ck(db.conn.total_changes==before,'read-only hot paths no writes')
            ck(db.profession(b,'Zielarstwo')['xp']==big+b,'account isolation')
            ck(db.profession(a,'Nowa')['level']==1 and db.tool(a,'new_tool')['uses']==0,'lazy profile initialization')
            ck(db.set_achievement_metric_max(a,'zero',0)==0 and db.conn.execute('SELECT value FROM achievement_progress WHERE account_id=? AND metric=?',(a,'zero')).fetchone() is not None,'missing zero metric initialized')
            ck(db.set_achievement_metric_max(a,'fixture_metric',15)==15,'increasing metric persists')
            ck(db.unlock_achievement(a,'fixture_tier_2','Fixture','II'),'new achievement persists')
            ck(not db.unlock_achievement(a,'fixture_tier_2','Fixture','II'),'duplicate achievement suppressed')
            try:
                with db.conn.deferred_commits():
                    db.save_profession(a,'Zielarstwo',141,big+2,100)
                    ck(db.profession(a,'Zielarstwo')['level']==141,'read own uncommitted write')
                    raise RuntimeError('fixture rollback')
            except RuntimeError as exc:
                assert str(exc)=='fixture rollback'
            ck(db.profession(a,'Zielarstwo')['level']==140,'rollback still owns progression')
            # Removing the receipt must never make the fast path trust the
            # saturated legacy mirror.
            db.conn.execute('DELETE FROM big_number_live_keyed_receipt_v10400 WHERE account_id=? AND kind=? AND source_key=?',(a,'profession','Zielarstwo'))
            try:
                try: db.profession(a,'Zielarstwo')
                except ValueError: ck(True,'exact XP still fails closed')
                else: raise AssertionError('corruption accepted')
            finally: db.conn.rollback()
            # 600 candidate IDs, with fish in the final IDs (a worst-case pool).
            ids=tuple(f'fish_{i:04d}' for i in range(600))
            for aid, iid, qty in ((a,ids[-2],1),(a,ids[-1],3),(b,ids[0],100)):
                db.conn.execute('INSERT INTO profession_storage(account_id,container,item_id,quantity) VALUES(?,?,?,?)',(aid,'net',iid,qty))
            db.conn.execute('INSERT INTO inventory(account_id,item_id,quantity) VALUES(?,?,?)',(a,ids[-1],1))
            db.conn.execute('INSERT INTO profession_storage(account_id,container,item_id,quantity) VALUES(?,?,?,?)',(a,'wrong',ids[0],99))
            db.conn.commit()
            class Cook(SessionCraftingMixin):
                account_id=a
                server=SimpleNamespace(db=db)
                def recipe_container_for_item(self,iid): return 'net'
            cook=Cook()
            recipe={'pooled_ingredient_pool':ids,'pooled_ingredient_count':3}
            scope,token=perf.begin('legacy_pool')
            old=[]
            for iid in ids:
                old.extend([iid]*min(3-len(old),cook.available_recipe_item(iid)))
                if len(old)==3:break
            perf.finish(scope,token,minimum=float('inf'));old_queries=scope.sql_queries
            scope,token=perf.begin('bulk_pool')
            new=cook.recipe_pooled_ingredient_choices(recipe)
            perf.finish(scope,token,minimum=float('inf'))
            ck(new==old==[ids[-2],ids[-1],ids[-1]],'exact pool ordering, storage and inventory')
            ck(old_queries==1200 and scope.sql_queries==4,'600-candidate pool: 1200 SELECT -> 4')
            ck(cook.recipe_distinct_ingredient_choices({'distinct_ingredient_pool':ids,'distinct_ingredient_count':3})==[ids[-2],ids[-1]],'distinct pool behavior')
            plan=plan_recipe_ingredients(db,a,dict(recipe,ingredients={ids[-1]:1}),cook.recipe_container_for_item)
            ck(plan[0]=={ids[-1]:3,ids[-2]:1},'overlapping reservation shares stock')
            db.conn.execute('DELETE FROM profession_storage WHERE account_id=? AND container=?',(a,'net'));db.conn.commit()
            ck(plan_recipe_ingredients(db,a,recipe,cook.recipe_container_for_item) is None,'after-timer re-read sees changed stock')
            ck(cook.recipe_pooled_ingredient_choices(recipe)==[ids[-1]],'no stale cache in subsequent calls')
            ck(db.recipe_stock_v11715(b,{ids[0]:'net'})[ids[0]]==100,'bulk inventory account isolation')
        finally: db.conn.close()

    # Bucket repair parity with a fresh rebuild, shared aliases and stable ties.
    class Actor:
        def normalize_room_query(self,value): return str(value).lower()
        def room_search_aliases(self,rid,room): return {rid,room['name'].lower(),'shared'}
    actor=Actor()
    rooms={f'r{i}':{'name':f'N{i%2}', 'zone':'Z'} for i in range(40000)}
    initial=refresh_room_index(actor,rooms,(id(rooms),len(rooms),0,1,1),0,None,deque())
    for i in range(120):
        rooms[f'r{i}']={'name':'New','zone':'Y'}
    stamp=(id(rooms),len(rooms),0,2,1)
    start=perf_counter();repaired=refresh_room_index(actor,rooms,stamp,3601,initial,deque());repair_seconds=perf_counter()-start
    rebuilt=refresh_room_index(actor,rooms,stamp,3601,None,deque())
    ck(repaired[2]==rebuilt[2],'identical zones, aliases, exact results after repair')
    ck(repaired[2][1]['shared']==list(rooms),'shared alias stable ordering')
    ck(repaired[2][0]['y']==[f'r{i}' for i in range(120)],'zone name ties preserve insertion order')
    ck(repaired[5]=={},'memo invalidation remains')
    print(f'v117.00.15 profession latency: {checks}/{checks} PASS; 80 -> 0 redundant commits; pool 1200 -> 4 SELECT; 40000-room repair {repair_seconds:.4f}s',flush=True)
    return checks


if __name__=='__main__': run()
