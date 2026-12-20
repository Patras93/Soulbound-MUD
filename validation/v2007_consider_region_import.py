# -*- coding: utf-8 -*-
"""v2.00.7: reproduce the live CONSIDER NameError without starting a server.

Extract the actual async consider_mob implementation together with its real
module-level room import: never inject ROOMS into the test namespace by hand,
otherwise an accidentally removed import would not be detected.
"""
from __future__ import annotations

import ast
import asyncio
import copy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from data.mobs import MOB_TEMPLATES
from data.rooms import ROOMS
from core.progression_600 import CHARACTER_MAX_LEVEL


def _production_consider_class():
    source = Path(__file__).resolve().parents[1] / 'player/session_mixins/combat_damage.py'
    tree = ast.parse(source.read_text(encoding='utf-8-sig'))
    original = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'SessionCombatDamageMixin')
    method = next(n for n in original.body if isinstance(n, ast.AsyncFunctionDef) and n.name == 'consider_mob')
    real_room_imports = [
        n for n in tree.body
        if isinstance(n, ast.ImportFrom) and n.module in ('data.rooms', 'data.catalogs')
        and any(alias.name == 'ROOMS' for alias in n.names)
    ]
    real_combat_imports = [
        n for n in tree.body
        if isinstance(n, ast.ImportFrom) and n.module == 'systems.adaptive_combat'
        and any(alias.name == 'adaptive_encounter_stage_v2325' for alias in n.names)
    ]
    assert real_combat_imports, 'missing real combat-stage import for CONSIDER'
    # No artificial globals: imports come only from the production source.
    cls = ast.ClassDef(name='SessionCombatDamageMixin', bases=[], keywords=[],
                       body=[method], decorator_list=[])
    module = ast.fix_missing_locations(ast.Module(body=real_room_imports + real_combat_imports + [cls], type_ignores=[]))
    env = {'MOB_TEMPLATES': MOB_TEMPLATES, 'CHARACTER_MAX_LEVEL': CHARACTER_MAX_LEVEL}
    exec(compile(module, str(source), 'exec'), env)
    assert env.get('ROOMS') is ROOMS, 'consider_mob requires a real module-level ROOMS import'
    assert callable(env.get('adaptive_encounter_stage_v2325')), 'missing stage calculator in CONSIDER'
    return env['SessionCombatDamageMixin']


async def _exercise(cls, room_id, query, template_id='goblin'):
    class World:
        mob = SimpleNamespace(template_id=template_id)
        def refresh(self):
            pass
        def room_mobs(self, _room):
            return [self.mob]
        def find_mob(self, _room, name):
            return self.mob if 'goblin' in str(name).lower() else None

    class Session(cls):
        def __init__(self):
            self.character = SimpleNamespace(room_id=room_id, character_level=18)
            self.server = SimpleNamespace(world=World())
            self.messages = []
        def character_progression_power(self):
            return 20
        async def send(self, message):
            self.messages.append(message)
        def protected_friendly_npc(self, raw):
            return None
        def consider_rating(self, mob, template):
            return {
                'label': 'umiarkowany', 'enemy_hit': 7, 'player_hit': 20,
                'player_action': 20, 'player_hits': 1, 'party_action': 20,
                'turns_to_kill': 3, 'turns_to_die': 8, 'advice': 'Uważaj.',
                'adaptive': {
                    'already_scaled': False, 'current_hp': 60, 'max_hp': 60,
                    'base_max_hp': 60, 'hp_multiplier': 1.0, 'rank': 'normal',
                    'party_size': 1, 'reward_multiplier': 1.0,
                },
            }
        def dynamic_kill_xp_profile(self, _template, *, room_id):
            return {'label': 'normalny', 'multiplier': 1.0, 'power': 14, 'target': 16}

    player = Session()
    await player.consider_mob(query)
    return player.messages


