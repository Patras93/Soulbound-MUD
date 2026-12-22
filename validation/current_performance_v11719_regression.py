"""Current scheduling and real AUTO EQ parity. No production data."""
import ast
import asyncio
import copy
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


def run_gc():
    from systems import gc_policy_v11712 as gc
    p=gc.RuntimeGCPolicy(0,1000*gc.MIB,(700,10,10))
    m=p.baseline
    checks=0
    def ck(ok,label):
        nonlocal checks
        assert ok,label
        checks+=1
    ck(p.choose(120,m,700,idle=True)==(0,'young'),'no boot full scan')
    p.collected(0,120,m,idle=True)
    ck(p.choose(1800,m,0,idle=True)==(2,'idle'),'first quiet full scan at 30 min')
    ck(p.choose(5400,m,0,idle=False) is None,'defer age with connected clients')
    ck(p.choose(10800,m,0,idle=False)==(2,'age_hard'),'bounded first active age')
    ck(p.choose(5400,m,700,idle=False)==(0,'young'),'young remains eligible')
    p.collected(2,1800,m,idle=True,recovered=0,reason='idle')
    start=p.last_full
    ck(p.full_age_limit==10800,'zero recovery doubles soft ceiling')
    p.collected(0,start+30,m)
    p.choose(start+31,m,0,idle=False)
    ck(p.choose(start+5400,m,0,idle=True) is None,'no half-limit scan')
    ck(p.choose(start+10799,m,0,idle=True) is None,'full backoff')
    ck(p.choose(start+10800,m,0,idle=True)==(2,'age'),'quiet soft deadline')
    ck(p.choose(start+10800,m,0,idle=False) is None,'defer soft deadline with clients')
    ck(p.choose(start+21600,m,0,idle=False)==(2,'age_hard'),'second hard limit')
    ck(p.choose(start+100,m+gc.PRESSURE_BYTES,0,idle=False)==(2,'memory'),'measured pressure overrides')
    ck(p.choose(start+21600,m+gc.PRESSURE_BYTES,700,idle=True,transaction=True) is None,'transaction protected')
    ck(p.choose(start+5400,None,0,idle=False)==(2,'age'),'missing telemetry conservative')
    p.collected(2,start+10800,m,idle=True,recovered=0,reason='age')
    p.collected(0,p.last_full+30,m)
    start=p.last_full
    ck(p.full_age_limit==21600,'six hour soft maximum')
    ck(p.choose(start+21600,m,0,idle=False) is None,'soft six hour deferred')
    ck(p.choose(start+43200,m,0,idle=False)==(2,'age_hard'),'twelve hour hard maximum')
    p.collected(2,start+100,m,idle=False,recovered=0,reason='memory')
    ck(p.full_age_limit==gc.MAX_FULL_AGE,'pressure resets backoff')
    p.collected(2,start+200,m,idle=True,recovered=2,reason='idle')
    ck(p.full_age_limit==gc.MAX_FULL_AGE,'positive recovery resets backoff')
    ck(p.choose(p.last_full+31,m,1,idle=False)==(0,'young'),'sparse allocation remains collected')
    print(f'v117.00.19 runtime GC: {checks}/{checks} PASS',flush=True)
    return checks


