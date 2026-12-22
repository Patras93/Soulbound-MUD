"""v117.00.20: exact topology, real damage recovery and current reward paths."""
from __future__ import annotations
import copy
import random
from types import SimpleNamespace
from unittest.mock import patch


def run():
    from world import topology_generator as topo
    from systems.gameplay_balance_v11718 import paid_skill_mana_cost, drain_recovery_from_damage
    from systems.uoss_basic_weapon_shared_v8000 import apply_weapon_hit_series, weapon_after_hit
    from systems.profession_order_rewards_v1406 import product_order_content_level
    from systems.current_catalog_lookup_v11690 import quest_npc_index
    from data import catalog_mutations as cm
    n = 0
    def ck(ok, label):
        nonlocal n
        assert ok, label
        n += 1

    # Compare exact legacy sorting to every role-band optimized topology.
    rng = random.Random(11720)
    roles_all = tuple(topo._ROLE_COMPAT)
    for case in range(32):
        ids = [f"r{i:03}" for i in range(5 + case)]
        roles = {a: rng.choice(roles_all) for a in ids}
        rooms = {a: {"exits": {}} for a in ids}
        for a,b in zip(ids[::3],ids[1::3]):
            topo._connect(rooms,a,'north',b,'south')
        seed = f"test:{case}"
        left,right=ids[:len(ids)//2],ids[len(ids)//2:]
        reference=topo._candidate_links(rooms,left,right,seed,roles)
        ck(topo._best_component_link(rooms,left,right,seed,roles)==(reference[0] if reference else None),'component exact winner')
        for target in (0,1,len(ids)//4,70):
            legacy = copy.deepcopy(rooms)
            actual = copy.deepcopy(rooms)
            candidates=[]
            for i,a in enumerate(ids):
                for b in ids[i+1:]:
                    if b in legacy[a]["exits"].values():continue
                    for da in topo.GENERATED_DIRS:
                        db=topo.OPPOSITE[da]
                        if topo._free(legacy[a],da) and topo._free(legacy[b],db):
                            candidates.append((topo._role_compat(roles[a],roles[b])*10.0+topo._unit(f"{seed}:loop:{a}:{da}:{b}"),a,da,b,db))
            count=0
            for _,a,da,b,db in sorted(candidates,reverse=True):
                if count>=target:break
                if topo._connect(legacy,a,da,b,db):count+=1
            ck(topo._add_semantic_loops(actual,ids,seed,roles,target)==count and actual==legacy,'identical loop edges')
    class Actor:
        current_hp=1
        current_mana=1
        pool=100_000
        def max_hp(self):return 1_000_000
        def max_mana(self):return self.pool
        def equipment_property_totals(self):return {}
        def equipment_mp_cost_multiplier_v11176(self):return .5
        def mec_support_effect_v11149(self):return True

    actor=Actor()
    with patch.dict('os.environ',{'SOULBOUND_V106_STAGING':'0'}):
        for hp,hit,expected in ((7,900_000,7),(500,250,500),(1,0,0)):
            enemy=SimpleNamespace(hp=hp)
            actor.current_hp=actor.current_mana=1
            damage,_,_=apply_weapon_hit_series(enemy,hit,2)
            result=weapon_after_hit(actor,enemy,damage,{'lifesteal_percent':100,'mana_restore_percent':100},{'echo_chance':0})
            ck(result==(0,expected,expected),'actual lost HP only')
        ck(weapon_after_hit(actor,SimpleNamespace(hp=10),99,{'lifesteal_percent':100,'mana_restore_percent':100},{'echo_chance':0},disabled=True)==(0,0,0),'disabled recovery')
    for kind,pct in (('heal',4),('group_heal',6),('regen',3),('drain',2)):
        ck(paid_skill_mana_cost(actor,{'kind':kind},20)==90000*pct//100,'high-pool floor')
        ck(paid_skill_mana_cost(actor,{'kind':kind},0)==0,'mana-free physical unchanged')
        actor.pool=10000
        ck(paid_skill_mana_cost(actor,{'kind':kind},20)==10,'early paid cost unchanged')
        actor.pool=100000
    ck(paid_skill_mana_cost(actor,{'kind':'heal','mec_special':'heal_beam'},20)==5400,'support healing floor')
    ck(paid_skill_mana_cost(actor,{'kind':'damage'},20)==10,'ordinary damage cost unchanged')
    ck(drain_recovery_from_damage(7,.4,100)==7,'drain cannot steal more than lost HP')
    ck(drain_recovery_from_damage(0,.4,100)==0,'no damage no drained life')
    ck(drain_recovery_from_damage(1,.4,1)==1,'early drill retains minimum')
    ck(drain_recovery_from_damage(100,.4,1)==40,'ordinary drain unchanged')
    recipes={'a':{'output':'x','min_profession_level':30},'b':{'output':'x','min_profession_level':60},'c':{'output':'y','min_tool_level':950}}
    ck(product_order_content_level('x',recipes,1000)==30,'real lowest recipe')
    ck(product_order_content_level('y',recipes,1000)==950,'uncapped genuine tier')
    ck(product_order_content_level('gone',recipes,700)==700,'legacy removed recipe retained')
    # Lookup consistency and invalidation even if catalog length is unchanged.
    npcs={'a':{'name':'Same','room':'a','quest':'q1'},'b':{'name':'Same','room':'b','quest_chain':['q2']}}
    normalize=str.lower
    names,links,rooms=quest_npc_index(npcs,normalize)
    ck(names['same']==[npcs['a'],npcs['b']] and links['q2']==[npcs['b']],'same-name order')
    ck(rooms['a']==[npcs['a']],'room index')
    cm.catalog_assign('c','NPCS',npcs,('a','room'),owner=__name__)
    _,links,rooms=quest_npc_index(npcs,normalize)
    ck('a' not in rooms and rooms['c']==[npcs['a']],'room mutation invalidates')
    cm.catalog_assign('q3','NPCS',npcs,('a','quest'),owner=__name__)
    _,links,_=quest_npc_index(npcs,normalize)
    ck('q1' not in links and links['q3']==[npcs['a']],'quest mutation invalidates')
    print(f'v117.00.20 core regression: {n}/{n} PASS',flush=True)
    return n


def run_runtime():
    """Only on the loaded current catalogue, not the historical skill tree."""
    from core.classes_skills import CLASS_SKILLS, CLASSES
    from player.session_mixins.combat_skills import SessionCombatSkillsMixin
    from systems.gameplay_balance_v11718 import recovery_skill
    from systems.economy_income_balance import v1124_quest_stage,v1124_quest_income_target
    from player.session_mixins import quest_progress
    class Actor(SessionCombatSkillsMixin):
        pool=1000
        def max_mana(self):return self.pool
        def equipment_mp_cost_multiplier_v11176(self):return .9
        def mec_support_effect_v11149(self):return False
        def mec_vmax_active_v0319(self):return False
    actor=Actor()
    assert len(CLASSES)==38
    counts={}
    for name, *_ in CLASSES:
        matched=0
        for skill in CLASS_SKILLS[name]:
            base=actor.combat_skill_mana_cost_v11191(skill,name)
            actor.pool=1000
            low=actor.combat_skill_payment_v11720(skill,name)
            actor.pool=100000
            high=actor.combat_skill_payment_v11720(skill,name)
            assert low==int(round(base*.9)),(name,skill['id'],'low cost')
            assert high>=low>=0,(name,skill['id'],'invalid cost')
            if base==0 or not recovery_skill(skill):
                assert high==low,(name,skill['id'],'unrelated cost change')
            elif recovery_skill(skill):
                assert high>=1800,(name,skill['id'],'recovery floor')
            matched+=int(recovery_skill(skill) and base>0)
        counts[name]=matched
    assert len(counts)==38 and sum(counts.values())>0
    # Economic anchors at 700/800 are real quest stages, not the old 600 plateau.
    q=lambda level:{'kind':'kill','level':level,'needed':10}
    assert [v1124_quest_stage(q(i)) for i in (599,600,700,800,900)]==[599,600,700,800,800]
    assert v1124_quest_income_target(q(600))<v1124_quest_income_target(q(700))<v1124_quest_income_target(q(800))
    # Collect progress reads each stock once, including repaired persisted progress.
    class Collect(quest_progress.SessionQuestProgressMixin):
        account_id=1
        def __init__(self):
            self.stock_reads=0; self.quest_reads=0; self.progress=1
            self.server=SimpleNamespace(db=self)
        def quest(self,*args):self.quest_reads+=1;return {'status':'active','progress':self.progress}
        def set_quest_progress(self,aid,qid,p):self.progress=p
        def quest_crafted_item_have_v0333(self,base):self.stock_reads+=1;return 5
    with patch.dict(quest_progress.QUESTS,{'__test11720':{'kind':'collect','needed':5,'target':'test','track_craft_progress':True}}):
        c=Collect()
        assert c.quest_progress_for_turnin('__test11720')==(5,True)
        assert (c.stock_reads,c.quest_reads,c.progress)==(1,1,5)
    print(f'v117.00.20 runtime balance: {len(counts)} classes, {sum(counts.values())} paid recovery skills, economy + quest stock PASS',flush=True)


if __name__=='__main__':run()
