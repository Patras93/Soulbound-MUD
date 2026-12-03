# -*- coding: utf-8 -*-
"""The herbalist workshop is not a gathering field."""
import asyncio
from types import SimpleNamespace
from unittest.mock import patch

def run():
    from core.progression_resources import HERBALISM_ROOMS, AUTO_HERBALISM_ROUTE
    from core.classes_skills import HERB_ATLAS_ROOM_MIN_LEVELS
    from data.rooms import ROOMS
    from data.alchemy_recipes import ALCHEMY_RECIPES
    from player.session_mixins.gathering_actions import SessionGatheringActionsMixin
    from player.session_mixins.gathering import SessionGatheringMixin
    from world import generation_systems as gen
    hut = 'herbalist_hut'
    checks = 0
    def check(v):
        nonlocal checks
        assert v, f'herbalist hut #{checks+1}'
        checks += 1
    check(hut not in HERBALISM_ROOMS)
    check(hut not in AUTO_HERBALISM_ROUTE)
    check(hut not in HERB_ATLAS_ROOM_MIN_LEVELS)
    check('meadow' in HERBALISM_ROOMS and 'whisper_grove' in HERBALISM_ROOMS)
    check(hut in ROOMS and ROOMS[hut]['name'] == 'Chata Zielarki')
    check(any(hut in r.get('stations', ()) for r in ALCHEMY_RECIPES.values()))
    messages = []
    async def send(msg): messages.append(msg)
    actor = SimpleNamespace(character=SimpleNamespace(room_id=hut), combat_mob_key=None, send=send,
        auto_herbalism=False, account_id=1, server=SimpleNamespace(db=SimpleNamespace(item_qty=lambda *a:1)),
        active_profession_event_v3312=lambda tool:bool(gen.active_profession_event_for_room(hut,tool)))
    with patch.object(gen,'v0140_event_for_room',return_value={'type':'herb_bloom'}):
        check(gen.active_profession_event_for_room(hut,'herbalism') is None)
        check(gen.active_profession_event_for_room('meadow','herbalism') is not None)
        asyncio.run(SessionGatheringActionsMixin.gather_herb(actor))
        check('nie zbiera się ziół' in messages[-1])
        asyncio.run(SessionGatheringMixin.set_auto_herbalism(actor,True))
        check(not actor.auto_herbalism and 'tylko w miejscu z ziołami' in messages[-1])
    print(f'v117.00.4 Chata Zielarki: {checks}/{checks} PASS',flush=True)
    return checks

if __name__=='__main__':run()
