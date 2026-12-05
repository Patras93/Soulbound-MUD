# -*- coding: utf-8 -*-
"""Atlas parity, incremental lookups and isolated synchronous EQ reports."""
import asyncio
import os
import sqlite3
from bisect import bisect_left
from types import SimpleNamespace
from unittest.mock import patch
from time import perf_counter
from systems import atlas_eq_reads_v11707 as hot
from systems.equipment_evolution_stats_v10600 import equipped_evolution_stage
from validation.current_sale_discovery_guide_v11691_regression import methods


def run():
    checks = 0
    def ck(ok, label):
        nonlocal checks
        assert ok, label
        checks += 1
    categories = {key: {'label': key} for key in ('rooms', 'secrets', 'empty')}
    catalog = {'rooms': [{'key': str(i), 'room_ids': tuple(f'r{i}_{j}' for j in range(20)),
                           'prefixes': (f'p{i}_',)} for i in range(2000)],
               'secrets': [{'key':'secret', 'collection':'secrets', 'collection_key':'x',
                            'room_ids':('known',), 'prefixes':('p',)},
                           {'key':'second','room_ids':('known',),'prefixes':('p7_',)}], 'empty': []}
    con = sqlite3.connect(':memory:'); con.row_factory = sqlite3.Row
    con.executescript('''CREATE TABLE exploration_rooms(account_id INTEGER,room_id TEXT);
    CREATE TABLE collection_codex(account_id INTEGER,category TEXT,entry_id TEXT);
    INSERT INTO exploration_rooms VALUES(1,'r2_3'),(1,'p7_1'),(1,'known'),(2,'r3_0');''')
    from storage.db_world_parts_v109.exploration import ExplorationV109Mixin
    from storage.db_world_parts_v109.collections import CollectionsV109Mixin
    class AtlasDB(ExplorationV109Mixin, CollectionsV109Mixin): pass
    db = AtlasDB(); db.conn = con
    Legacy = methods('player/session_mixins/exploration_progress.py','SessionExplorationProgressMixin',
                     {'global_discovery_atlas_state_v1120'},
                     {'bisect_left':bisect_left,'GLOBAL_DISCOVERY_ATLAS_CATEGORIES_V1120':categories})
    class Actor(Legacy):
        def __init__(self, aid): self.account_id = aid; self.server = SimpleNamespace(db=db)
        def global_discovery_atlas_catalog_v1120(self): return catalog
    a, b = Actor(1), Actor(2)
    def state(x): return hot.atlas_state_v11707(x, catalog, categories)
    old = hot._latest_index
    try:
        hot._latest_index = None
        ck(state(a)==a.global_discovery_atlas_state_v1120(),'initial full parity')
        idx = hot._latest_index
        ck(len(idx.rooms)==40001,'exact index')
        ck(state(b)==b.global_discovery_atlas_state_v1120() and hot._latest_index is idx,'shared world, separate players')
        ck(state(a)['secrets']['found']==1,'collection precedence')
        con.execute("INSERT INTO exploration_rooms VALUES(1,'r4_0')")
        con.execute("INSERT INTO collection_codex VALUES(1,'secrets','x')"); con.commit()
        seen=[]; original=idx.add_rooms
        def tracked(found, rooms): seen.append(set(rooms)); return original(found, rooms)
        with patch.object(idx,'add_rooms',side_effect=tracked):
            ck(state(a)==a.global_discovery_atlas_state_v1120(),'additive history and collection')
            ck(seen==[{'r4_0'}],'only new room matched')
            ck(state(a)['secrets']['complete'] and seen[-1]==set(),'no repeated room matching')
        view=state(a); view['rooms']['rows'][2]['found']=False
        ck(state(a)['rooms']['rows'][2]['found'],'returned view cannot corrupt index')
        con.execute("DELETE FROM exploration_rooms WHERE account_id=1 AND room_id='r2_3'")
        con.execute("DELETE FROM collection_codex WHERE account_id=1"); con.commit()
        ck(state(a)==a.global_discovery_atlas_state_v1120(),'room and collection deletion invalidation')
        a.account_id=2
        ck(state(a)==state(b),'character switch')
        a.account_id=1
        replacement={**catalog,'rooms':catalog['rooms']+[{'key':'new','room_ids':('known',)}]}
        ck(hot.atlas_state_v11707(a,replacement,categories)['rooms']['rows'][-1]['found'],'catalog identity invalidation')
        ck(state(a)==a.global_discovery_atlas_state_v1120(),'return to prior catalogue')
        t=perf_counter()
        for _ in range(20): a.global_discovery_atlas_state_v1120()
        baseline=perf_counter()-t
        t=perf_counter()
        for _ in range(20): state(a)
        optimized=perf_counter()-t
    finally:
        hot._latest_index=old; con.close()

    con=sqlite3.connect(':memory:'); con.row_factory=sqlite3.Row
    con.executescript('''CREATE TABLE equipment(account_id INTEGER,slot TEXT,item_id TEXT);
    CREATE TABLE inventory(account_id INTEGER,item_id TEXT,quantity INTEGER);
    CREATE TABLE v106_item_instances(instance_id TEXT PRIMARY KEY,account_id INTEGER,item_id TEXT,evolution_stage INTEGER);
    CREATE TABLE v106_equipped_instances(account_id INTEGER,slot TEXT,instance_id TEXT);
    CREATE TABLE v106_stored_instances(instance_id TEXT PRIMARY KEY,account_id INTEGER,storage_kind TEXT,container TEXT);
    CREATE TABLE equipment_upgrades_v03042(account_id INTEGER,item_id TEXT,upgrade_level INTEGER);
    INSERT INTO inventory VALUES(1,'gear',12),(2,'gear',1);
    INSERT INTO equipment VALUES(2,'body','gear');
    INSERT INTO v106_item_instances VALUES('foreign',2,'gear',4);
    INSERT INTO v106_equipped_instances VALUES(2,'body','foreign');
    INSERT INTO equipment_upgrades_v03042 VALUES(1,'gear',3),(2,'gear',9);''')
    slots=[f'slot{i}' for i in range(12)]
    con.executemany("INSERT INTO equipment VALUES(1,?,'gear')",[(s,) for s in slots])
    con.executemany("INSERT INTO v106_item_instances VALUES(?,1,'gear',?)",[(s,i%11) for i,s in enumerate(slots)])
    con.executemany('INSERT INTO v106_equipped_instances VALUES(1,?,?)',[(s,s) for s in slots]); con.commit()
    from storage.db_inventory_parts_v109.equipment import EquipmentV109Mixin
    from storage.db_inventory_parts_v109.forge import ForgeV109Mixin
    class BaseDB(EquipmentV109Mixin, ForgeV109Mixin): pass
    Facade=methods('storage/database.py','Database',{'equipment','equipment_upgrade_level_v03042'},
                   {'eq_report_read_v11707':hot.eq_report_read_v11707},BaseDB)
    db=Facade(); db.conn=con;db._v106_shadow_slots_disposable_copy=True;db._v106_shadow_item_catalog={'gear':{'type':'armor'}}
    actor=SimpleNamespace(server=SimpleNamespace(db=db),account_id=1)
    trace=[]; con.set_trace_callback(trace.append)
    def batch():
        result=[]
        for _ in range(5):
            snapshot={}
            rows=db.equipment(1)
            result.append([(r['slot'],db.equipment_upgrade_level_v03042(1,r['item_id']),
                         equipped_evolution_stage(db,1,r['slot'],r['item_id'],read_snapshot=snapshot)) for r in rows])
        return result
    with patch.dict(os.environ,{'SOULBOUND_V106_STAGING':'1'}):
        trace.clear(); reference=batch(); reads_before=len(trace); trace.clear();changes=con.total_changes
        with hot.eq_report_v11707(actor):
            actual=batch(); reads_after=len(trace)
            ck(reference==actual,'exact equipped physical stages and upgrades')
            ck(reads_after==8 and reads_before==95,'real SELECT count')
            ck(db.equipment_upgrade_level_v03042(2,'gear')==9,'other account not cached')
            rows=db.equipment(1); rows.clear()
            ck(len(db.equipment(1))==12,'copy of cached mutable rows')
            ck(equipped_evolution_stage(db,2,'body','gear')==4,'other account ledger')
        ck(con.total_changes==changes and not con.in_transaction,'no writes or commits')
        ck(hot._EQ.get() is None and not hasattr(actor,'_read_only_equipment_cache_v1262'),'report scope released')
        con.execute("UPDATE equipment_upgrades_v03042 SET upgrade_level=5 WHERE account_id=1")
        con.execute("UPDATE v106_item_instances SET evolution_stage=10 WHERE instance_id='slot0'");con.commit()
        with hot.eq_report_v11707(actor):
            ck(db.equipment_upgrade_level_v03042(1,'gear')==5 and equipped_evolution_stage(db,1,'slot0','gear')==10,'new report sees changes')
        con.execute('UPDATE inventory SET quantity=11 WHERE account_id=1'); con.commit()
        try:
            with hot.eq_report_v11707(actor): equipped_evolution_stage(db,1,'slot0','gear')
        except RuntimeError as exc: ck('liczba kopii' in str(exc),'corrupt ledger still rejected')
        else: raise AssertionError('ledger audit bypassed')
        ck(hot._EQ.get() is None,'cleanup on exception')
    con.close()

    # Compare the real legacy and new presentation paths, including equipped rows.
    mix=methods('player/session_mixins/inventory_equipment.py','SessionInventoryEquipmentMixin',
                {'equipment_v11705','equipment_v11707','equipment_lines_v11707','equipment_footer_v11705'},
                {'SOUL_MAX_LEVEL':800,'soul_tier_title_for_class':lambda *a:'test',
                 'ITEMS':{'gear':{'name':'Pancerz','slot':'body','defense':9,'stats':{'strength':2}}},
                 'v03042_upgraded_display_name':lambda n,l:n,'v03042_upgrade_defense_bonus':lambda *a:0,
                 'crossover_text_v3001':lambda *a:'','CLASS_SET_STAT_NAMES':{'strength':'Siła'}})
    con=sqlite3.connect(':memory:'); con.execute('CREATE TABLE stats(v INTEGER)'); con.execute('INSERT INTO stats VALUES(10)'); con.commit()
    class Render(mix):
        account_id=1
        def __init__(self):
            self.character=SimpleNamespace(soul_weapon='Młot',soul_level=1,soul_tier=1,class_name='Mec',soul_power=lambda:10,soul_xp=0,soul_xp_to_next=lambda:100,soul_weapon_class_bonus_text=lambda:'test',character_level=1)
            self.server=SimpleNamespace(db=SimpleNamespace(conn=con,equipment_upgrade_level_v03042=lambda *a:0)); self.out=[]
        def normalize_description_query(self,s):return str(s).lower()
        def equipped_item_rows(self):return [{'slot':'body','item_id':'gear'}]
        async def send(self,s):
            assert hot._EQ.get() is None and '_read_only_equipment_cache_v1262' not in vars(self)
            self.out.append(s)
            await asyncio.sleep(0)
        def stat(self):
            cache=getattr(self,'_read_only_equipment_cache_v1262',None)
            if cache is not None and 'fixture' in cache:return cache['fixture']
            v=con.execute('SELECT v FROM stats').fetchone()[0]
            if cache is not None:cache['fixture']=v
            return v
        def equipment_bonus_totals(self):return dict.fromkeys(('strength','dexterity','constitution','intelligence','willpower','hp','mana'),self.stat())
        defense=magic_defense=effective_strength=effective_dexterity=effective_constitution=effective_intelligence=effective_willpower=stat
        def crypt_set_bonus_text(self):return 'Krypta '+str(self.stat())
        def astral_set_bonus_text(self):return 'Astral '+str(self.stat())
        def class_set_status_lines(self):return ['Klasa '+str(self.stat())]
        def regional_set_status_lines(self):return ['Region '+str(self.stat())]
        async def inspect_equipped_v1225(self, arg):self.out.append('inspect '+arg)
        async def auto_equip_best_v03040(self):self.out.append('auto')
    async def render():
        a=Render()
        for mode in ('','info','details'):
            a.out.clear();await a.equipment_v11705(mode);expected=a.out[:]
            a.out.clear();await a.equipment_v11707(mode);ck(a.out==expected,'output parity '+mode)
        a.out.clear();await a.equipment_v11707('info 1');ck(a.out==['inspect 1'],'inspect route')
        a.out.clear();await a.equipment_v11707('auto');ck(a.out==['auto'],'write route outside snapshot')
        con.execute('UPDATE stats SET v=20');con.commit();a.out.clear();await a.equipment_v11707('info')
        ck(any('Siła 20' in line for line in a.out),'new rendering after stat change')
    asyncio.run(render());con.close()
    print(f'v117.00.7 atlas / EQ: {checks}/{checks} PASS; 20 atlas states {baseline:.4f}s -> {optimized:.4f}s; EQ fixture SQL {reads_before}->{reads_after}',flush=True)
    return checks

if __name__=='__main__':run()
