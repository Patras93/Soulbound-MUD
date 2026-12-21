# -*- coding: utf-8 -*-
"""Current world balance: authored depth, special bosses, finite healing.

No production data. The combat model is a calibration, not measured TTK.
The runtime audit additionally uses the real generated catalogue and lazy world.
"""
import asyncio
from copy import deepcopy
from types import SimpleNamespace
from systems.authored_threat_v11714 import (
    BALANCED_KEY, FIXED_KEY, STAGE_KEY, SAFE, apply_live_balance, restored_depth_stage,
    ethereal_superboss, ethereal_superboss_ceiling, is_fixed_encounter,
    fixed_floors, static_ceiling, periodic_heal_amount, fixed_lifesteal_amount)
from systems.adaptive_combat import adaptive_encounter_stage_v2325, adaptive_combat_rank_v11330

BOSSES = {'nihil_archon':220,'seraph_prime':240,'umbra_regent':260,
          'eclipse_twins':280,'void_leviathan':320,'saint_zero':360,
          'shadow_emperor':420,'aetherion':500}
REWARDS = ('stat_reward','soul_reward','class_xp_reward','character_xp_reward',
           'silver','gold','mithril','drops','quest_target')

def run():
    from core.player_math import character_offensive_build_multiplier, basic_attack_hits_from_dexterity
    from core.character_resources import character_hp_base
    from player.session_mixins.skill_learning import SessionSkillLearningMixin
    from systems.monster_ai import monster_ai_execute_v1160, monster_ai_lifesteal_v1160
    from validation.current_global_rebalance_v11664_regression import MockSession
    from systems.progression_rebalance_v11664 import live_kill_reward_v11664
    count=0
    def ck(ok,label):
        nonlocal count
        assert ok, f'v117.00.17 {label}'
        count+=1
    # All eight unique bosses, reward identity and old source-exact UOSS preserved.
    for key,stage in BOSSES.items():
        old=dict(ethereal_superboss_v1140=True,uoss_unique_superboss_key=key,
                 generator_level=stage,world_boss=True,uoss_superboss_mode='party',
                 max_hp=10**10,damage=10**7,drops={'soul_shard':1.0},
                 stat_reward=345, boss_mechanic=f'ethereal_{key}',
                 class_xp_reward=999, silver=123, damage_type='magic')
        t=apply_live_balance(deepcopy(old))
        ck((t['max_hp'],t['damage'])==ethereal_superboss_ceiling(stage), key+' budget')
        ck(t['max_hp']==t['base_max_hp'] and is_fixed_encounter(t) and FIXED_KEY not in t, key+' fixed without reward marker')
        ck(all(t.get(k)==old.get(k) for k in (*REWARDS,'uoss_unique_superboss_key','boss_mechanic','uoss_superboss_mode')),key+' preserved identity')
        ck(apply_live_balance(t)==t,key+' idempotent')
        s=MockSession(stage)
        ck(live_kill_reward_v11664(s,t,stage=stage,class_levels=(('Mec',stage),))==
           live_kill_reward_v11664(s,old,stage=stage,class_levels=(('Mec',stage),)),key+' payout unchanged')
    for flag in ('training_dummy','source_xp_exact','boss_companion_v1281','ai_ephemeral_summon_v1160','v117_auto_level'):
        old=dict(ethereal_superboss_v1140=True,uoss_unique_superboss_key='aetherion',
                 generator_level=500,max_hp=10**10,damage=10**7,**{flag:True})
        ck(apply_live_balance(deepcopy(old))==old,flag+' exempt')
    old=dict(uoss_unique_superboss_key='yiazmat',generator_level=300,max_hp=4000000,damage=900)
    ck(apply_live_balance(deepcopy(old))==old,'source UOSS untouched')
    # Six endless worlds, Echo, Titan. Stage and budget grow beyond the old
    # 800 plateau without changing raw floor rewards or identities.
    cases=[(lambda n,k=k:dict(ethereal_floor_v1140=n,ethereal_infinite_v1140=k),180,6)
           for k in ('void','holy','shadow')]
    cases += [(lambda n,k=k:dict(v1100_floor=n,v1100_infinite=k),start,5)
              for k,start in [('krypta',180),('wieza',420),('chaos',650)]]
    cases += [(lambda n:dict(v1500_echo_floor=n),280,4),
              (lambda n:dict(v2100_floor=n,v2100_titan='ragnor'),300,2)]
    for tags,base,step in cases:
        previous=(0,0)
        for floor in (300,301,1000,10000,100000):
            stage=base+step*floor
            old=dict(generator_level=800,max_hp=10**18,damage=10**18,stat_reward=170,
                     drops={'ore':.2},**tags(floor))
            t=apply_live_balance(deepcopy(old))
            ck(restored_depth_stage(old)==stage and t[BALANCED_KEY]==stage and t[STAGE_KEY]==stage,'depth '+str(floor))
            ck(adaptive_encounter_stage_v2325(t)==stage and adaptive_encounter_stage_v2325({},old)==stage,'consider room/mob stage')
            ck(t['max_hp']>previous[0] and t['damage']>previous[1],'no plateau')
            ck(all(t.get(k)==old.get(k) for k in REWARDS),'raw loot and rewards')
            ck(apply_live_balance(t)==t,'stable respawn')
            previous=t['max_hp'],t['damage']
    ck(restored_depth_stage(dict(v2100_floor=500,v2100_titan_stage_v11717=3000))==3000,'titan at least source stage')
    ck(restored_depth_stage(dict(v2100_floor=500,v2100_chamber=True))==0,'secret not titan')
    ck(restored_depth_stage(dict(v1500_echo_floor=1000,v117_auto_level=50))==0,'seasonal isolation')
    # Real gameplay method: keep cadence, reduce healing in fixed encounters only.
    class Actor(SessionSkillLearningMixin):
        async def send(self,msg): pass
    actor=Actor()
    for mechanic,affix,every,pct,legacy in (('necro_regen','',4,3,7),
                                           ('void_regen','',4,3,8),
                                           ('astral_regen','',4,3,8),
                                           ('','regenerating',3,2,4)):
        old=dict(name='Probe',generator_level=200,max_hp=100000,damage=1000,
                 boss_mechanic=mechanic,elite_affix=affix)
        t=apply_live_balance(deepcopy(old))
        for row,expected in ((t,pct),(old,legacy)):
            m=SimpleNamespace(hp=row['max_hp']//2,combat_turn=every-2)
            before=m.hp
            asyncio.run(actor.boss_attack_profile(m,row))
            ck(m.hp==before,'no early heal')
            asyncio.run(actor.boss_attack_profile(m,row))
            ck(m.hp-before==(row['max_hp']*expected+50)//100, 'actual periodic heal')
        ck(str(pct) in (t.get('boss_mechanic_text','')+t.get('elite_affix_text','')), 'description')
    vamp=apply_live_balance(dict(name='Vamp',generator_level=200,max_hp=100000,damage=1000,elite_affix='vampiric'))
    m=SimpleNamespace(alive=True,hp=100,combat_turn=1)
    profile=asyncio.run(actor.boss_attack_profile(m,vamp))
    ck(profile['drain_pct']==.25,'one quarter')
    ck(fixed_lifesteal_amount(vamp,1000,.25)==250 and fixed_lifesteal_amount(vamp,0,.25)==0,'actual damage')
    ck(fixed_lifesteal_amount(vamp,10**18,.25)==vamp['max_hp']*4//100,'no overkill healing wall')
    ck(monster_ai_lifesteal_v1160(m,vamp,1000)==0 and m.hp==100,'no duplicate drain')
    # All supporters share a cooldown on the healed target, not one global
    # cooldown: two different encounters/targets can still heal independently.
    t=apply_live_balance(dict(name='Target',generator_level=200,max_hp=100000,damage=1000))
    target=SimpleNamespace(alive=True,hp=t['max_hp']//2,template_id='t')
    target2=SimpleNamespace(alive=True,hp=t['max_hp']//2,template_id='t2')
    world=SimpleNamespace(mob_templates_for_ai_v1160=lambda m:t)
    healers=[SimpleNamespace(alive=True,template_id=f'h{i}') for i in range(6)]
    start=target.hp
    for h in healers:
        monster_ai_execute_v1160(world,h,{'name':'Healer'},{'kind':'heal','target':target},now=100)
    ck(target.hp-start==t['max_hp']*8//100,'six supporters cannot stack')
    monster_ai_execute_v1160(world,healers[0],{}, {'kind':'heal','target':target2},now=100)
    ck(target2.hp-start==t['max_hp']*8//100,'independent target')
    monster_ai_execute_v1160(world,healers[0],{}, {'kind':'heal','target':target},now=114)
    ck(target.hp-start==2*(t['max_hp']*8//100),'healing returns after cooldown')
    # Stage-matched conservative build. Use actual stat/multihit/HP formulas,
    # calibrated to Patras's reported action; no claim of full class skill simulation.
    def output(stat,dex):return stat*character_offensive_build_multiplier(stat)*basic_attack_hits_from_dexterity(dex)
    ref=output(1400,1260)
    for stage in (130,220,500,800,1240,3000,8000,30000,102300,114000):
        action=111497*output(4*stage,3*stage)/ref
        hp=character_hp_base(stage,4*stage)
        norm,atk=static_ceiling(stage)
        boss,boss_atk=static_ceiling(stage,'boss')
        ck(1<norm/action<12 and 4<boss/action<45,'matched build '+str(stage))
        ck(hp/boss_atk>=4,'survival '+str(stage))
        ck(4*action>boss*.03,'positive net boss progress '+str(stage))
        for party in range(1,7):
            super_hp,super_atk=ethereal_superboss_ceiling(stage)
            ck(super_hp/(party*action)<125 and super_atk<=SAFE,'party boss budget '+str((stage,party)))
        # Source reward still respects rank and old-content relevance.
        c=MockSession(stage)
        ordinary=live_kill_reward_v11664(c,{},stage=stage)['character']
        elite=live_kill_reward_v11664(c,{'elite':True},stage=stage)['character']
        worldboss=live_kill_reward_v11664(c,{'world_boss':True},stage=stage)['character']
        trivial=live_kill_reward_v11664(c,{},stage=max(1,stage//10))['character']
        ck(0<trivial<=ordinary<=elite<=worldboss,'rank and relevance '+str(stage))
    print(f'v117.00.17 world balance: {count}/{count} PASS',flush=True)
    return count


def audit_runtime(instance):
    """Real catalogue + actual lazy spawn for the eight arenas & deep families."""
    from data.mobs import MOB_TEMPLATES
    from data.rooms import ROOMS
    from core.mines_threat import v0866_mob_progression_power
    from world.ethereal_wastes import ethereal_floor_id_v1140
    from systems.eternal_glory.infinite import floor_id
    from systems.echo_dungeon_v1500 import echo_floor_id
    from systems.titans_v2100 import chamber_id
    from systems.dungeons_regions import crypt_floor_id
    from collections import Counter
    count=Counter()
    for mid,raw in list(MOB_TEMPLATES.items()):
        if not isinstance(raw,dict):continue
        row=apply_live_balance(dict(raw))
        count['templates']+=1
        if ethereal_superboss(row):
            count['ethereal']+=1
            assert row['max_hp']<=ethereal_superboss_ceiling(row[BALANCED_KEY])[0],mid
        elif is_fixed_encounter(row):
            rank=adaptive_combat_rank_v11330(row)
            stage=row[BALANCED_KEY]
            hi=static_ceiling(stage,rank)
            assert row['max_hp']<=hi[0] and row['damage']<=hi[1],mid
            count['standard']+=1
        if row.get('max_hp',0)>400000000:count['over400m']+=1
        assert all(row.get(k)==raw.get(k) for k in REWARDS),mid
    assert count['ethereal']==8,count
    print('LIVE CATALOG v11717:',dict(count),flush=True)
    def wake(room,stage,*,special=False):
        assert instance.world.ensure_runtime_room(room),room
        instance.world.lazy_rooms_v11702.wake(room)
        mobs=[m for m in instance.world.mobs.values() if m.room_id==room and
              MOB_TEMPLATES[m.template_id].get(BALANCED_KEY)]
        assert mobs,(room,stage)
        for m in mobs:
            row=MOB_TEMPLATES[m.template_id]
            assert m.hp==row['max_hp']==row['base_max_hp'],(room,m.template_id)
            assert row[BALANCED_KEY]>=stage,(room,m.template_id,row[BALANCED_KEY],stage)
            assert adaptive_encounter_stage_v2325(row,ROOMS[room])>=stage
            if special:
                assert ethereal_superboss(row) and row[BALANCED_KEY]==stage,(room,row[BALANCED_KEY],stage)
                high_hp, high_damage = ethereal_superboss_ceiling(stage)
                assert row['max_hp']<=high_hp and row['damage']<=high_damage,room
                print(f"ETHEREAL LIVE {row['name']} stage {stage}: {row['max_hp']} HP / {row['damage']} ATK",flush=True)
            else:
                assert restored_depth_stage(row)>=stage,(room,m.template_id,'missing depth metadata')
                assert v0866_mob_progression_power(row)>=stage
        return mobs
    for k,stage in BOSSES.items():
        arena=f'ethereal_superboss_{k}_arena_v1140'
        mobs=wake(arena,stage,special=True)
        assert any(MOB_TEMPLATES[m.template_id].get('uoss_unique_superboss_key')==k for m in mobs)
    for kind in ('void','holy','shadow'):
        for floor in (300,310):
            wake(ethereal_floor_id_v1140(kind,floor),180+floor*6)
    for kind,start in (('krypta',180),('wieza',420),('chaos',650)):
        for number in (300,310):
            wake(floor_id(kind,number),start+5*number)
    wake(echo_floor_id(300,'boss'),1480)
    wake(echo_floor_id(310,'boss'),1520)
    # Optional titan attached to a real floor; ensure source generated first.
    instance.world.ensure_runtime_room(crypt_floor_id(500))
    wake(chamber_id('titan','crypt',500),1300)
    print('LIVE WORLD BALANCE v11717: 8 superboss arenas, 6 endless families, Echo, Titan PASS',flush=True)

if __name__=='__main__':run()
