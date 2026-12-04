# -*- coding: utf-8 -*-
"""Read-only personal timers: real SQLite quest gate, boss gate and router."""
import asyncio
import sqlite3
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch


def run():
    from data.quests import QUESTS
    from storage.db_quests import DatabaseQuestMixin
    from world import uoss_superboss_runtime as runtime
    from systems import published_24_revolution as rules
    from player.session_mixins.lockouts_v11706 import (SessionLockoutsV11706Mixin,
        lockout_rows_v11706, duration_v11706, clock_lines_v11706)
    from player.session_mixins.command_registry import (SessionCommandRegistryMixin,
        resolve_session_command, command_state_safe)
    from core.command_catalog import COMMAND_CATALOG
    from data.help_base_catalog_v405 import make_help_topics_v405, make_help_topic_aliases_v405
    from validation.current_sale_discovery_guide_v11691_regression import methods
    import ast
    from pathlib import Path
    checks = 0
    def ck(condition, msg):
        nonlocal checks
        assert condition, msg
        checks += 1
    now = datetime(2026, 12, 4, 12, 0, 0, tzinfo=timezone.utc)
    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.astimezone(tz) if tz else now.replace(tzinfo=None)
    class Db(DatabaseQuestMixin):
        def collection_entry_discovered_at(self, account_id, category, entry_id):
            row = self.conn.execute('SELECT stamp FROM boss WHERE account_id=? AND category=? AND entry_id=?', (account_id, category, entry_id)).fetchone()
            return row[0] if row else None
    db = Db(); db.conn = sqlite3.connect(':memory:'); db.conn.row_factory = sqlite3.Row
    db.conn.executescript('''CREATE TABLE quests(account_id INTEGER,quest_id TEXT,status TEXT,completed_at INTEGER,PRIMARY KEY(account_id,quest_id));
                            CREATE TABLE boss(account_id INTEGER,category TEXT,entry_id TEXT,stamp TEXT);''')
    names = ('fixture_hourly','v10400_contract_fixture_daily','v10600_contract_fixture_weekly','fixture_expired','fixture_once','fixture_active','fixture_abandoned')
    specs = {k:{'name':k,'repeatable':k!='fixture_once','repeat_cooldown':3600} for k in names}
    specs[names[1]]['repeat_calendar_v104']='day_utc';specs[names[2]]['repeat_calendar_v104']='week_utc'
    for i,k in enumerate(names):
        status = 'active' if i==5 else 'abandoned' if i==6 else 'completed'
        elapsed = 7200 if i==3 else 900
        db.conn.execute('INSERT INTO quests VALUES(?,?,?,?)',(1,k,status,int(now.timestamp())-elapsed))
    db.conn.execute('INSERT INTO quests VALUES(?,?,?,?)',(2,names[0],'completed',int(now.timestamp())))
    for account,key,hours in ((1,'odin',1),(1,'culex',25),(2,'dad',2)):
        db.conn.execute('INSERT INTO boss VALUES(?,?,?,?)',(account,runtime.SUPERBOSS_COLLECTION_V11135,key,(now-timedelta(hours=hours)).isoformat()))
    db.conn.commit(); before=db.conn.total_changes
    class Actor(SessionLockoutsV11706Mixin,SessionCommandRegistryMixin):
        def __init__(self, account):
            self.account_id=account; self.server=SimpleNamespace(db=db); self.out=[]
        async def send(self,s):self.out.append(s)
    class LegacyActor(Actor):
        async def quests(self,args=""):self.out.append('legacy:'+args)
    Session = methods('player/session.py','Session',{'quests'},{},LegacyActor)
    a=Session(1)
    try:
        with patch.dict(QUESTS,specs), patch('storage.db_quests.time.time',return_value=now.timestamp()), patch.object(runtime,'datetime',Frozen), patch.object(rules,'uoss_lockout_hours',return_value=24):
            b,q=lockout_rows_v11706(a)
            ck(b==[(82800,'Odin','')],'actual boss cooldown and expired exclusion')
            ck(len(q)==3,'only completed repeatables still locked')
            ck(q[0]==(2700,names[0],'od ukończenia'),'hourly')
            ck(q[1]==(43200,names[1],'reset dzienny UTC'),'daily')
            ck(q[2]==(216000,names[2],'reset tygodniowy UTC'),'weekly Monday')
            b2,q2=lockout_rows_v11706(Actor(2))
            ck(b2==[(79200,'Dad','')] and q2==[(3600,names[0],'od ukończenia')],'account isolation')
            ck(lockout_rows_v11706(a,False,True)==([],q),'quest filter')
            ck(lockout_rows_v11706(a,True,False)==(b,[]),'boss filter')
            ck(lockout_rows_v11706(Actor(3))==([],[]),'empty account')
            with patch.object(rules,'uoss_lockout_hours',return_value=48):
                ck(lockout_rows_v11706(a,True,False)[0]==[(82800,'Culex',''),(169200,'Odin','')],'configured durations')
            for alias,canonical in (('time','time'),('czas','time'),('lockouts','lockouts'),('zablokowane','lockouts')):
                ck(resolve_session_command(alias)==canonical and all(command_state_safe(alias,state) for state in ('downed','rest','guide')),alias)
            ck(not any(x['alias'] in ('time','czas','lockouts','zablokowane') for x in COMMAND_CATALOG.conflicts()),'no alias collision')
            asyncio.run(a.dispatch_registered_command(resolve_session_command('zablokowane'),'questy'))
            ck(any(names[0] in s and '45 min' in s for s in a.out) and not any('Odin:' in s for s in a.out),'quest command')
            a.out.clear();asyncio.run(a.dispatch_registered_command('lockouts','bossy'))
            ck(any('Odin:' in s and '23 godz.' in s for s in a.out) and not any(names[0] in s for s in a.out),'boss command')
            a.out.clear();asyncio.run(a.dispatch_registered_command('time',''))
            ck(any('Czas UTC:' in s for s in a.out) and any('Czas serwera:' in s for s in a.out),'clock command')
            a.out.clear();asyncio.run(a.quests('zablokowane'))
            ck(any(names[0] in s for s in a.out) and not any('Odin:' in s for s in a.out),'quests alias')
            asyncio.run(a.quests('aktywne')); assert a.out[-1]=='legacy:aktywne'
            ck(db.conn.total_changes==before and not db.conn.in_transaction,'read-only')
        ck(duration_v11706(90061)=='1 dzień 1 godz. 1 min 1 sek.','long duration')
        ck('04.12.2026 12:00:00' in clock_lines_v11706(now)[1],'UTC clock')
        tree=ast.parse((Path(__file__).resolve().parents[1]/'player/session.py').read_bytes())
        cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='Session')
        ck(any(isinstance(b,ast.Name) and b.id=='SessionLockoutsV11706Mixin' for b in cls.bases),'real session assembly')
        ck('lockouts' in make_help_topics_v405() and make_help_topic_aliases_v405()['zablokowane']=='lockouts','help')
    finally:
        db.conn.close()
    print(f'v117.00.6 time / lockouts: {checks}/{checks} PASS',flush=True)
    return checks

if __name__=='__main__':run()
