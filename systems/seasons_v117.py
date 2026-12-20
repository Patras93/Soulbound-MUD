# -*- coding: utf-8 -*-
"""Annual seasonal terrain calendar, encounter-local AUTO LVL and room packs.
No database migrations. All dates use the existing Warsaw TZif fallback.
"""
from __future__ import annotations
from datetime import date
from hashlib import blake2b
from collections import defaultdict
from copy import deepcopy

OLD = 'v11100_holiday_'
NEW = 'v117_christmas_'
HUB = 'v117_season_gate'
SPECS = (
    ('polana','Śnieżna Polana',12,12,1,30,'Śnieżny Chochlik'),
    ('elfy','Las Świątecznych Elfów',12,16,30,100,'Zbuntowany Elf'),
    ('dolina','Lodowa Dolina',12,20,100,300,'Lodowy Wędrowiec'),
    ('zima','Kraina Wiecznej Zimy',12,20,300,800,'Strażnik Zimy'),
    ('fabryka','Fabryka Prezentów',12,20,1,None,'Zaklęta Zabawka'),
    ('choinki','Zaczarowany Las Choinek',15,20,1,None,'Żywa Szyszka'),
    ('twierdza','Twierdza Króla Mrozu',15,20,1,None,'Rycerz Szronu'),
)
OPPOSITE = {'north':'south','south':'north','east':'west','west':'east','up':'down','down':'up','northwest':'southeast','southeast':'northwest','northeast':'southwest','southwest':'northeast'}


def christmas(day=None):
    from systems.holiday.calendar import local_day
    d=local_day(day)
    return (d.month==12 and d.day>=19) or (d.month==1 and d.day<=7)


def active_month(day=None):
    from systems.holiday.calendar import local_day
    d=local_day(day)
    return 12 if christmas(d) else (0 if d.month==12 else d.month)


def season_id(value):
    value=str(value or '')
    if value.startswith(NEW): return 12
    if value.startswith(OLD):
        n=value[len(OLD):].split('_',1)[0]
        if n.isdigit() and 1<=int(n)<=12: return int(n)
    return None


def available(value, month=None):
    ident=season_id(value)
    if ident is None and value!=HUB: return True
    month=active_month() if month is None else month
    return bool(month) if value==HUB else ident==month


def visible_areas(areas, day=None):
    month=active_month(day)
    return tuple(dict(a, note='Tylko w czasie wydarzenia.') if season_id(a.get('id','')) is not None else a
                 for a in areas if available(a.get('id',''),month))


class VisibleAreas:
    """Read-only per-query view. Keep the underlying catalogue for saved progress."""
    def __init__(self, areas): self.areas=areas
    def __iter__(self): return iter(visible_areas(self.areas))
    def __len__(self): return len(visible_areas(self.areas))
    def __getitem__(self, key): return visible_areas(self.areas)[key]


def is_auto_room(room):
    return bool(room.get('v117_auto_level'))


def decorate(room_id, room, day=None):
    if not christmas(day): return False
    from config.postal import GUIDE_CITY_HUBS_V0522
    return (room_id in ('temple','square',HUB) or room_id in GUIDE_CITY_HUBS_V0522.values() or season_id(room_id)==12
            or room.get('zone') in ('Miasto Dusz','Gildia Dusz') and
            ('guild' in room_id or 'square' in room_id or 'temple' in room_id))


def pack_size(room_id):
    return 4+int.from_bytes(blake2b(str(room_id).encode(),digest_size=2).digest(),'big')%3


def eligible(template):
    return bool(template and not any(template.get(k) for k in (
        'boss','world_boss','superboss','mini_boss','miniboss','training_dummy',
        'quest_only','event_only','v016_ephemeral','summon_only'))
        and template.get('rank','normal') not in ('boss','world_boss','mini','superboss','legendary')
        and int(template.get('max_hp',0) or 0)>0)