def run_regression():
    checks = 0
    cls = _production_consider_class()
    checks += 1
    mob_before = copy.deepcopy(MOB_TEMPLATES['goblin'])
    rooms_before = {room_id: copy.deepcopy(ROOMS[room_id]) for room_id in
                    ('goblin_camp', 'goblin_throne_cave', 'temple_basement')}

    for room_id, expected_stage in (('goblin_camp', 16), ('goblin_throne_cave', 40)):
        msgs = asyncio.run(_exercise(cls, room_id, 'goblin'))
        assert msgs[0].startswith('CONSIDER: Goblin'), msgs
        checks += 1
        assert any(f'etap lokacji {expected_stage}' in m for m in msgs), msgs
        checks += 1
        assert any('etap przeciwnika' in m for m in msgs)
        checks += 1
        assert any('Adaptive Combat' in m for m in msgs), msgs
        checks += 1
        assert not any(m.startswith('Prognoza zwykłych akcji') for m in msgs), msgs
        checks += 1
        # In a higher-level area, NVDA must speak the danger warning.
        assert any('UWAGA: przeciwnik ma zalecany etap' in m for m in msgs) == (expected_stage >= 30), msgs
        checks += 1
        assert msgs[-1].startswith('Consider jest tylko oceną'), msgs[-1]
        checks += 1

    # The actual starter-room enemy is a level-1 Temple Rat, not a bandit or
    # goblin from an advanced hunting area. Avoid false danger warnings here.
    msgs = asyncio.run(_exercise(cls, 'temple_basement', '', 'temple_rat'))
    assert not any(m.startswith('Teren:') for m in msgs), msgs
    checks += 1
    assert any('Adaptive Combat' in m for m in msgs)
    checks += 1
    assert not any('UWAGA: przeciwnik ma zalecany etap' in m for m in msgs)
    checks += 1
    assert msgs[-1].startswith('Consider jest tylko oceną'), msgs[-1]
    checks += 1

    # v117.00.16: exercise the WHOLE production command, including the final
    # caveat. The old v11714 flag and the new balance-stage-only flag must use
    # the same predicate. No global imports are injected into the extracted AST.
    from systems.authored_threat_v11714 import apply_live_balance, FIXED_KEY, BALANCED_KEY
    from systems import adaptive_switch_v102006 as switch
    legacy = dict(mob_before, generator_level=1240, max_hp=2827200, damage=169632,
                  **{FIXED_KEY: True})
    boss = apply_live_balance(dict(name='Mordrarintor (test)', crypt_floor=520,
                 crypt_boss=True, generator_level=599, damage_type='magic',
                 max_hp=1407251148, damage=321323, boss_mechanic='abyss_queen'))
    early = apply_live_balance(dict(name='Krypta (test)', crypt_floor=1,
                 max_hp=1000000, damage=1000))
    assert boss[FIXED_KEY] and boss[BALANCED_KEY] == 599
    checks += 1
    assert FIXED_KEY not in early and early[BALANCED_KEY] == 80
    checks += 1
    separate = dict(boss, uoss_superboss=True)
    for template, fixed in ((legacy, True),(boss, True),(early, True),(separate, False)):
        for adaptive_enabled in (False, True):
            with patch.dict(MOB_TEMPLATES, {'consider_v11716_fixture': template}), patch.object(switch, '_ENABLED', adaptive_enabled):
                before = copy.deepcopy(template)
                msgs = asyncio.run(_exercise(cls, 'goblin_camp', '', 'consider_v11716_fixture'))
                assert any(m.startswith('Stałe parametry etapu') for m in msgs) == (fixed and not adaptive_enabled), msgs
                checks += 1
                assert any(m.startswith('Adaptive Combat,') for m in msgs) == (not fixed or adaptive_enabled), msgs
                checks += 1
                assert any(m.startswith('Prognoza zwykłych akcji') for m in msgs) == fixed, msgs
                checks += 1
                assert any(m.startswith('EXP przy obecnej sile postaci') for m in msgs), msgs
                checks += 1
                assert msgs[-1].startswith('Consider jest tylko oceną'), msgs[-1]
                checks += 1
                assert template == before, 'CONSIDER zmienil szablon'
                checks += 1

    # Missing target returns early, still without an exception or starting a fight.
    msgs = asyncio.run(_exercise(cls, 'goblin_camp', 'nieistniejacy-potwor'))
    assert len(msgs) == 1 and 'Nie widzę tutaj' in msgs[0], msgs
    checks += 1
    assert MOB_TEMPLATES['goblin'] == mob_before
    checks += 1
    for room_id, room in rooms_before.items():
        assert ROOMS[room_id] == room, room_id
        checks += 1
    return checks


if __name__ == '__main__':
    print(f'CONSIDER REGION v2.00.7: {run_regression()} checks PASS')
