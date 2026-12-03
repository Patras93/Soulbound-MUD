# -*- coding: utf-8 -*-
"""Season boundaries, maps, routes, density and auto-level numeric curve."""
from datetime import date, datetime, timezone
from systems.seasons_v117 import (NEW,OLD,HUB,SPECS,OPPOSITE,active_month,
    christmas,available,visible_areas,pack_size,eligible,install_catalog,sync_routes,scale_template)

def run():
    checks=0
    def check(value):
        nonlocal checks
        assert value, f'v117 regression #{checks+1}'
        checks+=1
    for y,m,d,expected in [(2026,12,18,0),(2026,12,19,12),(2026,12,31,12),(2027,1,1,12),(2027,1,7,12),(2027,1,8,1),(2027,2,1,2),(2027,10,31,10),(2027,12,19,12)]:
        check(active_month(date(y,m,d))==expected)
    check(christmas(datetime(2026,12,18,23,tzinfo=timezone.utc)))
    check(not christmas(datetime(2027,1,7,23,tzinfo=timezone.utc)))
    rooms={'square':{'zone':'Miasto','exits':{}}};mobs={};spawns=[];npcs={};quests={};items={}
    for month in range(1,13):
        for n in range(1,9):
            rid=f'{OLD}{month:02d}_{n:02d}';rooms[rid]={'zone':str(month),'exits':{}}
    areas=install_catalog(rooms,mobs,spawns,{}, {}, {}, {},npcs,quests,items)
    check(len(areas)==7)
    check(sum(r.startswith(NEW) for r in rooms)==1656)
    check(len(spawns)==1649)
    check(len(mobs)==28 and len(npcs)==7 and len(quests)==21 and len(items)==8)
    check(sum(bool(a['v117_auto_level']) for a in areas)==3)
    check(len(visible_areas(areas,date(2026,12,19)))==7)
    check(not visible_areas(areas,date(2027,1,8)))
    for month in (12,1,2,0,12):
        sync_routes(rooms,month)
        check(len(rooms[HUB]['exits'])==(9 if month==12 else 2 if month else 0))
        check(all(available(t,month) for t in rooms[HUB]['exits'].values()))
        check(all(rooms[t]['exits'].get(OPPOSITE[d])==r for r,row in rooms.items() for d,t in row['exits'].items()))
    check(set(pack_size(str(n)) for n in range(100))=={4,5,6})
    check(eligible({'max_hp':100,'rank':'normal'}))
    check(not eligible({'max_hp':100,'boss':True}))
    source=mobs[NEW+'fabryka_mob_1']
    a,b,c=(scale_template(source,l,'normal') for l in (10,800,5000))
    check(a['max_hp']<b['max_hp']<c['max_hp'])
    check(c['generator_level']==5000 and c['drops']==source['drops'])
    print(f'v117 seasonal regression: {checks}/{checks} PASS',flush=True)
    return checks

if __name__=='__main__':run()
