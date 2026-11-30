# -*- coding: utf-8 -*-
"""Catalogue results, live invalidation and menu latency on isolated fixtures."""
import asyncio
import ast
import contextlib
import io
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


def run():
    from systems import current_catalog_lookup_v11690 as lookup
    from data import catalog_mutations as mutations
    from core import perf_diagnostics_v11320 as perf
    from world import generation_systems as gen
    from player.session_mixins import quest_progress as qp
    from player.session_mixins.guide_navigation import SessionGuideNavigationMixin
    prior_indexes = (lookup._resource_index, lookup._npc_index)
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
    items = Counted({f'item{i}': {} for i in range(203100)})
    items.update(ore={}, quality={'base_resource_id':'ore'}, quality2={'base_resource_id':'ore'},
                 orphan={'base_resource_id':'missing'}, chain={'base_resource_id':'quality'})
    def baseline(i):
        base = str(items.get(i, {}).get('base_resource_id') or i)
        return {key for key, row in dict.items(items) if str(row.get('base_resource_id') or key)==base} or {i}
    for key in ('ore','quality','quality2','orphan','missing','chain','item2','unknown'):
        ck(lookup.resource_equivalents(items,key)==baseline(key),('resource',key))
    ck(items.scans==1,'one full catalogue scan, eight queries')
    answer=lookup.resource_equivalents(items,'ore');answer.clear()
    ck(lookup.resource_equivalents(items,'ore')==baseline('ore'),'independent mutable result')
    with patch.object(mutations,'ITEMS_GENERATION_V11320',mutations.ITEMS_GENERATION_V11320+1):
        items['quality2']={'base_resource_id':'wood'}
        ck(lookup.resource_equivalents(items,'ore')==baseline('ore'),'same-length controlled edit')
        ck(lookup.resource_equivalents(items,'wood')==baseline('wood'),'new canonical group')
    items['quality3']={'base_resource_id':'ore'}
    ck(lookup.resource_equivalents(items,'ore')==baseline('ore'),'append')
    del items['quality3']
    ck(lookup.resource_equivalents(items,'ore')==baseline('ore'),'delete')
    ck(lookup.resource_equivalents({'ore':{},'v':{'base_resource_id':'ore'}},'ore')=={'ore','v'},'replacement catalog')
    # Compare actual historical NPC resolver with current production helper.
    from player.session_mixins import guide_navigation as guide
    npcs=Counted({f'npc{i}':{'name':f'Npc {i}', 'room':'a'} for i in range(5000)})
    npcs.update(toren={'name':'Mistrz Toren','room':'a'}, mira={'name':'Mistrzyni Mira','room':'b'}, shadow={'name':'Toren Cienia','room':'later'})
    rooms={'a':{},'b':{}}
    old=SessionGuideNavigationMixin()
    norm=old.normalize_room_query
    with patch.object(guide,'NPCS',npcs),patch.object(guide,'ROOMS',rooms):
        for query in ('toren','Mistrzyni Mira','mira','mistrz','npc12','not found',''):
            ck(lookup.guide_npc_match(npcs,rooms,query,norm)==old.find_guide_npc(query),('npc',query))
        before=npcs.scans
        for _ in range(50):
            assert lookup.guide_npc_match(npcs,rooms,'mira',norm)[0]=='mira'
        ck(npcs.scans==before,'50 exact NPC queries without catalogue scan')
        rooms['later']={}
        ck(lookup.guide_npc_match(npcs,rooms,'toren',norm)==old.find_guide_npc('toren') is None,'newly materialized room introduces ambiguity')
        with patch.object(mutations,'NPCS_GENERATION_V11650',mutations.NPCS_GENERATION_V11650+1):
            npcs['shadow']['name']='Strażnik Cienia'
            ck(lookup.guide_npc_match(npcs,rooms,'toren',norm)==old.find_guide_npc('toren'),'same-length name change')
        del rooms['b']
        ck(lookup.guide_npc_match(npcs,rooms,'mira',norm) is None,'removed room unavailable')
    # One stock calculation uses the exact variant IDs for its container.
    actor=qp.SessionQuestProgressMixin();actor.account_id=1
    calls=[]
    actor.quest_crafted_equivalent_ids_v0333=lambda item: calls.append(item) or ('base','variant')
    db=SimpleNamespace(total_items_across_storage_and_inventory=lambda aid,ids,container: 7,
                       consume_items_across_storage_and_inventory=lambda *a,**kw: True)
    actor.server=SimpleNamespace(db=db)
    with patch.object(qp,'CRAFT_MATERIAL_STORAGE_IDS',{'variant'}):
        ck(actor.quest_collect_storage_container_v03310('base')=='craftbox','legacy container lookup')
        calls.clear();ck(actor.quest_crafted_item_have_v0333('base')==7 and calls==['base'],'one variant scan for stock')
        calls.clear();ck(actor.consume_quest_crafted_items_v0333('base',3) and calls==['base'],'one variant scan for consumption')
    # Actual deterministic event generator, new dictionaries for callers.
    moment=1800000000
    old_cache=gen._V0140_EVENT_LAYOUT_V11690
    try:
        gen._V0140_EVENT_LAYOUT_V11690=None
        with patch.object(gen,'_v0140_active_world_events_uncached',wraps=gen._v0140_active_world_events_uncached) as generate:
            first=gen.v0140_active_world_events(moment)
            ck(first==gen._v0140_active_world_events_uncached(moment),'exact historical events')
            count=generate.call_count
            for _ in range(100):assert gen.v0140_active_world_events(moment)==first
            ck(generate.call_count==count,'100 repeated calls do not reroll')
            first[0]['title']='caller modification'
            ck(gen.v0140_active_world_events(moment)[0]['title']!='caller modification','no shared mutable event')
            next_slot=moment+gen.V014_EVENT_ROTATION_SECONDS
            ck(gen.v0140_active_world_events(next_slot)==gen._v0140_active_world_events_uncached(next_slot),'slot boundary exact')
            with patch.object(gen,'V014_WORLD_SEED','fixture-alternate-seed'):
                ck(gen.v0140_active_world_events(moment)==gen._v0140_active_world_events_uncached(moment),'seed change invalidates')
            with patch.dict(gen.V014_EVENT_DEFS, {next(iter(gen.V014_EVENT_DEFS)):dict(next(iter(gen.V014_EVENT_DEFS.values())),title='fixture')}):
                ck(gen.v0140_active_world_events(moment)==gen._v0140_active_world_events_uncached(moment),'definition edit invalidates')
    finally:gen._V0140_EVENT_LAYOUT_V11690=old_cache
    # PERF detail excludes intentional menu time but preserves real work.
    with patch.object(perf,'perf_counter',side_effect=[100,106]),patch.object(perf,'process_time',side_effect=[1,1]),contextlib.redirect_stdout(io.StringIO()) as out:
        scope,token=perf.begin('quit');elapsed=perf.finish(scope,token,intentional_wait=5.9)
    ck(abs(elapsed-.1)<1e-8 and not out.getvalue(),'menu delay is not slow command')
    with patch.object(perf,'perf_counter',side_effect=[100,107]),patch.object(perf,'process_time',side_effect=[1,2]),contextlib.redirect_stdout(io.StringIO()) as out:
        scope,token=perf.begin('quit');elapsed=perf.finish(scope,token,intentional_wait=6)
    ck(elapsed==1 and 'czas=1.000s' in out.getvalue() and 'oczekiwanie=6.000s' in out.getvalue(),'real slow logout still reported')
    ck(perf.current() is None,'scope restored')
    # Run exact quit handler without logging into a real account.
    from player.session_mixins.command_special_handlers import SessionCommandSpecialHandlersMixin, COMMAND_LOOP_BREAK
    class Quit(SessionCommandSpecialHandlersMixin):
        closed=False;master_account_id=None
        def __init__(self):self.actions=[]
        async def send(self,*a):self.actions.append('notice')
        async def leave_current_character_for_selection(self):self.actions.append('save')
        async def character_selection_flow(self):self.actions.append('menu');return False
        async def login_flow(self):self.actions.append('login');return False
    q=Quit()
    with patch('time.perf_counter',side_effect=[1,3,4,9]):
        result=asyncio.run(q.command_quit_v0490())
    ck(result is COMMAND_LOOP_BREAK and q.closed and q.actions==['notice','save','menu','login'],'quit ordering unchanged')
    ck(q._perf_intentional_wait_v102009==7,'both menu and login waits measured')
    lookup._resource_index, lookup._npc_index = prior_indexes
    print(f'CATALOG / LOGOUT LATENCY v11690: {checks}/{checks} PASS; 203k items one scan, 50 warm NPC lookups zero scans',flush=True)
    return checks

if __name__=='__main__':run()
