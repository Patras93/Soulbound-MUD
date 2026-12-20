# -*- coding: utf-8 -*-
"""Final live enemy envelope, no production DB, no player-dependent tuning."""
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import patch

from systems.authored_threat_v11714 import (
    SAFE, RANK_HP, BALANCED_KEY, STAGE_KEY, FIXED_KEY, apply_live_balance,
    fixed_floors, static_ceiling, live_template, is_fixed_encounter,
)


def run():
    from systems.adaptive_combat import adaptive_encounter_stage_v2325
    from systems.seasons_v117 import scale_template
    from systems import adaptive_switch_v102006 as switch
    from data import mobs
    from player.session_mixins import combat_damage
    from player.session_mixins.combat_damage_parts_v109.consider_rating import CombatRatingV109Mixin
    from player.session_mixins.combat_damage_parts_v109.incoming_damage import CombatIncomingV109Mixin
    count = 0

    def ck(ok, label):
        nonlocal count
        assert ok, f'v117.00.16 {label}'
        count += 1

    # Both sides of the envelope increase without a level-800 plateau.
    for rank in RANK_HP:
        prior = (0, 0)
        for stage in (101, 130, 200, 300, 599, 799, 800, 801, 1240, 3000, 60000, 10**9, 10**12):
            low = fixed_floors(stage, rank)
            high = static_ceiling(stage, rank)
            ck(all(a <= b <= SAFE and b >= c for a, b, c in zip(low, high, prior)), (stage, rank, 'envelope'))
            prior = high
            for value in (1, 200_000, 10**20):
                original = dict(generator_level=stage, rank=rank, max_hp=value, base_max_hp=value,
                                damage=value, drops={'ore': .2}, stat_reward=19, quest_target='test',
                                character_xp_reward=90, boss_mechanic='test' if rank=='boss' else '')
                # world_boss/normal/rare/etc use the same production rank resolver.
                t = apply_live_balance(deepcopy(original))
                ck(low[0] <= t['max_hp'] <= high[0] and low[1] <= t['damage'] <= high[1], (stage, rank, value))
                ck(t['base_max_hp'] == t['max_hp'] and t[BALANCED_KEY] == stage, 'consistent base/stage')
                ck(all(t[k] == original[k] for k in ('drops','stat_reward','quest_target','character_xp_reward','boss_mechanic')), 'content intact')
                ck(apply_live_balance(t) == t, 'idempotent')

    # Every old special-content exclusion and ordinary starter stage is preserved.
    for key in ('training_dummy','source_xp_exact','uoss_superboss','uoss_unique_superboss_key',
                'boss_companion_v1281','ai_ephemeral_summon_v1160','v117_auto_level'):
        old = {'generator_level':1240, 'max_hp':10**10, 'damage':10**8, key:True}
        ck(apply_live_balance(deepcopy(old)) == old, (key, 'preserved'))
    for stage in (1, 50, 100):
        old = dict(generator_level=stage, max_hp=1200, damage=24)
        ck(apply_live_balance(deepcopy(old)) == old, 'starter unchanged')

    # Real report. Keep XP/risk stage 540, recommendation 599.
    original = dict(name='Władca Nieskończonej Krypty Mordrarintor', crypt_floor=520,
                    generator_level=599, crypt_boss=True, damage_type='magic',
                    max_hp=1407251148, damage=321323, boss_mechanic='abyss_queen')
    boss = apply_live_balance(deepcopy(original))
    ck((boss['max_hp'],boss['damage']) == (11481632,222456),'Mordrarintor reproduction')
    ck(boss[STAGE_KEY] == 540 and boss[BALANCED_KEY] == 599 and adaptive_encounter_stage_v2325(boss) == 599,'keep XP and combat stages distinct')
    ck(boss['boss_mechanic'] == original['boss_mechanic'], 'drain remains')
    for floor in range(1, 1200):
        old = dict(crypt_floor=floor, max_hp=10**12, damage=10**12, crypt_boss=True, generator_level=min(800,79+floor))
        t = apply_live_balance(old)
        ck(t[BALANCED_KEY] == 79+floor and t['max_hp']==static_ceiling(79+floor,'boss')[0], 'all Crypt floors, including legacy cap')
        if floor <= 80:
            ck(FIXED_KEY not in t and is_fixed_encounter(t),'early Crypt no new XP marker')
    scout = apply_live_balance(dict(generator_level=800,endgame_region_mastery=1240,max_hp=2045483,damage=10602))
    ck((scout['max_hp'],scout['damage']) == (2827200,169632),'v11714 extreme scout remains dangerous')
    a = scale_template(boss, 120, 'normal')
    ck(not any(k in a for k in (BALANCED_KEY,FIXED_KEY,STAGE_KEY)) and not is_fixed_encounter(a), 'AUTO LVL stays separate')
    with patch.object(mobs, 'MOB_TEMPLATES', {'fixture':deepcopy(original)}):
        ck(live_template(SimpleNamespace(),'fixture') is None, 'eager historical unchanged')
        ck(live_template(SimpleNamespace(lazy_rooms_v11702=object()),'fixture')['max_hp'] == boss['max_hp'], 'actual live bridge')
    # Production ordinary-action forecast with user's reported output and
    # a synthetic HP/defense profile; not a replay of their saved character.
    class Actor(CombatIncomingV109Mixin,CombatRatingV109Mixin):
        current_hp = 225000
        character = SimpleNamespace(racial_physical_damage_reduction_percent=lambda:10,
                        racial_damage_reduction_percent=lambda:0,class_damage_reduction_percent=lambda:10)
        def __init__(self, party):
            self.party=party
        def defense(self):return 965
        def magic_defense(self):return 752
        def dodge_chance(self):return .29
        def consider_adaptive_preview_v11331(self,mob,template):
            return dict(player_hit=111497/8,player_hits=8,player_action=111497,
                        party_action=self.party*111497,enemy_hit=self.consider_enemy_expected_hit(template),
                        current_hp=template['max_hp'])
    with patch.dict(combat_damage.MOB_TEMPLATES,{'v11716_fixture':boss}),patch.object(switch,'_ENABLED',False):
        for party in range(1,7):
            actor=Actor(party)
            mob=SimpleNamespace(template_id='v11716_fixture',alive=True,hp=boss['max_hp']-10)
            before=vars(mob).copy()
            combat_damage.SessionCombatDamageMixin.apply_adaptive_mob_scale_v11330(actor,mob)
            ck(vars(mob)==before,'no party/player scaling')
            rating=actor.consider_rating(mob,boss)
            ck(rating['turns_to_kill']<=104 and rating['turns_to_die']<=4,'much shorter, still dangerous')
            if party==1:ck(rating['label']=='śmiertelnie groźny','solo underlevel still deadly')
    # Stage-matched sensitivity probe, using the real stat multiplier,
    # dexterity hit-count and HP formulas. Scale the reported 111497 action
    # by relative offense; no claim that these are saved builds or measured
    # fight times. The modest and heavily equipped profiles are deliberately
    # different so a TTK target is not tuned solely to Patras's strong gear.
    from core.player_math import character_offensive_build_multiplier, basic_attack_hits_from_dexterity
    from core.character_resources import character_hp_base
    def output(stat, dex):
        return stat * character_offensive_build_multiplier(stat) * basic_attack_hits_from_dexterity(dex)
    ref = output(1400,1260)
    for level in (130,140,200,300,599,800,1240,3000):
        for strength,dexterity,condition in ((4,3,4),(10,9,7)):
            action = max(1,111497*output(strength*level,dexterity*level)/ref)
            hp = character_hp_base(level,condition*level)
            norm_hp,_ = static_ceiling(level,'normal')
            boss_hp,boss_atk = static_ceiling(level,'boss')
            ck(.5 <= norm_hp/action <= 12 and 2 <= boss_hp/action <= 45,
               (level,strength,'bounded ordinary-action budget'))
            ck(hp/boss_atk >= 4, (level,condition,'raw matched boss hit versus synthetic HP'))
    print(f'v117.00.16 static balance: {count}/{count} PASS; Mordrarintor HP {boss["max_hp"]}, damage {boss["damage"]}; stage 1240 unchanged',flush=True)
    return count


if __name__ == '__main__':
    run()
