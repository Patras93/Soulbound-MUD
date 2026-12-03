# -*- coding: utf-8 -*-
"""Read-only output parity and per-command invalidation for v117.00.5."""
import asyncio
import sqlite3
import sys
from types import SimpleNamespace
from unittest.mock import patch


def run():
    from validation.current_sale_discovery_guide_v11691_regression import methods
    SessionInventoryEquipmentMixin = methods("player/session_mixins/inventory_equipment.py", "SessionInventoryEquipmentMixin", {"equipment", "equipment_v11705", "equipment_footer_v11705"}, {"SOUL_MAX_LEVEL":800, "soul_tier_title_for_class":lambda *a:"test"})
    from systems import seasons_v117
    from data import catalog_mutations as cm
    checks = 0
    def ck(ok, label):
        nonlocal checks
        assert ok, label
        checks += 1
    db = sqlite3.connect(':memory:')
    db.execute('create table stats(value integer)');db.execute('insert into stats values(10)');db.commit()
    trace=[];db.set_trace_callback(trace.append)
    class Actor(SessionInventoryEquipmentMixin):
        def __init__(self):
            self.character=SimpleNamespace(soul_weapon='Młot',soul_level=1,soul_tier=1,class_name='Mec',soul_power=lambda:10,soul_xp=0,soul_xp_to_next=lambda:100,soul_weapon_class_bonus_text=lambda:'test',character_level=1)
            self.messages=[]
        def normalize_description_query(self,s):return str(s).lower()
        def equipped_item_rows(self):return []
        async def send(self,s):
            assert '_read_only_equipment_cache_v1262' not in vars(self)
            self.messages.append(s)
        def stat(self):
            cache=getattr(self,'_read_only_equipment_cache_v1262',None)
            if cache is not None and 'fixture' in cache:return cache['fixture']
            v=db.execute('select value from stats').fetchone()[0]
            if cache is not None:cache['fixture']=v
            return v
        def equipment_bonus_totals(self):return dict.fromkeys(('strength','dexterity','constitution','intelligence','willpower','hp','mana'),self.stat())
        defense=magic_defense=effective_strength=effective_dexterity=effective_constitution=effective_intelligence=effective_willpower=stat
        def crypt_set_bonus_text(self):return 'Krypta '+str(self.stat())
        def astral_set_bonus_text(self):return 'Astral '+str(self.stat())
        def class_set_status_lines(self):return ['Klasa '+str(self.stat())]
        def regional_set_status_lines(self):return ['Region '+str(self.stat())]
    async def eq():
        a=Actor();trace.clear();await a.equipment('info');old=list(a.messages);count=len(trace)
        a.messages.clear();trace.clear();await a.equipment_v11705('info')
        ck(a.messages==old,'identical detailed output')
        ck(count>1 and len(trace)==1,'shared snapshot')
        ck(not db.in_transaction,'read-only')
        a.messages.clear();await a.equipment('');old=list(a.messages)
        a.messages.clear();await a.equipment_v11705('');ck(a.messages==old,'identical short output')
        db.execute('update stats set value=20');db.commit();a.messages.clear();await a.equipment_v11705('info')
        ck(any('Siła: 20' in x or 'Siła 20' in x for x in a.messages),'fresh next command')
        ck('_read_only_equipment_cache_v1262' not in vars(a),'no stale cache')
        return count
    count=asyncio.run(eq());db.close()
    class Base:
        calls=0
        def combat_xp_power_v023(self):return 10
        def exp_area_target_power(self,area,room_id=None):
            self.calls+=1;return self.calls
        async def show_exp_areas(self,q):
            a={'id':'demo','guide':'demo','soul_min':1}
            one=self.exp_area_target_power(a);two=self.exp_area_target_power(dict(a))
            ck(one==two and self.calls==1,'repeated area entry reused')
            await asyncio.sleep(0)
            ck(self.exp_area_target_power(a,'room')!=one,'explicit room never reused')
            with patch.object(cm,'ROOM_NAMES_GENERATION_V11691',cm.ROOM_NAMES_GENERATION_V11691+1):
                ck(self.exp_area_target_power(a)!=one,'map change invalidates')
            with patch.object(seasons_v117,'active_month',return_value=9):
                ck(self.exp_area_target_power(a)!=one,'calendar change invalidates')
            raise ValueError('fixture')
    Session=methods('player/session.py','Session',{'show_exp_areas','exp_area_target_power'},{},Base)
    a=Session()
    fake_modules = {'core.classes_skills':SimpleNamespace(ROOMS={}), 'core.mines_threat':SimpleNamespace(EXP_AREA_TARGET_POWER={}), 'systems.content_registry':SimpleNamespace(MOB_SPAWNS=[])}
    with patch.dict(sys.modules,fake_modules), patch.object(seasons_v117,'active_month',return_value=0):
        try:asyncio.run(a.show_exp_areas(''))
        except ValueError as exc:assert str(exc)=='fixture'
    ck('_v11705_exp_targets' not in vars(a) and '_v11644_expareas_power' not in vars(a),'cleanup on failure')
    ck(a.exp_area_target_power({'id':'demo'})==a.calls,'no cache outside command')
    print(f'v117.00.5 hot paths: {checks}/{checks} PASS; EQ fixture reads {count}->1',flush=True)
    return checks

if __name__=='__main__':run()
