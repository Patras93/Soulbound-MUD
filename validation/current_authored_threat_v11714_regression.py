# -*- coding: utf-8 -*-
"""Static difficulty, forecast and reward tests. No production DB or battles."""
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import patch

from systems.authored_threat_v11714 import (
    authored_stage, apply_fixed_floor, fixed_floors, live_template, risk_bonus,
    FIXED_KEY, STAGE_KEY, SAFE, RANK_HP)


def run():
    from systems.adaptive_combat import adaptive_encounter_stage_v2325
    from core.character_resources import character_hp_base, class_passive_profile
    from core.classes_skills import CLASSES
    from core.archetypes.chaos import CLASS_SPECS as chaos
    from core.archetypes.expansion import CLASS_SPECS as expansion
    from data import mobs
    from systems import adaptive_switch_v102006 as switch
    from player.session_mixins import combat_damage
    from player.session_mixins.combat_damage_parts_v109.incoming_damage import CombatIncomingV109Mixin
    from player.session_mixins.combat_damage_parts_v109.consider_rating import CombatRatingV109Mixin
    from validation.current_global_rebalance_v11664_regression import MockSession
    from systems.progression_rebalance_v11664 import live_kill_reward_v11664
    from config.balance import STAT_XP_REWARD_MULTIPLIER
    from systems.seasons_v117 import scale_template
    count=0
    def ck(ok,label):
        nonlocal count
        assert ok, f'v117.00.14: {label}'
        count+=1
    stages=(1,50,100,101,130,200,300,500,799,800,801,1240,1600,3000,60000,10**9,10**12)
    for rank in RANK_HP:
        previous=(0,0)
        for stage in stages:
            floor=fixed_floors(stage,rank)
            ck(all(a<=b<=SAFE for a,b in zip(previous,floor)),(rank,stage,'monotone'))
            previous=floor
            old={'generator_level':stage,'rank':rank,'max_hp':100,'damage':10,'drops':{'ore':.2},'gold':5,'quest_target':'x'}
            template=apply_fixed_floor(deepcopy(old))
            ck((template==old) if stage<=100 else (template[STAGE_KEY]==stage and template[FIXED_KEY]),'stage contract')
            ck(template['max_hp']>=100 and template['damage']>=10,'no reductions')
            ck(all(template[k]==old[k] for k in ('drops','gold','quest_target')),'content immutable')
            ck(apply_fixed_floor(template)==template,'idempotent')
    for key in ('training_dummy','source_xp_exact','uoss_superboss','uoss_unique_superboss_key','boss_companion_v1281','ai_ephemeral_summon_v1160','v117_auto_level'):
        t={'generator_level':1240,'max_hp':100,'damage':10,key:True}
        ck(apply_fixed_floor(deepcopy(t))==t,key+' exception')
    ck(authored_stage({'crypt_floor':60,'generator_level':139})==80,'crypt stage')
    ck(authored_stage({'mythic_crypt_floor':1,'generator_level':116})==116,'mythic stage')
    original={'generator_level':800,'endgame_region_mastery':1240,'max_hp':2045483,'damage':10602,'rank':'normal'}
    t=apply_fixed_floor(deepcopy(original))
    ck((t['max_hp'],t['damage'])==(2827200,169632),'reported scout stage 1240 fixture')
    ck(adaptive_encounter_stage_v2325(t)==1240,'forecast actual stage')
    ck(risk_bonus(1240,235,2.25)==1.,'no extreme gap bonus for underlevelled farming')
    ck(risk_bonus(300,235,1.4)==1.4 and risk_bonus(10,235,.35)==.35,'preserve nearby/old rewards')
    ck(risk_bonus(470,235,2.25)>risk_bonus(705,235,2.25)>1.,'smooth bonus taper')
    a=scale_template(t,120,'normal')
    ck(FIXED_KEY not in a and STAGE_KEY not in a and a['v117_auto_level']==120,'seasonal AUTO isolated')
    with patch.object(mobs,'MOB_TEMPLATES',{'fixture':deepcopy(original)}):
        ck(live_template(SimpleNamespace(),'fixture') is None,'historical eager unchanged')
        ck(live_template(SimpleNamespace(lazy_rooms_v11702=object()),'fixture')[FIXED_KEY],'live applies floor')
    class Probe(CombatIncomingV109Mixin,CombatRatingV109Mixin):
        def __init__(self, hp, action, party, reduction=10, dodge=.29):
            self.current_hp=hp;self.action=action;self.party=party;self._dodge=dodge
            self.character=SimpleNamespace(racial_physical_damage_reduction_percent=lambda:10,
                racial_damage_reduction_percent=lambda:0,class_damage_reduction_percent=lambda:reduction)
        def defense(self):return 965
        def magic_defense(self):return 752
        def dodge_chance(self):return self._dodge
        def consider_adaptive_preview_v11331(self,mob,template):
            return dict(player_hit=self.action/7,player_hits=7,player_action=self.action,
                        party_action=self.party*self.action,enemy_hit=self.consider_enemy_expected_hit(template),current_hp=template['max_hp'])
    hero=Probe(191053,77094,1)
    old_rating=hero.consider_rating(None,original);new_rating=hero.consider_rating(None,t)
    ck(old_rating['label'] in ('porównywalny','korzystny'),'old forecast fixture near reported')
    ck(new_rating['label']=='śmiertelnie groźny' and new_rating['turns_to_die']<=3,'new ordinary action forecast')
    # Every class name, six party sizes; actual rating + defense math, synthetic
    # equal-output profiles, NOT real battles with all class skills and EQ.
    profiles={r[0]:class_passive_profile(r[0]) for r in CLASSES}
    for row in (*chaos,*expansion):profiles[row[0]]={'kind':row[4],'value':row[5]}
    profiles.setdefault('Magitek',class_passive_profile('Magitek'))
    ck(len(profiles)==38,'all playable class names')
    with patch.dict(combat_damage.MOB_TEMPLATES,{'v11714_fixture':t}),patch.object(switch,'_ENABLED',False):
        for name,profile in profiles.items():
            red=round(100*profile['value']) if profile['kind']=='damage_reduction' else 0
            dodge=.29+profile['value'] if profile['kind']=='dodge' else .29
            for party in range(1,7):
                actor=Probe(191053,77094,party,red,dodge)
                mob=SimpleNamespace(template_id='v11714_fixture',alive=True,hp=t['max_hp']-100)
                before=vars(mob).copy()
                combat_damage.SessionCombatDamageMixin.apply_adaptive_mob_scale_v11330(actor,mob)
                ck(vars(mob)==before,(name,party,'no hidden party scaling'))
                rating=actor.consider_rating(mob,t)
                ck(rating['enemy_hit']>60000 and rating['turns_to_die']<=4,(name,party,'dangerous incoming'))
    for stage in (130,200,300,500,800,1240,3000,60000):
        ck(fixed_floors(stage)[1] < character_hp_base(stage,2*stage)*.15,'floor does not one-shot matched synthetic CON')
    actor=MockSession(136)
    old=live_kill_reward_v11664(actor,original,stage=1240,class_levels=(('Mec',133),))
    new=live_kill_reward_v11664(actor,t,stage=800,class_levels=(('Mec',133),))
    ck(all(old[k]==new[k] for k in ('character','soul','class')),'other reward axes unchanged for same authored stage')
    ck(abs(new['stat']*STAT_XP_REWARD_MULTIPLIER-old['stat'])<=2,'one stat multiplier removed at source')
    print(f'v117.00.14 authored threat: {count}/{count} PASS; 38 synthetic class profiles x 6 party sizes; scout HP {t["max_hp"]}, raw damage {t["damage"]}, expected {new_rating["enemy_hit"]}',flush=True)
    return count


if __name__=='__main__':run()
