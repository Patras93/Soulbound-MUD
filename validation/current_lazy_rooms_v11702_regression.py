# -*- coding: utf-8 -*-
"""Lazy runtime regression using real World and canonical refresh, isolated catalog."""
from types import SimpleNamespace
from unittest.mock import patch
from contextlib import ExitStack
import time
import sys


def run():
    from world.world_state import World, MobState
    from data import mobs, rooms
    from systems import content_registry, seasons_v117, dungeons_regions
    from core import runtime_rules
    from world import dynamic_content
    from systems.lazy_rooms_v11702 import LazyRooms
    checks=0
    def ck(condition, message):
        nonlocal checks
        assert condition, f'v117.00.2 #{checks+1}: {message}'
        checks+=1
    rid='lazy_proof_room';other='lazy_proof_other';bossroom='lazy_proof_boss'
    mid='lazy_proof_mob';boss='lazy_proof_boss_mob'
    season=seasons_v117.OLD+'01_01'
    tiny_rooms={r:{'name':r,'zone':'Test','exits':{}} for r in (rid,other,bossroom,season,seasons_v117.HUB,'square')}
    tiny_mobs={mid:{'name':'Test','max_hp':100,'rank':'normal'},boss:{'name':'Boss','max_hp':1000,'rank':'boss','boss':True}}
    spawns=[(rid,mid),(rid,mid),(other,mid),(bossroom,boss),(season,mid)]
    occupied=set()
    now=time.time()
    with ExitStack() as stack:
        # A standalone fast gate need not bootstrap the unrelated dungeon
        # catalogue modules; only already-known fixture rooms are prepared.
        stack.enter_context(patch.dict(sys.modules, {
            "world.magitek_infinite": SimpleNamespace(magitek_floor_id=lambda *a:None),
            "world.runtime_progression": SimpleNamespace(v0210_create_endless_gauntlet_room_definition=lambda *a:(None, [])),
        }))
        for obj,attr,value in ((mobs,'MOB_TEMPLATES',tiny_mobs),(rooms,'ROOMS',tiny_rooms),
              (content_registry,'MOB_SPAWNS',spawns),(dynamic_content,'EXPLORATION_ZONE_ROOMS',{}),
              (seasons_v117,'active_month',lambda *a:0),
              (runtime_rules,'get_rule',lambda name:lambda *a:None),
              (dungeons_regions,'resolve_world_spawn_template',lambda t:t),
              (World,'_terrain_scaled_template_v0362',lambda self,r,t:t),
              (World,'_elite_spawn_template_v11338',lambda self,t:t),
              (World,'_restore_v105_authored_stage',lambda self,r,t:None),
              (World,'_generatorize_runtime_room',lambda self,r:None)):
            stack.enter_context(patch.object(obj,attr,value))
        for attr in ('_ensure_awakening_war_event_v1300','_ensure_city_world_event_v12812',
                    '_ensure_invasion_v1600','_ensure_v0290_event_spawns','_ensure_v0140_event_spawn',
                    '_ensure_v0160_encounters','_ensure_v0180_legendary_event_spawn','_ensure_v0200_mythic_encounters'):
            stack.enter_context(patch.object(World,attr,lambda self,r:None))
        world=World(lazy=True);lazy=world.lazy_rooms_v11702;lazy.occupants=lambda:occupied
        ck(len(world.mobs)==0,'no MobState at startup')
        ck(sum(map(len,lazy.initial.values()))==5,'all authored spawn slots retained')
        ck(world.ensure_runtime_room(rid) and not world.mobs,'preview does not spawn')
        ck(not world.ensure_runtime_room(season) and not world.room_mobs(season),'closed season never spawns')
        occupied.add(rid)
        ck(world.ensure_runtime_room(rid),'room opens')
        group=world.room_mobs(rid);count=len(group)
        ck(4<=count<=6,'normal combat room receives pack')
        ck(len(world.mobs)==count and other in lazy.initial,'unvisited rooms stay empty')
        keys={m.key for m in group}
        ck(len(keys)==count and f'{rid}:{mid}:2' in keys,'duplicate authored species preserve separate slots')
        ck({m.key for m in world.room_mobs(rid)}==keys,'second observer shares same group')
        wounded,dead=group[:2];wounded.hp=41;wounded.custom_phase=7
        dead.alive=False;dead.hp=0;dead.respawn_at=now+120
        world._last_refresh_at=0
        a=SimpleNamespace(closed=False,character=SimpleNamespace(room_id=rid),combat_mob_key=None)
        b=SimpleNamespace(closed=False,character=SimpleNamespace(room_id=rid),combat_mob_key=None)
        lazy.tick([a,b],now=now)
        lazy.tick([b],now=now+40)
        ck(len(world.mobs)==count,'last remaining player prevents sleep')
        occupied.clear();lazy.tick([],now=now+41);lazy.tick([],now=now+70)
        ck(len(world.mobs)==count,'30 second grace period')
        wounded.engaged_by='fighter';lazy.tick([],now=now+72)
        ck(len(world.mobs)==count,'engaged mob protects group against sleep')
        wounded.engaged_by=None;lazy.tick([],now=now+73)
        ck(not world.mobs and not world._last_live_by_room,'idle room releases active objects and index')
        ck(len(lazy.sleeping[rid])==count,'all slot state retained')
        ck(dead.key in lazy.sleeping[rid],'dead slot retained')
        occupied.add(rid);world.ensure_runtime_room(rid)
        ck(len(world.mobs)==count,'restore slots without duplicates')
        restored=world.mobs[wounded.key];restored_dead=world.mobs[dead.key]
        ck(restored is not wounded and restored.hp==41 and restored.custom_phase==7,'restore wounds and custom fields')
        ck(not restored_dead.alive and restored_dead.respawn_at==now+120,'no early respawn')
        restored_dead.respawn_at=time.time()-1;world.refresh(force=True)
        ck(restored_dead.alive and restored_dead.hp==100,'canonical respawn after real deadline')
        ck(len(world.room_mobs(rid))==count,'respawn does not add extra slots')
        world._register_runtime_spawn(other,mid)
        ck(other in lazy.pending and not any(m.room_id==other for m in world.mobs.values()),'dynamic floor neighbor registers but does not instantiate')
        occupied.add(other);world.ensure_runtime_room(other)
        ck(4<=len(world.room_mobs(other))<=6,'dynamic pending and initial slot deduplicate')
        occupied.add(bossroom);world.ensure_runtime_room(bossroom)
        ck(len(world.room_mobs(bossroom))==1,'unique boss chamber never multiplied')
        # Test calendar sync without materializing closed rooms or the whole world.
        with patch.object(seasons_v117,'active_month',lambda *a:1):
            world.sync_seasons_v117()
            ck(not any(m.room_id==season for m in world.mobs.values()),'opening event is metadata only')
            occupied.add(season);world.ensure_runtime_room(season)
            ck(4<=len(world.room_mobs(season))<=6,'active season spawns only on entry')
        with patch.object(seasons_v117,'active_month',lambda *a:0):
            world.sync_seasons_v117()
            ck(not world.room_mobs(season) and not any(m.room_id==season for m in world.mobs.values()),'closing event removes all its active enemies')
        ck(not lazy._waking,'no stuck wake state')
    print(f'v117.00.2 Lazy Spawn regression: {checks}/{checks} PASS',flush=True)
    return checks

if __name__=='__main__':run()