def install_catalog(rooms,mobs,spawns,zones,categories,guides,power,npcs=None,quests=None,items=None):
    from data import catalog_mutations as cm
    if HUB in rooms: raise RuntimeError('v117: duplicate seasonal gate')
    gate={'zone':'Brama Wydarzeń','name':'Brama Wydarzeń',
          'desc':'Kamienny krąg prowadzący na aktualnie dostępne wyprawy sezonowe.',
          'exits':{},'generator_level':1,'v117_season_gate':True}
    new_rooms={HUB:gate};new_mobs={};new_spawns=[];areas=[];new_npcs={};new_quests={};new_items={}
    if items is not None:
        new_items['v117_christmas_bombka']={'name':'Świąteczna Bombka','type':'craft_material','price':None,'desc':'Ozdobna bombka zdobyta na zimowym expowisku.'}
    for slug,name,w,h,low,high,mob_name in SPECS:
        prefix=NEW+slug
        for y in range(h):
            for x in range(w):
                rid=f'{prefix}_{y:02d}_{x:02d}';doors={}
                for d,dx,dy in (('north',0,-1),('south',0,1),('west',-1,0),('east',1,0)):
                    if 0<=x+dx<w and 0<=y+dy<h: doors[d]=f'{prefix}_{y+dy:02d}_{x+dx:02d}'
                stage=low if high is None else low+(high-low)*(y*w+x)//(w*h-1)
                new_rooms[rid]={'zone':name,'name':f'{name} — sektor {y*w+x+1}',
                  'desc':'Płatki śniegu opadają na magiczny zimowy krajobraz. W oddali lśnią świąteczne ozdoby.',
                  'exits':doors,'generator_level':stage,'recommended_mastery':stage,
                  'v117_auto_level':high is None,'v117_seasonal':True}
                # Preserve a safe entry; last corner is a single boss chamber.
                if (x,y)==(0,0): continue
                if (x,y)==(w-1,h-1): mid=prefix+'_boss'
                else: mid=prefix+'_mob_'+str(1+(x+y)%3)
                new_spawns.append((rid,mid))
        for n in range(1,4):
            mid=prefix+'_mob_'+str(n)
            new_mobs[mid]={'name':mob_name+('' if n==1 else (' Łowca' if n==2 else ' Mag')),
                'max_hp':max(60,low*90),'damage':max(3,low*3),'generator_level':low,
                'damage_type':'magic' if n==3 else 'physical','rank':'normal',
                'class_xp_reward':max(1,low*20),'character_xp_reward':max(1,low*20),
                'soul_reward':max(1,low*20),'stat_reward':max(1,low*10),'gold':0,'silver':10,
                'drops':{'soul_shard':.05},'quest_target':mid,'stationary_mob':True,'auto_aggro':False}
        mid=prefix+'_boss';stage=high or low
        new_mobs[mid]={'name':('Król Mrozu' if slug=='twierdza' else 'Strażnik — '+name),
            'boss':True,'rank':'boss','max_hp':max(500,stage*900),'damage':max(8,stage*5),
            'generator_level':stage,'damage_type':'magic','class_xp_reward':stage*100,
            'character_xp_reward':stage*100,'soul_reward':stage*80,'stat_reward':stage*40,
            'gold':0,'silver':100,'drops':{'soul_shard':1.0},'quest_target':mid,
            'stationary_mob':True,'auto_aggro':False,'leave_corpse':True}
        if items is not None:
            souvenir=prefix+'_souvenir'
            new_items[souvenir]={'name':'Pamiątka — '+name,'type':'craft_material','price':None,'desc':'Trofeum świątecznego bossa.'}
            new_mobs[mid]['drops'][souvenir]=1.0
            for i in range(1,4):new_mobs[prefix+'_mob_'+str(i)]['drops']['v117_christmas_bombka']=.12
        if npcs is not None and quests is not None:
            from config.balance import QUEST_REPEAT_COOLDOWN_SECONDS
            npc_id=prefix+'_npc';npc_name='Opiekun — '+name
            qids=tuple(prefix+'_quest_'+str(i) for i in range(1,4))
            new_npcs[npc_id]={'name':npc_name,'room':prefix+'_00_00','dialogue':'Witaj na świątecznej wyprawie. Pomóż nam ochronić zimową krainę.', 'specialist_quests':qids,'quest_chain':(), 'quest':qids[0],'v700_story_npc':True,'v10300_era_npc':True}
            for i,qid in enumerate(qids,1):
                target=prefix+'_mob_'+str(i) if i<3 else mid
                new_quests[qid]={'name':f'{name} — świąteczna próba {i}','giver':npc_name,'kind':'kill','target':target,'needed':5 if i<3 else 1,'description':'Pokonaj przeciwników i wróć do opiekuna przed końcem wydarzenia.','generator_level':low,'reward_stat_progress':max(1,low*8),'olc_reward_xp':max(1,low*20),'olc_reward_class_xp':max(1,low*20),'olc_reward_soul_xp':max(1,low*20),'reward_gold':0,'repeatable':True,'repeat_cooldown':QUEST_REPEAT_COOLDOWN_SECONDS}
        zones[name]=prefix;categories[prefix]='Sezonowe / AUTO LVL' if high is None else 'Sezonowe expowiska'
        guides[name.casefold()]=prefix+'_00_00';power[prefix]=low
        difficulty='AUTO LVL' if high is None else f'poziom {low}–{high}'
        areas.append({'id':prefix,'name':name,'aliases':(name.casefold(),slug),
            'soul_min':low,'soul_max':high or 10**12,'mastery_min':low,'mastery_max':high or 10**12,
            'difficulty':difficulty,'guide':name.casefold(),'enemies':mob_name+' i boss',
            'description':f'{w*h} lokacji; {difficulty}. Dostępne 19 XII–7 I.',
            'note':'Tylko w czasie wydarzenia.','v117_auto_level':high is None})
    if set(new_rooms)&set(rooms) or set(new_mobs)&set(mobs): raise RuntimeError('v117: kolizja ID')
    cm.catalog_update_path('ROOMS',rooms,(),new_rooms)
    cm.catalog_update_path('MOB_TEMPLATES',mobs,(),new_mobs)
    for key,catalog,new in (('NPCS',npcs,new_npcs),('QUESTS',quests,new_quests),('ITEMS',items,new_items)):
        if catalog is not None:
            if set(new)&set(catalog):raise RuntimeError('v117: kolizja '+key)
            cm.catalog_update_path(key,catalog,(),new)
    spawns.extend(new_spawns)
    return tuple(areas)


