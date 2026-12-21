"""Current heal/resource and progression balance; no production DB."""
import asyncio
from datetime import date
from types import SimpleNamespace
from unittest.mock import patch

from systems.gameplay_balance_v11718 import (
    bounded_restore, bounded_skill_heal, SINGLE_HEAL_PERCENT, GROUP_HEAL_PERCENT,
    SUPPORT_SINGLE_PERCENT, SUPPORT_GROUP_PERCENT, WEAPON_RECOVERY_PERCENT,
    COMBAT_CONSUMABLE_PERCENT, RUNIC_RECOVERY_PERCENT, SUMMON_RECOVERY_PERCENT,
)
from systems.gift_parts.rewards import reward_plan, _daily_growth_amount
from systems.profession_xp_v1203 import reward_xp_v1203, quest_reward_floor_v1203
from systems.profession_exp_pacing_v1201 import improved_work_xp
from systems.infinite_equipment import (
    infinite_equipment_power_multiplier, infinite_equipment_percentage_multiplier)
from systems.uoss_basic_weapon_shared_v8000 import weapon_after_hit


def run():
    from player.session_mixins.combat_skills import SessionCombatSkillsMixin
    n = 0

    def ck(condition, label):
        nonlocal n
        assert condition, label
        n += 1

    class Actor(SessionCombatSkillsMixin):
        current_hp = 1
        current_mana = 1
        active_skill_buffs = {}
        character = SimpleNamespace(racial_healing_multiplier=lambda: 1.5,
                                    class_healing_multiplier=lambda: 1.5)

        def max_hp(self): return 1000000
        def max_mana(self): return 100000
        def skill_class_name(self, skill): return "Kapłan"
        def skill_buff_multiplier(self, **kw): return 3
        def healing_skill_build_multiplier_v11196(self, skill): return 100
        def healing_power_v1125(self): return 100000
        def equipment_property_totals(self): return {}
        async def send_combat(self, *args): pass

    actor = Actor()
    for maximum in (0, 100, 1000000, 9_000_000_000_000_000_000):
        for pct in (SINGLE_HEAL_PERCENT, GROUP_HEAL_PERCENT, SUPPORT_SINGLE_PERCENT,
                    SUPPORT_GROUP_PERCENT, WEAPON_RECOVERY_PERCENT, COMBAT_CONSUMABLE_PERCENT,
                    RUNIC_RECOVERY_PERCENT, SUMMON_RECOVERY_PERCENT, 5, 25):
            ck(bounded_restore(maximum, 10**30, pct) == (max(1, maximum*pct//100) if maximum else 0), 'exact ceiling')
            ck(bounded_restore(maximum, 0, pct) == 0, 'zero stays zero')
    with patch('player.session_mixins.combat_skills.party_synergy_healing_multiplier_v11338', return_value=2):
        for skill, cap in (({'kind':'heal','heal_pct':.99}, 350000),
                           ({'kind':'heal'}, 350000),
                           ({'kind':'group_heal','heal_pct':.9}, 200000),
                           ({'kind':'group_heal'}, 200000)):
            ck(actor.healing_skill_amount_v11196(skill, actor, 1000)==cap, 'actual canonical capped heal')
        ck(actor.healing_skill_amount_v11196({'kind':'heal','heal_pct':.000001}, actor, .01)<350000, 'small heal not inflated')
    ck(bounded_skill_heal({'kind':'heal'},actor.max_hp(),420000,group=False,support=True)==400000,'support single')
    ck(bounded_skill_heal({'kind':'heal'},actor.max_hp(),420000,group=True,support=True)==250000,'support party')
    actor.active_skill_buffs = {'regen':{'canonical_status':'regen','regen_round_counter':0,'regen_power':10**10,'tick_every_rounds':3}}
    ck(asyncio.run(actor.apply_active_regen_round_v11196())==0,'regen round 1')
    ck(asyncio.run(actor.apply_active_regen_round_v11196())==0,'regen round 2')
    ck(asyncio.run(actor.apply_active_regen_round_v11196())==50000 and actor.current_hp==50001,'regen bounded pulse')
    actor.current_hp=actor.max_hp()-4
    actor.active_skill_buffs['regen']['regen_round_counter']=2
    ck(asyncio.run(actor.apply_active_regen_round_v11196())==4 and actor.current_hp==actor.max_hp(),'small missing HP may be filled')
    actor.current_hp=actor.current_mana=1
    traits={'lifesteal_percent':100,'mana_restore_percent':100}
    mastery={'echo_chance':0,'echo_damage_percent':0}
    mob=SimpleNamespace(hp=10**9)
    with patch.dict('os.environ',{'SOULBOUND_V106_STAGING':'0'}):
        ck(weapon_after_hit(actor,mob,10**9,traits,mastery)==(0,100000,10000),'weapon real restore limits')
        actor.uoss_nullify_healing_rounds_v11179=1
        ck(weapon_after_hit(actor,mob,10**9,traits,mastery)==(0,0,10000),'nullify stays effective')
    # Test equal-scale real content around the historical level-800 hole.
    required=10**9
    for func in (reward_xp_v1203, improved_work_xp):
        for tool in (True,False):
            values=[func(1000,required,l,l,tool=tool,continuous=True) for l in (799,800,801)]
            ck(min(values)>10000 and max(values)/min(values)<1.02,'continuous profession/tool growth')
            ck(func(0,required,800,800,tool=tool,continuous=True)==0,'no work no progress')
            ck(func(1000,required,800,1,tool=tool,continuous=True)<values[1],'real low-tier work remains lower')
    quest={'min_profession_level':800,'needed':10,'repeatable':True}
    ck(quest_reward_floor_v1203(1000,required,800,quest,continuous=True)>1000,'live master quest at 800')
    for needed in (46560, 10**9, 9*10**18):
        char=SimpleNamespace(character_level=1,character_xp_to_next=lambda:needed)
        for day in (date(2026,1,1),date(2026,12,1),date(2026,12,6),date(2026,12,24)):
            p=reward_plan(day,1,char)
            lo,hi=(4,6) if day.month!=12 else ((24,32) if day.day in (6,24) else (12,16))
            ck(needed*lo//100-1<=p['exp']<=needed*hi//100,'bounded gift by own threshold')
        ck(_daily_growth_amount(needed,'daily')==needed//100,'daily progression proportional')
        ck(_daily_growth_amount(needed,'advent')==needed*3//100,'advent progression proportional')
    previous=0
    for rank in (1,10,100,1000,10000,100000):
        flat=infinite_equipment_power_multiplier(rank,'b')
        pct=infinite_equipment_percentage_multiplier(flat)
        ck(previous<pct<=flat,'monotonic percentage curve')
        if flat>2: ck(pct<flat,'deep percentage diminishing return')
        else: ck(pct==flat,'early equipment unchanged')
        previous=pct
    print(f'v117.00.18 gameplay balance: {n}/{n} PASS',flush=True)
    return n

if __name__=='__main__': run()
