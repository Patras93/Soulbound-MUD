# -*- coding: utf-8 -*-
"""Pure catalogue invalidation, actual sales, atlas and guide compatibility."""
import ast
import asyncio
from collections import deque
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import time

ROOT = Path(__file__).resolve().parents[1]


def methods(relative, klass, names, env, base=object):
    node = next(n for n in ast.parse((ROOT / relative).read_bytes()).body
                if isinstance(n, ast.ClassDef) and n.name == klass)
    node.body = [n for n in node.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name in names]
    assert len(node.body) == len(names)
    node.bases = [ast.Name(id='Base', ctx=ast.Load())]
    env['Base'] = base
    exec(compile(ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[])), relative, 'exec'), env)
    return env[klass]


def run():
    from systems import current_hotpaths_v11691 as hot
    from data import catalog_mutations as m, items as item_module
    from storage.db_shared import normalize_lookup_text as old_normalize
    from network.protocol_gameplay_utils import find_by_name as historical
    from player.session_mixins.sales_parts_v109 import resources
    from player.session_mixins import guide_navigation as guide
    from core import classes_skills, mines_threat
    from core import perf_diagnostics_v11320 as perf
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
    saved_index = hot._sale_index
    saved_journal = m.ITEM_MUTATIONS_V11691
    saved_generation = m.ITEMS_GENERATION_V11320
    saved_old = getattr(historical, '_v0715_cache', None)
    try:
        m.ITEM_MUTATIONS_V11691 = deque(maxlen=4096)
        for value in ('Żółć ŁĄKI','  A_b-c!  ','İﬀ 123','A中B','foo\u0301','Strażnik','𝟚','K','',None,42):
            ck(hot.fast_normalize(value) == old_normalize(value), ('normalization',value))
        items = Counted({f'eq_{i}':{'name':f'Żelazny miecz {i}','aliases':(f'broń {i}',)} for i in range(203100)})
        items.update(first={'name':'Pierwszy','aliases':('Duplikat',)}, second={'name':'Duplikat'}, unique={'name':'Unikalna szabla XQ'})
        def old(q):
            with patch.object(item_module,'ITEMS',items):
                return historical(items,q)
        historical._v0715_cache = None
        hot._sale_index = None
        hot.prepare_sale_index(items)
        for query in ('eq_203099','Broń 50','Duplikat','Unikalna szabla','miecz','xyzbrak',''):
            ck(hot.sale_item_lookup(items,query)==old(query),('legacy sale',query))
        initial = items.scans
        m.catalog_assign({'name':'Nowy miecz','aliases':('Duplikat',)},'ITEMS',items,('new',))
        ck(hot.sale_item_lookup(items,'nowy miecz')[0]=='new' and items.scans==initial,'new dynamic item, zero rescans')
        ck(hot.sale_item_lookup(items,'duplikat')[0]=='first','first exact precedence after append')
        m.catalog_update_path('ITEMS',items,(),{'new2':{'name':'Nowy pancerz'},'new3':{'name':'Nowy talizman'}})
        ck(hot.sale_item_lookup(items,'nowy pancerz')[0]=='new2' and items.scans==initial,'batch append')
        ck(hot.sale_item_lookup(items,'nowy') is None,'partial ambiguity after append')
        m.catalog_assign('Zmieniony','ITEMS',items,('new','name'))
        ck(hot.sale_item_lookup(items,'zmieniony')[0]=='new' and items.scans==initial+1,'same-size rename rebuild')
        ck(hot.sale_item_lookup(items,'nowy miecz') is None,'old alias removed')
        m.catalog_pop_path('ITEMS',items,(),'first')
        ck(hot.sale_item_lookup(items,'duplikat')[0]=='second','delete first exact, preserve order')
        items['direct']={'name':'Dopisany poza API'}
        ck(hot.sale_item_lookup(items,'dopisany poza api')[0]=='direct','untracked length change rebuild')
        tiny={'a':{'name':'A'}}
        ck(hot.sale_item_lookup(tiny,'a')==('a',tiny['a']),'different catalogue never shares index')
        m.catalog_assign({'name':'B'},'ITEMS',tiny,('b',));m.ITEM_MUTATIONS_V11691.clear()
        ck(hot.sale_item_lookup(tiny,'b')==('b',tiny['b']),'missing journal fails back to full rebuild')
        other={'b':{'name':'B z innego katalogu'}}
        ck(hot.sale_item_lookup(other,'b')[1] is other['b'],'fresh mapping identity')
        # Execute the shipped sale handler; no legacy pricing or write is changed.
        fixture={'locked':{'name':'Chroniony','type':'armor'}, 'free':{'name':'Wolny miecz','type':'armor'}}
        class Sale(resources.SalesResourcesV109Mixin):
            account_id=1
            def __init__(self):
                self.messages=[];self.character=SimpleNamespace(room_id='shop',silver=0,gold=0,mithril=0)
                self.removed=[];self.saved=[];self.quantity=2;self.equipped=1;self.xp=[]
                self.server=SimpleNamespace(db=SimpleNamespace(item_qty=lambda *a:self.quantity,
                    equipment=lambda *a:[{'item_id':'free'}]*self.equipped,
                    shop_resale_total_v1175=lambda aid,i,n,normal:normal,
                    remove_item=self.remove,save_character=lambda c:self.saved.append(c.silver)))
            def remove(self,*args):self.removed.append(args);return True
            def parse_numbered_inventory_query(self,q):
                return (int(q[0]),q[2:]) if q and q[0].isdigit() else (None,q)
            def owned_single_sale_candidates(self,q):return []
            def item_is_protected_v1280(self,i):return i=='locked'
            def market_buyer_rejects_item(self,*a):return False
            def generic_item_is_sellable(self,*a):return True
            def generic_item_sale_allowed_here(self):return True
            def generic_item_sale_value(self,*a):return {'silver':120,'gold':0,'mithril':0}
            def generic_item_sale_buyer_name(self):return 'test'
            async def gain_charisma_from_sale(self,v):self.xp.append(v)
            async def send(self,s):self.messages.append(s)
        async def sale_test():
            actor=Sale()
            await actor.sell_resource('chroniony');ck(not actor.removed and 'chroniony' in actor.messages[-1],'protected sale refused')
            await actor.sell_resource('1 wolny miecz');ck(not actor.removed and 'założony' in actor.messages[-1],'equipped copy refused')
            actor.quantity=0
            await actor.sell_resource('wolny miecz');ck(not actor.removed and 'Nie masz' in actor.messages[-1],'unowned refused')
            actor.quantity=2
            await actor.sell_resource('2 wolny miecz');ck(actor.removed==[(1,'free',1)] and actor.saved==[120] and actor.xp==[120],'one free copy, exact currency and charisma')
        with patch.object(item_module,'ITEMS',fixture),patch.object(resources,'ITEMS',fixture),patch('systems.published_28_expansion.sale_coins',side_effect=lambda n:n),patch('systems.published_29_creation.trade_price',side_effect=lambda r,n,k:n):
            asyncio.run(sale_test())
    finally:
        hot._sale_index=saved_index
        m.ITEM_MUTATIONS_V11691=saved_journal
        m.ITEMS_GENERATION_V11320=saved_generation
        historical._v0715_cache=saved_old
        hot._normalized_text.cache_clear()
    # Run exact current atlas code with real classification and isolated authored rooms.
    from bisect import bisect_left
    rooms = {'ocean_platform':{'name':'Port','zone':'Test','exits':{}},
             'ocean_oil':{'name':'Platforma naftowa','zone':'Morze','exits':{}},
             'land':{'name':'Platforma lądowa','zone':'Miasto','exits':{}},
             'beach':{'name':'Platforma','zone':'Wybrzeże','exits':{}},
             'v1600_new':{'name':'Dolina','zone':'Dolina','exits':{}},
             'ruin':{'name':'Kamień','zone':'Ruiny','exits':{}},
             'uoss_boss':{'name':'Boss','zone':'Arena','uoss_superboss_key':'boss','exits':{}}}
    categories={k:{'label':k} for k in ('regions','cities','islands','dungeons','platforms','ruins','superbosses','secrets')}
    env=dict(ROOMS=rooms,NPCS={},MOB_TEMPLATES={},MOB_SPAWNS=[],time=time,
        GLOBAL_DISCOVERY_ATLAS_CATEGORIES_V1120=categories,_GLOBAL_ATLAS_CATALOG_CACHE_V11644=None,
        GUIDE_CITY_HUBS_V0522={},POSTAL_CITY_HUBS_V0522={},V0800_ZONE_ROOM_IDS={},V018_EXPEDITIONS={},
        CATACOMB_LEVELS_V0900={},ARCHIPELAGO_DUNGEONS_V0900={},V020_MEGADUNGEONS={},V013_FRONTIER_SPECS={},
        V013_FRONTIER_SIDE=0,UNDERWATER_DUNGEONS={},v0140_surface_secret_room_ids=lambda:(),
        normalize_lookup_text=hot.cached_normalize,bisect_left=bisect_left)
    Atlas=methods('player/session_mixins/exploration_progress.py','SessionExplorationProgressMixin',
        {'global_discovery_place_v1120','global_discovery_atlas_catalog_v1120','global_discovery_atlas_state_v1120'},env)
    a=Atlas();a.account_id=1;a.server=SimpleNamespace(db=SimpleNamespace(discovered_room_ids=lambda aid:{'beach','ruin'},collection_entry_ids=lambda *a:[]))
    first=a.global_discovery_atlas_catalog_v1120()
    expected={f'platform:{rid}' for rid,r in rooms.items() if rid=='ocean_platform' or ('platform' in old_normalize(r['name']) and ('ocean' in old_normalize(rid) or 'ocean' in old_normalize(r['zone']) or 'wybrzez' in old_normalize(r['zone'])))}
    ck({r['key'] for r in first['platforms']}==expected,'atlas exact platform classification')
    ck(len(first['ruins'])==1 and len(first['regions'])==1 and len(first['superbosses'])==1,'other atlas categories unchanged')
    ck(a.global_discovery_atlas_state_v1120()['platforms']['found']==1,'live per-player discoveries')
    prior=m.ATLAS_GENERATION_V11650
    m.catalog_assign('ruin','ROOMS',rooms,('v1600_new','exits','north'))
    ck(m.ATLAS_GENERATION_V11650==prior and a.global_discovery_atlas_catalog_v1120() is first,'exit-only edit never rebuilds atlas')
    m.catalog_assign('Nowa Dolina','ROOMS',rooms,('v1600_new','zone'))
    after=a.global_discovery_atlas_catalog_v1120()
    ck(after is not first and after['regions'][0]['name']=='Nowa Dolina','actual atlas change invalidates')
    # Compare indexed guide to actual historical resolver, including numbered
    # ordinary rooms and every protected dungeon-floor alias.
    env={}
    Guide=methods('player/session.py','Session',{'_v11644_get_room_index','find_room_matches','_find_room_matches_v11691','rooms_in_exact_zone','shortest_path','shortest_path_within_floor_v11340'},env,guide.SessionGuideNavigationMixin)
    Guide._v11644_room_index=None
    a=Guide();old=guide.SessionGuideNavigationMixin()
    rooms={'room_a':{'name':'Komnata 12','zone':'Las','exits':{'east':'room_b'}},
           'room_b':{'name':'Komnata 13','zone':'Las','exits':{'west':'room_a','down':'room_c'}},
           'room_c':{'name':'Inne piętro','zone':'Loch','exits':{'up':'room_b'}}}
    a.server=old.server=SimpleNamespace(world=SimpleNamespace(ensure_runtime_room=lambda rid:None))
    with patch.object(classes_skills,'ROOMS',rooms),patch.object(guide,'ROOMS',rooms),patch.object(guide,'GUIDE_DESTINATION_ALIASES',{}),patch.object(mines_threat,'GUIDE_DESTINATION_ALIASES',{}):
        for q in ('Komnata 12','13','komnata','las','krypta 10','wieza 12','deep dungeon floor 0','kopalnia 20'):
            ck(a.find_room_matches(q)==old.find_room_matches(q),('route search',q))
        m.catalog_assign('Nowa 12','ROOMS',rooms,('room_a','name'))
        ck(a.find_room_matches('Nowa 12')==['room_a'],'same-length room rename invalidates')
        ck(a.shortest_path('room_a','room_c')==old.shortest_path('room_a','room_c'),'normal path unchanged')
        parser=lambda rid:1 if rid in ('room_a','room_b') else 2
        ck(a.shortest_path_within_floor_v11340('room_a','room_b',parser,1)==[('east','room_b')],'floor path unchanged')
        ck(a.shortest_path_within_floor_v11340('room_a','room_c',parser,1) is None,'cannot cross floor')
    print(f'SALE / DISCOVERY / GUIDE v11691: {checks}/{checks} PASS; 203k items, dynamic additions zero catalogue rescans',flush=True)
    return checks

if __name__=='__main__':run()