def run_auto_eq():
    """Compare exact retained historical AUTO EQ body and new live method."""
    from core import perf_diagnostics_v11320 as perf
    from core.classes_skills import RACES, CLASSES
    from data.items import ITEMS
    from player.character import Character
    from player.session import Session
    from player.session_mixins import inventory_equipment as native
    from storage.database import Database
    from systems.atlas_eq_reads_v11707 import _EQ
    from systems.equipment_shadow_slots_v10600 import prepare_on_disposable_copy
    root=Path(__file__).resolve().parents[1]
    historical=root/'player/session_methods_v4200/inventoryequipment_part02.py'
    old_node=next(n for n in ast.parse(historical.read_bytes()).body
                  if isinstance(n,ast.AsyncFunctionDef) and n.name=='auto_equip_best_v03040')
    # Historical standalone helper has the same body as the originally pinned
    # native method. Keep the historical file and its source audit untouched.
    env=dict(vars(native))
    exec(compile(ast.fix_missing_locations(ast.Module(body=[copy.deepcopy(old_node)],type_ignores=[])),str(historical),'exec'),env)
    old=env['auto_equip_best_v03040']
    checks=0
    def ck(ok,label):
        nonlocal checks
        assert ok,label
        checks+=1
    def clean(actor):
        return _EQ.get() is None and not any(k in vars(actor) for k in ('_read_only_equipment_cache_v1262','_burst_reads_v11681'))
    class Actor(Session):
        async def send(self,message,**kwargs):
            assert clean(self),'no read scope across output'
            self.messages.append(message)
            await asyncio.sleep(0)
        async def return_socketed_gems(self,*args,**kwargs):
            assert clean(self),'no read scope across jewelry writes'
            return await super().return_socketed_gems(*args,**kwargs)
    with tempfile.TemporaryDirectory(prefix='sb-auto-eq-11719-') as td:
        db=Database(str(Path(td)/'test.sqlite'))
        try:
            race=next(x for x in RACES if x[0]=='Cyborg')
            cls=next(x for x in CLASSES if x[0]=='Mec')
            slots=('head','body','hands','feet','necklace','ring','earring','charm','accessory')
            class CountedCatalog(dict):
                scans=0
                def items(self):
                    self.scans+=1
                    return super().items()
            catalog=CountedCatalog()
            for slot in slots:
                for i in range(6):
                    iid=f'fixture_auto_{slot}_{i}'
                    catalog[iid]=dict(name=iid,type='armor',slot=slot,defense=10+i,
                                      required_class='Mec',required_class_mastery=1,
                                      stats=dict(strength=20+i,dexterity=40+i,constitution=20+i),
                                      properties=dict(max_hp_pct=i,magic_damage_pct=i),
                                      affix='dexterity',affix_amount=5+i,attack=i,magic_attack=i)
            catalog['fixture_auto_locked']=dict(name='locked',type='armor',slot='body',defense=999999,required_class='Mec',required_class_mastery=9999)
            catalog['fixture_auto_foreign']=dict(name='foreign',type='armor',slot='head',defense=999999,required_class='Mag')
            with patch.dict(ITEMS,catalog):
                actors=[]
                for i in range(2):
                    name=f'FixtureAuto{i}'
                    aid=db.create_account(f'fixture-auto-{i}','fixture-password')
                    db.create_character(aid,name,race,cls,dict.fromkeys(('nom','gen','dat','acc','ins','loc','voc'),name))
                    a=Actor(SimpleNamespace(db=db,party_sessions=lambda *args,**kw:[]),None,None)
                    a.account_id=aid;a.character=Character.from_row(db.character_for_account(aid))
                    a.character.character_level=140
                    a.current_hp=a.current_mana=999999
                    a.combat_mob_key=None;a.messages=[]
                    for item_id in catalog:
                        db.add_item(aid,item_id,2 if item_id.endswith('_5') and catalog[item_id]['slot'] in ('ring','earring') else 1)
                    for slot in ('head','body','necklace'):
                        db.equip(aid,slot,f'fixture_auto_{slot}_0')
                    db.equip(aid,'ring1','fixture_auto_ring_0')
                    db.equip(aid,'ring2','fixture_auto_ring_1')
                    db.set_equipment_upgrade_level_v03042(aid,'fixture_auto_body_3',8)
                    db.world_tier_v021(aid)
                    actors.append(a)
                prepare_on_disposable_copy(db.conn,catalog,confirm_disposable_copy=True)
                db._v106_shadow_slots_disposable_copy=True
                db._v106_shadow_item_catalog=catalog
                a,b=actors
                def snapshot(actor):
                    return ([(row['slot'],row['item_id']) for row in db.equipment(actor.account_id)],
                            actor.current_hp,actor.current_mana,actor.messages[:])
                async def measure(actor,fn):
                    scope,token=perf.begin('auto_eq_fixture')
                    try:
                        await fn(actor)
                    finally:
                        perf.finish(scope,token,minimum=float('inf'))
                    return snapshot(actor),scope
                with patch.dict('os.environ',{'SOULBOUND_V106_STAGING':'1'}):
                    prior_scans=catalog.scans
                    old_state,old_scope=asyncio.run(measure(a,old))
                    new_state,new_scope=asyncio.run(measure(b,native.SessionInventoryEquipmentMixin.auto_equip_best_v03040))
                    ck(old_state==new_state,'exact slot, resource and user-message parity')
                    ck(new_scope.sql_queries < old_scope.sql_queries,'actual SQLite queries reduced')
                    ck(new_scope.phases['eq_auto_score'][0]<old_scope.phases['eq_auto_score'][0],'duplicate and best rescoring avoided')
                    chosen=dict(new_state[0])
                    ck(chosen['ring1']==chosen['ring2']=='fixture_auto_ring_5','two owned copies equipped')
                    ck(chosen['earring1']==chosen['earring2']=='fixture_auto_earring_5','two owned earrings equipped')
                    ck(chosen['body']!='fixture_auto_locked' and chosen['head']!='fixture_auto_foreign','eligibility preserved')
                    ck(clean(a) and clean(b),'no scope retained')
                    ck(catalog.scans==prior_scans,'equip validates one catalog key, no global catalog scans')
                    b.messages.clear()
                    again,again_scope=asyncio.run(measure(b,native.SessionInventoryEquipmentMixin.auto_equip_best_v03040))
                    ck(again[0]==new_state[0] and any('najmocniejsze' in line for line in again[3]),'repeat is unchanged')
                    b.combat_mob_key='fixture-battle';b.messages.clear()
                    refused,_=asyncio.run(measure(b,native.SessionInventoryEquipmentMixin.auto_equip_best_v03040))
                    ck(refused[0]==new_state[0] and any('aktywnej walki' in line for line in refused[3]),'combat guard preserved')
                    ck(clean(b),'guard leaves no scope')
                    ck(snapshot(a)==old_state,'other account left unchanged')
                    from systems.equipment_shadow_slots_v10600 import attach_by_item
                    try:
                        attach_by_item(db.conn,b.account_id,'body','not_owned_or_known',catalog,confirm_disposable_copy=True)
                    except ValueError:
                        ck(snapshot(b)==refused,'invalid catalog item rejected without mutation')
                    else:
                        raise AssertionError('invalid catalog item accepted')

                    print(f'v117.00.19 AUTO EQ: {checks}/{checks} PASS; SQLite queries {old_scope.sql_queries}->{new_scope.sql_queries}; scoring calls {old_scope.phases["eq_auto_score"][0]}->{new_scope.phases["eq_auto_score"][0]}',flush=True)
        finally:
            db.conn.close()
    return checks


if __name__=='__main__':
    run_gc()