def sync_routes(rooms,month):
    """Only touch seasonal edges; never overwrite another world route."""
    if HUB not in rooms: return
    from data import catalog_mutations as cm
    def set_edge(r,d,t):
        if r not in rooms: return
        exits=rooms[r]['exits']
        if exits.get(d)==t: return
        if d in exits: raise RuntimeError(f'v117: zajete przejscie {r}/{d}')
        cm.catalog_assign(t,'ROOMS',rooms,(r,'exits',d))
    def remove(r,d): cm.catalog_pop_path('ROOMS',rooms,(r,'exits'),d,None)
    # Remove legacy chain at event boundaries, including v110 anchor.
    for idx in range(1,13):
        first=f'{OLD}{idx:02d}_01';last=f'{OLD}{idx:02d}_08'
        if first not in rooms: continue
        prev=rooms[first]['exits'].get('west')
        if prev and prev!=HUB:
            if prev in rooms and rooms[prev].get('exits',{}).get('east')==first: remove(prev,'east')
            remove(first,'west')
        if last in rooms:
            nxt=rooms[last]['exits'].get('east')
            if nxt and season_id(nxt) is not None:
                remove(last,'east')
                if nxt in rooms and rooms[nxt]['exits'].get('west')==last: remove(nxt,'west')
    for d,t in tuple(rooms[HUB]['exits'].items()):
        if t in rooms and rooms[t].get('exits',{}).get(OPPOSITE[d])==HUB: remove(t,OPPOSITE[d])
        remove(HUB,d)
    if not month: return
    square=rooms.get('square',{}).get('exits',{})
    entrance=next((d for d in ('northwest','southeast','southwest','up','down') if d not in square),None)
    if entrance is None: raise RuntimeError('v117: brak przejscia z placu')
    set_edge('square',entrance,HUB);set_edge(HUB,OPPOSITE[entrance],'square')
    first=f'{OLD}{month:02d}_01'
    destinations=([first] if first in rooms else [])
    if month==12: destinations += [NEW+slug+'_00_00' for slug,*_ in SPECS]
    directions=tuple(OPPOSITE)
    def allocate(pending,used):
        if not pending:return []
        target=min(pending,key=lambda t:sum(d not in used and OPPOSITE[d] not in rooms[t]['exits'] for d in directions))
        for d in directions:
            if d in used or OPPOSITE[d] in rooms[target]['exits']:continue
            result=allocate([t for t in pending if t!=target],used|{d})
            if result is not None:return [(d,target)]+result
        return None
    plan=allocate(destinations,set(rooms[HUB]['exits']))
    if plan is None: raise RuntimeError('v117: nie udało się rozdzielić przejść sezonowych')
    for d,target in plan:
        set_edge(HUB,d,target);set_edge(target,OPPOSITE[d],HUB)


