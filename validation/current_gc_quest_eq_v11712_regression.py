# -*- coding: utf-8 -*-
"""GC policy, catalogue parity, real SQLite quest reads and AUTO EQ scoring."""
import asyncio
import gc
import sqlite3
from collections import deque
from types import SimpleNamespace
from unittest.mock import patch


def run():
    from systems import gc_policy_v11712 as policy, quest_reads_v11712 as qr
    from systems.atlas_eq_reads_v11707 import _EQ, eq_report_read_v11707
    from systems.current_catalog_lookup_v11690 import resource_equivalents as old_resource
    from data import catalog_mutations as cm, items as item_module, quests as quest_module
    from validation.current_sale_discovery_guide_v11691_regression import methods
    from core import perf_diagnostics_v11320 as perf
    count = 0
    def ck(ok, label):
        nonlocal count
        assert ok, label
        count += 1
    p = policy.GCPolicy(0, 100*policy.MIB, (700, 2, 10))
    ck(p.choose(1,p.baseline,0,idle=False) is None,'no needless collection')
    ck(p.choose(1,p.baseline,700,idle=False)==(0,'young'),'young while playing')
    p.collected(0,1,p.baseline);p.collected(0,2,p.baseline)
    ck(p.choose(3,p.baseline,700,idle=False)==(1,'middle'),'middle while playing')
    ck(p.choose(121,p.baseline,0,idle=False) is None,'defer full during play')
    ck(p.choose(121,p.baseline,0,idle=True)==(2,'idle'),'full at empty server')
    ck(p.choose(121,p.baseline,0,idle=True,transaction=True) is None,'do not pause open transaction')
    p.collected(2,121,p.baseline,idle=True)
    ck(not p.debt and p.young_runs==0 and p.idle_collected,'full resets debt')
    p.collected(0,250,p.baseline)
    ck(p.choose(300,p.baseline,0,idle=True) is None,'do not repeat full every idle poll')
    p.choose(301,p.baseline,0,idle=False)
    ck(p.choose(302,p.baseline,0,idle=True)==(2,'idle'),'new idle interval')
    ck(p.choose(303,p.baseline+policy.PRESSURE_BYTES,0,idle=False)==(2,'memory'),'pressure fallback even with players')
    ck(p.choose(121+policy.MAX_FULL_AGE,None,0,idle=False)==(2,'age'),'bounded age without RSS')
    ck(p.choose(300,p.baseline,1,idle=False)==(0,'young'),'low allocation maintenance')
    original=gc.get_threshold(); enabled=gc.isenabled()
    try:
        gc.enable();gc.set_threshold(700,10,10)
        with policy.suspend_automatic_gc() as saved:
            ck(saved==(700,10,10) and gc.get_threshold()[0]==0 and gc.isenabled(),'explicit policy owns trigger only')
        ck(gc.get_threshold()==(700,10,10),'restore threshold')
        gc.disable()
        with policy.suspend_automatic_gc() as saved:
            ck(saved is None and not gc.isenabled(),'respect intentionally disabled GC')
        gc.enable()
        async def task_test():
            server=SimpleNamespace(sessions={object()},_client_tasks_v11687={},db=SimpleNamespace(conn=SimpleNamespace(in_transaction=False)))
            with patch.object(policy,'memory_reader',return_value=lambda:100*policy.MIB),patch.object(policy.gc,'get_count',return_value=(800,0,0)),patch.object(policy.gc,'collect',return_value=0) as collect:
                task=asyncio.create_task(policy.manage_gc(server))
                await asyncio.sleep(.55)
                ck(collect.call_args_list and all(c.args==(0,) for c in collect.call_args_list),'live task collects young with active connection')
                ck(gc.get_threshold()[0]==0,'task owns scheduling')
                task.cancel();await asyncio.gather(task,return_exceptions=True)
                ck(gc.get_threshold()==(700,10,10),'task cancellation restores automatic GC')
        asyncio.run(task_test())
    finally:
        gc.set_threshold(*original)
        if enabled:gc.enable()
        else:gc.disable()
    ck(gc.get_threshold()==original and gc.isenabled()==enabled,'test restores process GC')
    mem=policy.memory_reader()()
    ck(mem is None or mem>0,'platform memory reader')

    class Counted(dict):
        scans=0
        def items(self):self.scans+=1;return super().items()
    items=Counted({'base':{'name':'Zioło'},'c':{'crafted_base_id_v03054':'base'},'r':{'base_resource_id':'base'},'both':{'crafted_base_id_v03054':'base','base_resource_id':'other'},'other':{'name':'Inne'}})
    items.update({f'i{i}':{'name':'Inny'} for i in range(1000)})
    old_index=qr._index
    try:
        qr._index=None
        with patch.object(cm,'ITEM_MUTATIONS_V11691',deque(maxlen=8)):
            first=qr.prepare_crafted_index(items)
            ck(first['base']=={'c','r','both'} and first['other']=={'both'},'crafted groups both tags')
            for k in ('base','r','both','other','missing'):
                ck(qr.resource_equivalents(items,k)==old_resource(items,k),('canonical resource',k))
            before=items.scans
            cm.catalog_assign({'crafted_base_id_v03054':'base'},'ITEMS',items,('new',))
            ck(qr.prepare_crafted_index(items) is first and items.scans==before and 'new' in first['base'],'append without catalogue scan')
            cm.catalog_assign('other','ITEMS',items,('new','crafted_base_id_v03054'))
            ck('new' not in qr.prepare_crafted_index(items)['base'] and 'new' in first['other'],'tracked rename of variant base')
            cm.catalog_pop_path('ITEMS',items,(),'r')
            ck(qr.resource_equivalents(items,'base')=={'base'},'removed resource invalidated')
            for i in range(12):cm.catalog_assign({'crafted_base_id_v03054':'base'},'ITEMS',items,(f'new{i}',))
            before=items.scans;repaired=qr.prepare_crafted_index(items)
            ck(items.scans==before+1 and all(f'new{i}' in repaired['base'] for i in range(12)),'overflow rebuild')
            ck(qr.prepare_crafted_index({'different':{'base_resource_id':'base'}})['base']=={'different'},'different catalogue isolation')
    finally:qr._index=old_index

    from storage.db_inventory import DatabaseInventoryMixin
    from storage.db_quests import DatabaseQuestMixin
    from systems.crafting_quality import parse_crafting_quality_variant_v0332
    class DBBase(DatabaseInventoryMixin, DatabaseQuestMixin):pass
    Facade=methods('storage/database.py','Database',{'quest','inventory','item_qty','distinct_category_items_v023','total_items_across_storage_and_inventory','_quest_stock_read_v11712'}, {'eq_report_read_v11707':eq_report_read_v11707}, DBBase)
    catalog={'collect':{'name':'Zbiór','kind':'collect','target':'base','needed':4,'giver':'NPC','track_craft_progress':True},
             'stock':{'name':'Zasób','kind':'collect_resource','target':'base','needed':9,'giver':'NPC'},
             'done':{'name':'Gotowe','kind':'kill','needed':1,'giver':'NPC','repeatable':True,'repeat_cooldown':1}}
    for i in range(12):catalog[f'k{i}']={'name':f'Polowanie {i}','kind':'kill','needed':10,'giver':'NPC','description':'Cel'}
    stock_catalog={'base':{'name':'Surowiec'},'variant':{'name':'Wariant','base_resource_id':'base'}}
    Progress=methods('player/session_mixins/quest_progress.py','SessionQuestProgressMixin',
        {'quest_progress_for_turnin','quest_turnin_stock_status','quest_crafted_item_have_v0333',
         'quest_collect_storage_container_v03310','recover_broken_collect_progress_v03310',
         'resource_quest_have','resource_quest_container'},
        {'QUESTS':catalog,'ITEMS':stock_catalog, **{key:set() for key in ('CRAFT_MATERIAL_STORAGE_IDS','FISH_STORAGE_IDS','ORE_STORAGE_IDS','WOOD_STORAGE_IDS','HERB_STORAGE_IDS')}})
    Turnin=methods('player/session_mixins/quest_turnin.py','SessionQuestTurninMixin',
                   {'show_active_quests','show_completed_quests'}, {'QUESTS':catalog,'QUEST_REPEAT_COOLDOWN_SECONDS':3600})
    Offers=methods('player/session_mixins/quest_offers.py','SessionQuestOffersMixin',{'show_hourly_quests'},{'QUESTS':catalog})
    class Legacy(Progress,Turnin,Offers):
        account_id=1
        def __init__(self,db):self.server=SimpleNamespace(db=db);self.output=[];self.quest_list_context=None;self.yields=0
        async def send(self,line):
            assert _EQ.get() is None
            self.output.append(line)
        def quest_crafted_equivalent_ids_v0333(self,base):return ('base','variant')
        def resource_quest_equivalent_ids(self,base):return {'base','variant'}
        def hourly_quest_ids(self):return ['k0','k1']
        def quest_offer_state(self,qid):return 'dostępne'
        def format_duration_short(self,seconds):return str(seconds)
    New=methods('player/session.py','Session',{'show_active_quests','show_completed_quests','show_hourly_quests','quest_crafted_equivalent_ids_v0333','resource_quest_equivalent_ids'},{},Legacy)
    def make_db():
        con=sqlite3.connect(':memory:');con.row_factory=sqlite3.Row
        con.executescript('''CREATE TABLE quests(account_id INTEGER,quest_id TEXT,status TEXT,progress INTEGER,completed_at INTEGER,completion_count INTEGER);
        CREATE TABLE inventory(account_id INTEGER,item_id TEXT,quantity INTEGER);
        CREATE TABLE profession_storage(account_id INTEGER,container TEXT,item_id TEXT,quantity INTEGER);
        INSERT INTO quests VALUES(1,'collect','active',0,0,0),(1,'stock','active',9,0,0),(1,'done','completed',1,1,1),(2,'collect','active',2,0,0);
        INSERT INTO inventory VALUES(1,'base',2),(1,'variant',3),(2,'base',99);''')
        con.executemany('INSERT INTO quests VALUES(1,?,\'active\',5,0,0)',[(f'k{i}',) for i in range(12)]);con.commit()
        db=Facade();db.conn=con;return db
    a_db,b_db=make_db(),make_db();a,b=Legacy(a_db),New(b_db)
    trace_a,trace_b=[],[];a_db.conn.set_trace_callback(trace_a.append);b_db.conn.set_trace_callback(trace_b.append)
    async def reports():
        await a.show_active_quests()
        ticks=[]
        async def other_task():ticks.append('other player')
        t=asyncio.create_task(other_task())
        await b.show_active_quests()
        ck(t.done() and ticks==['other player'],'other tasks scheduled during report')
        await t
        ck(a.output==b.output and a.quest_list_context==b.quest_list_context,'active list exact text and numbering')
        ck(b_db.quest(1,'collect')['progress']==4 and b_db.quest(2,'collect')['progress']==2,'legacy repair preserved, other account untouched')
        a_db.conn.execute('UPDATE inventory SET quantity=0 WHERE account_id=1');a_db.conn.commit()
        b_db.conn.execute('UPDATE inventory SET quantity=0 WHERE account_id=1');b_db.conn.commit()
        a.output.clear();b.output.clear();trace_a.clear();trace_b.clear()
        await a.show_active_quests();await b.show_active_quests()
        ck(a.output==b.output and any('Brakuje' in line for line in b.output),'physical stock re-read on next command')
        before=sum(x.startswith('SELECT') for x in trace_a);after=sum(x.startswith('SELECT') for x in trace_b)
        ck(after<before,('fewer real SELECTs',before,after))
        ck(_EQ.get() is None and '_read_only_equipment_cache_v1262' not in vars(b),'no report scope after send')
        for name in ('show_completed_quests','show_hourly_quests'):
            a.output.clear();b.output.clear();await getattr(a,name)();await getattr(b,name)()
            ck(a.output==b.output and a.quest_list_context==b.quest_list_context,name+' parity')
        return before,after
    old_index=qr._index
    try:
        with patch.object(item_module,'ITEMS',stock_catalog),patch.object(quest_module,'QUESTS',catalog):
            before,after=asyncio.run(reports())
    finally:
        qr._index=old_index;a_db.conn.close();b_db.conn.close()

    from network.protocol_gameplay_utils import v03042_upgrade_defense_bonus, v03042_upgrade_primary_stat, v03042_upgrade_stat_bonus, normalize_lookup_text
    from systems.equipment_multiclass_v3001 import crossover_bonus_v3001
    Inventory=methods('player/session_mixins/inventory_equipment.py','SessionInventoryEquipmentMixin',
        {'auto_equipment_score_v03040','auto_equipment_stat_weight_v11196','auto_equipment_property_weight_v11196'},
        {'class_equipment_base_stat_pair':lambda name:('dexterity','strength'),
         'v03042_upgrade_defense_bonus':v03042_upgrade_defense_bonus,'v03042_upgrade_primary_stat':v03042_upgrade_primary_stat,
         'v03042_upgrade_stat_bonus':v03042_upgrade_stat_bonus,'normalize_lookup_text':normalize_lookup_text,
         'crossover_bonus_v3001':crossover_bonus_v3001})
    Classes=methods('player/session_mixins/class_progression.py','SessionClassProgressionMixin',{'active_class_names','refresh_active_classes'},{})
    class ScoreBase(Inventory,Classes):pass
    Score=methods('player/session.py','Session',{'auto_equipment_score_v03040'},{},ScoreBase)
    con=sqlite3.connect(':memory:')
    class ScoreDB:
        conn=con
        calls=0
        def active_class_names(self,*args):self.calls+=1;return ['Mec']
        def equipment_upgrade_level_v03042(self,*args):return 2
    db=ScoreDB();actor=Score();actor.account_id=1;actor.server=SimpleNamespace(db=db)
    actor.character=SimpleNamespace(class_name='Mec',_active_classes=['Mec'])
    actor.character.active_class_names=lambda:list(actor.character._active_classes)
    candidate={'type':'armor','name':'Test','slot':'body','defense':30,'stats':{'strength':10,'dexterity':15,'willpower':8},'properties':{'max_hp_pct':5,'magic_damage_pct':10},'affix':'strength','affix_amount':4}
    expected=Inventory.auto_equipment_score_v03040(actor,candidate,'test');old_calls=db.calls;db.calls=0
    actual=actor.auto_equipment_score_v03040(candidate,'test');new_calls=db.calls
    ck(actual==expected,'AUTO score identical')
    ck(new_calls==1 and old_calls>new_calls,'one active class read per candidate')
    ck(_EQ.get() is None and '_burst_reads_v11681' not in vars(actor),'AUTO scope released before mutations')
    db.calls=0;actor.auto_equipment_score_v03040(candidate,'test')
    ck(db.calls==1,'no cross-candidate cache')
    con.close()
    print(f'v117.00.12 GC / quests / EQ: {count}/{count} PASS; quest SELECT {before}->{after}; AUTO class reads {old_calls}->{new_calls}',flush=True)
    return count

if __name__=='__main__':run()