def scale_template(source,level,rank):
    """Use published low-stage curve; extend beyond its historic 800 ceiling.
    Safe integers protect SQLite; never scale quest/premium drops or currency up.
    """
    from core import balance_math as bm
    level=max(1,int(level));base=min(level,800);out=deepcopy(source)
    from systems.authored_threat_v11714 import FIXED_KEY, STAGE_KEY, BALANCED_KEY
    out.pop(FIXED_KEY,None);out.pop(STAGE_KEY,None);out.pop(BALANCED_KEY,None)
    bm.runtime_mob_balance('v117_auto',out,base,rank)
    # Integer arithmetic avoids float overflow in uncapped worlds.
    cap=9_000_000_000_000_000_000
    if level>base:
        for k in ('max_hp','base_max_hp','damage','character_xp_reward','class_xp_reward','soul_reward','stat_reward'):
            out[k]=min(cap,max(1,int(out.get(k,1))*level*level//(base*base)))
    out.update(generator_level=level,v019_stage=level,v117_auto_level=level,
               stationary_mob=True,auto_aggro=False)
    out['drops']=deepcopy(source.get('drops',{}))
    return out


def install_world(World,MobState):
    """Layer new runtime contracts over the existing audited methods."""
    previous_init=World.__init__;previous_register=World._register_runtime_spawn
    previous_prepare=World.ensure_runtime_room;previous_mobs=World.room_mobs
    previous_refresh=World.refresh
    from time import time
    def sync(self,month=None):
        from data.rooms import ROOMS
        from data.mobs import MOB_TEMPLATES
        if not hasattr(self,'_v117_home'): return
        month=active_month() if month is None else month
        if getattr(self,'_v117_month',None)==month:return
        if HUB not in ROOMS:return
        sync_routes(ROOMS,month)
        # Spatial lists, not persistent discovery targets, are calendar-filtered.
        from world.dynamic_content import EXPLORATION_ZONE_ROOMS
        for zone,ids in self._v117_zone_rooms.items():
            if any(available(rid,month) for rid in ids):EXPLORATION_ZONE_ROOMS[zone]=list(ids)
            else:EXPLORATION_ZONE_ROOMS.pop(zone,None)
        lazy=getattr(self,"lazy_rooms_v11702",None)
        if lazy is not None:
            lazy.close_seasons(month)
            self._v117_month=month;self._last_refresh_at=0.0
            return
        pool=self._v117_season_pool
        for key,mob in tuple(self.mobs.items()):
            if season_id(mob.home_room_id) is not None and not available(mob.home_room_id,month):
                original=getattr(mob,'_v117_auto_source',mob.template_id)
                pool[key]=(mob.home_room_id,original)
                mob.alive=False;mob.engaged_by=None;mob.aoe_engaged_by=None
                self.mobs.pop(key,None)
        for key,(room_id,template_id) in tuple(pool.items()):
            if available(room_id,month):
                self.mobs[key]=MobState(key=key,room_id=room_id,template_id=template_id,
                    hp=MOB_TEMPLATES[template_id]['max_hp'],home_room_id=room_id,next_wander_at=float('inf'))
                pool.pop(key)
        self._v117_month=month;self._last_refresh_at=0.0
    def init(self,*a,**kw):
        previous_init(self,*a,**kw)
        from data.rooms import ROOMS
        if HUB not in ROOMS:return
        self._v117_home=defaultdict(list);self._v117_prepared=set();self._v117_season_pool={}
        self._v117_zone_rooms=defaultdict(list)
        for rid,row in ROOMS.items():
            if season_id(rid) is not None or rid==HUB:self._v117_zone_rooms[row['zone']].append(rid)
        self._v117_month=None
        for mob in self.mobs.values(): self._v117_home[mob.home_room_id].append(mob.key)
        sync(self)
    def register(self,room_id,template_id):
        mob=previous_register(self,room_id,template_id)
        if mob is not None and hasattr(self,'_v117_home'):
            keys=self._v117_home[mob.home_room_id]
            if mob.key not in keys:keys.append(mob.key);self._v117_prepared.discard(mob.home_room_id)
        return mob
    def populate(self,room_id):
        from data.rooms import ROOMS
        from data.mobs import MOB_TEMPLATES
        from systems.elite_variants import elite_source_template_id_v11338
        if not available(room_id,getattr(self,'_v117_month',None)):return
        lazy=getattr(self,"lazy_rooms_v11702",None)
        if lazy is not None:lazy.wake(room_id)
        if not hasattr(self,'_v117_home') or room_id in self._v117_prepared:return
        room=ROOMS.get(room_id,{})
        if not room:return
        self._v117_prepared.add(room_id)
        if (room.get('safe') or room.get('safe_room') or room.get('training')
            or room.get('zone') in ('Miasto Dusz','Gildia Dusz')):return
        keys=self._v117_home.get(room_id,())
        base=[self.mobs[k] for k in keys if k in self.mobs and not k.startswith('v117_pack:')]
        if not base:return  # deliberate empty, quest-only and peaceful rooms remain empty
        # Any named/special boss keeps its authored chamber; don't clone unique encounters.
        templates=[MOB_TEMPLATES.get(m.template_id,{}) for m in base]
        if any(t.get('boss') or t.get('world_boss') or t.get('superboss') or t.get('rank') in ('boss','mini','world_boss','superboss') for t in templates):return
        source=[]
        for mob,tpl in zip(base,templates):
            mid=elite_source_template_id_v11338(mob.template_id,tpl)
            if eligible(MOB_TEMPLATES.get(mid,{})):source.append(mid)
            elif eligible(tpl):source.append(mob.template_id)
        if not source:return
        target=pack_size(room_id)
        # In lazy mode the home index also includes sleeping or wandering slots.
        existing=len(keys) if lazy is not None else len([k for k in keys if k in self.mobs])
        if existing>=target:return
        # Add persistent respawn slots, not fresh mobs after every kill/look.
        for n in range(target-existing):
            key=f'v117_pack:{room_id}:{existing+n+1}'
            if key in self.mobs:continue
            mid=source[n%len(source)]
            if lazy is not None:
                self._live_spawn_balance_v11714(room_id, mid, restore=True)
            template=MOB_TEMPLATES[mid]
            self.mobs[key]=MobState(key=key,room_id=room_id,template_id=mid,
                hp=template['max_hp'],home_room_id=room_id,next_wander_at=float('inf'))
            self._v117_home[room_id].append(key)
        self._last_refresh_at=0.0
    def prepare(self,room_id):
        from core.perf_diagnostics_v11320 import performance_phase
        with performance_phase('room_season_sync'):
            sync(self)
        if not available(room_id,getattr(self,'_v117_month',None)):return False
        lazy=getattr(self,"lazy_rooms_v11702",None)
        active=lazy is None or lazy.is_occupied(room_id)
        if lazy is not None and active:
            with performance_phase('room_lazy_wake'):
                lazy.wake(room_id)
        result=previous_prepare(self,room_id)
        if result and active:
            with performance_phase('room_population'):
                populate(self,room_id)
        return result
    def room_mobs(self,room_id):
        sync(self)
        if not available(room_id,getattr(self,'_v117_month',None)):return []
        populate(self,room_id)
        return previous_mobs(self,room_id)
    def refresh(self,*a,**kw):
        sync(self)
        return previous_refresh(self,*a,**kw)
    World.__init__=init;World._register_runtime_spawn=register
    World.ensure_runtime_room=prepare;World.room_mobs=room_mobs;World.refresh=refresh
    World.sync_seasons_v117=sync;World.populate_room_v117=populate


async def evacuate(session):
    """End a closed event without granting a kill or taking items from players."""
    char=getattr(session,'character',None)
    if char is None or available(char.room_id):return False
    if getattr(session,'_v117_evacuating',False):return False
    session._v117_evacuating=True
    old=char.room_id
    try:
        # Block a new move before yielding; the canonical move guard also
        # rejects entering inactive rooms. Complete any in-flight move first.
        if getattr(session,'moving',False):return False
        session.server.release_all_engagements_for_session(session)
        session.combat_mob_key=None
        session.previous_room_id=None
        char.room_id='temple'
        try:session.server.db.save_character(char)
        except Exception:
            char.room_id=old
            raise
        if session.guide_task_active():await session.cancel_guide(announce=False)
        await session.stop_realtime_combat()
        for flag,method in (('resting','stop_rest'),('auto_fishing','stop_auto_fishing'),
                           ('auto_mining','stop_auto_mining'),('auto_woodcutting','stop_auto_woodcutting'),
                           ('auto_herbalism','stop_auto_herbalism')):
            if getattr(session,flag,False):await getattr(session,method)(announce=False)
        await session.send('Wydarzenie sezonowe zakończone. Bezpiecznie wracasz do Świątyni Odrodzenia.')
        return True
    finally:session._v117_evacuating=False


def install_session(Session):
    from data.rooms import ROOMS
    from data.mobs import MOB_TEMPLATES
    from data import catalog_mutations as cm
    from core import balance_math as bm
    previous_look=Session.look;previous_dispatch=Session.dispatch_registered_command
    previous_find=Session.find_room_matches;previous_exact=Session.rooms_in_exact_zone
    previous_npc=Session.find_guide_npc;previous_path=Session.shortest_path
    previous_transition=Session.walk_room_transition;previous_remote=Session.remote_party_entry_error_v11679
    previous_scale=Session.apply_adaptive_mob_scale_v11330
    previous_category=Session.exp_area_category_text;previous_soul=Session.exp_area_soul_text
    previous_rec=Session.exp_area_recommended;previous_calendar=Session.command_swieta_v111
    def category(self,area,room_id=None):
        if area.get('v117_auto_level'):return 'AUTO LVL — poziom najwyższego uczestnika walki; bez limitu wejścia'
        return previous_category(self,area,room_id=room_id)
    def soul(self,area):
        if area.get('v117_auto_level'):return 'AUTO LVL (wszystkie poziomy)'
        return previous_soul(self,area)
    def recommended(self,area,**kw):
        if not available(area.get('id','')):return False
        if area.get('v117_auto_level'):return True
        return previous_rec(self,area,**kw)
    async def calendar(self,args):
        month=active_month()
        if not month:
            await self.send('KALENDARZ: świąteczne expowiska zamknięte. Boże Narodzenie: 19 grudnia – 7 stycznia włącznie.')
            return
        if month==12:
            await self.send('BOŻE NARODZENIE: aktywne do 7 stycznia włącznie. Choinki to dekoracje. Wejście: prowadz Brama Wydarzeń. Trzy expowiska AUTO LVL i cztery o stałych zakresach.')
            return
        await previous_calendar(self,args)
    async def look(self,query=''):
        await evacuate(self)
        result=await previous_look(self,query)
        if not str(query or '').strip() and self.character:
            rid=self.character.room_id;room=ROOMS.get(rid,{})
            if decorate(rid,room):
                await self.send('Dekoracja: pięknie ubrana choinka, lampki i świąteczne ozdoby.')
            if is_auto_room(room):await self.send('AUTO LVL: przeciwnicy dostosowują się do poziomu grupy przy rozpoczęciu walki.')
        return result
    async def dispatch(self,command,args):
        world=getattr(getattr(self,'server',None),'world',None)
        if hasattr(world,'sync_seasons_v117'):world.sync_seasons_v117()
        await evacuate(self)
        return await previous_dispatch(self,command,args)
    def find(self,query):
        month=active_month();return [rid for rid in previous_find(self,query) if available(rid,month)]
    def exact(self,query):
        month=active_month();return [rid for rid in previous_exact(self,query) if available(rid,month)]
    def npc(self,query):
        result=previous_npc(self,query)
        # Canonical resolver returns (npc_id, room_id) or None; filter all
        # forms that expose a seasonal destination without altering others.
        if isinstance(result,str) and not available(result):return None
        if isinstance(result,(tuple,list)) and any((isinstance(v,str) and not available(v)) or (isinstance(v,dict) and not available(v.get('room',''))) for v in result):return None
        return result
    def path(self,start_room,target_room):
        if not available(start_room) or not available(target_room):return None
        world=getattr(getattr(self,'server',None),'world',None)
        if hasattr(world,'sync_seasons_v117'):world.sync_seasons_v117()
        return previous_path(self,start_room,target_room)
    async def transition(self,direction,target,*a,**kw):
        if not available(target):
            await self.send('To wydarzenie sezonowe nie jest obecnie aktywne.');return False
        result=await previous_transition(self,direction,target,*a,**kw)
        if result and self.character and self.character.room_id==target:
            world=self.server.world
            if hasattr(world,"lazy_rooms_v11702"):world.ensure_runtime_room(target)
        return result
    def remote(self,target):
        if not available(target):return 'To wydarzenie sezonowe nie jest obecnie aktywne.'
        return previous_remote(self,target)
    def scale(self,mob):
        if not mob or not mob.alive or not self.character or not is_auto_room(ROOMS.get(mob.room_id,{})):
            return previous_scale(self,mob)
        # First attack locks the encounter. AoE and skill paths use this same hook.
        if mob.engaged_by and getattr(mob,'_v117_auto_source',None):return None
        if getattr(mob,'_v117_auto_source',None) and getattr(mob,'_v117_scaled_death',None)==mob.respawn_at and getattr(mob,'engaged_at',0):
            return None
        original=getattr(mob,'_v117_auto_source',mob.template_id)
        source=MOB_TEMPLATES.get(original,{})
        if not source:return None
        members=self.adaptive_party_members_v11330(mob)
        level=max([max(1,int(self.character.character_level))]+[max(1,int(s.character.character_level)) for s in members if s.character])
        mid=f'{original}__v117_auto_{level}'
        if mid not in MOB_TEMPLATES:
            clone=scale_template(source,level,bm.mob_rank(source))
            clone['base_template']=source.get('base_template',original)
            cm.catalog_assign(clone,'MOB_TEMPLATES',MOB_TEMPLATES,(mid,))
        old_hp=max(1,int(MOB_TEMPLATES.get(mob.template_id,source).get('max_hp',1)))
        new_hp=MOB_TEMPLATES[mid]['max_hp']
        mob.hp=max(1,min(new_hp,mob.hp*new_hp//old_hp));mob.template_id=mid
        mob._v117_auto_source=original;mob._v117_scaled_death=mob.respawn_at
        mob.adaptive_max_hp_v11330=0;mob.adaptive_reward_multiplier_v11330=1.0
        return None
    Session.look=look;Session.dispatch_registered_command=dispatch
    Session.find_room_matches=find;Session.rooms_in_exact_zone=exact;Session.find_guide_npc=npc
    Session.shortest_path=path;Session.walk_room_transition=transition
    Session.remote_party_entry_error_v11679=remote;Session.apply_adaptive_mob_scale_v11330=scale
    Session.exp_area_category_text=category;Session.exp_area_soul_text=soul
    Session.exp_area_recommended=recommended;Session.command_swieta_v111=calendar


def install_server(Server):
    previous=Server.mob_wander_loop
    async def seasonal_clock(server):
        import asyncio
        while True:
            await asyncio.sleep(2)
            server.world.sync_seasons_v117()
            for session in tuple(server.sessions):
                if not session.closed and session.character and not available(session.character.room_id):
                    try:
                        await evacuate(session)
                    except Exception as exc:
                        server.report_runtime_error(exc,command='v117 seasonal evacuation')
            lazy=getattr(server.world,"lazy_rooms_v11702",None)
            if lazy is not None:
                try:
                    lazy.tick(tuple(server.sessions),sanitize=server.sanitize_mob_engagement)
                except Exception as exc:
                    server.report_runtime_error(exc,command="v117.00.2 lazy rooms")
    async def loop(self,*a,**kw):
        import asyncio
        normal=asyncio.create_task(previous(self,*a,**kw));calendar=asyncio.create_task(seasonal_clock(self))
        try:
            done,_=await asyncio.wait((normal,calendar),return_when=asyncio.FIRST_COMPLETED)
            for task in done:task.result()
        finally:
            normal.cancel();calendar.cancel();await asyncio.gather(normal,calendar,return_exceptions=True)
    Server.mob_wander_loop=loop
