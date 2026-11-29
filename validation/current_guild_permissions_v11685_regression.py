# -*- coding: utf-8 -*-
"""Delegated guild commands, persisted permissions, isolated SQLite only."""
import asyncio
import sqlite3
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


def run():
    from storage.db_guilds import DatabaseGuildMixin
    from storage.db_shared import V0926_GUILD_DEFAULT_ROLES, V0927_GUILD_CONTRACTS
    from storage.schema_social_guilds import create_social_guilds_schema
    from storage.schema_migrate_guilds import migrate_guild_schema
    from player.session_mixins.forge_guilds import SessionForgeGuildsMixin
    from network.protocol_gameplay_utils import V0926_GUILD_PERMISSION_ALIASES, V0926_GUILD_PERMISSION_LABELS
    from systems.published_35_finale import city_level
    from data.mobs import MOB_TEMPLATES
    from core import runtime_rules
    checks=0
    def ck(ok,label):
        nonlocal checks
        assert ok,label
        checks+=1
    names=('rozbudowa','siedziba','budynki','miasto','bossowie')
    cols=tuple(V0926_GUILD_PERMISSION_ALIASES[k] for k in names)
    actions=('rozbuduj potwierdz','siedziba rozbuduj potwierdz','budynek rozbuduj kowal','miasto rozbuduj warsztat','boss przyzwij')
    class DB(DatabaseGuildMixin):
        def __init__(self,path):
            self.conn=sqlite3.connect(path); self.conn.row_factory=sqlite3.Row
    class Actor(SessionForgeGuildsMixin):
        def __init__(self,aid,server):
            self.account_id=aid;self.server=server;self.character=SimpleNamespace(name=f'Gracz{aid}');self.closed=False;self.messages=[]
        async def send(self,message):self.messages.append(message)
        def refresh_guild_bonus_v0926(self):return None
        def ensure_guild_estate_rooms_v0927(self,*args):return 'fixture'
        def ensure_guild_boss_v0927(self,row):
            self.server.spawns+=1
            return SimpleNamespace(template_id='__guild_fixture'),'fixture_training','Boss testowy'
    def migrate(db):
        migrate_guild_schema(db,V0926_GUILD_DEFAULT_ROLES,V0927_GUILD_CONTRACTS);db.conn.commit()
    def seed(db):
        db.conn.executescript('''INSERT INTO player_clans(id,name,owner_account_id,treasury) VALUES(1,'Pierwsza',1,1000000000000),(2,'Druga',5,1000000000000);
        INSERT INTO player_clan_members(clan_id,account_id,rank) VALUES(1,1,'leader'),(1,2,'builder'),(1,3,'officer'),(1,4,'member'),(2,5,'leader'),(2,6,'builder');
        INSERT INTO player_clan_roles(clan_id,role_key,name,priority,withdraw_money,withdraw_items,invite,kick) VALUES(1,'builder','Budowniczy',70,0,1,1,0),(2,'builder','Budowniczy',70,0,0,0,0);''')
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/'guild.sqlite';db=DB(path);c=db.conn
        # Exact pre-extension role schema, with populated old saves.
        c.executescript('''CREATE TABLE player_clan_roles(clan_id INTEGER NOT NULL,role_key TEXT NOT NULL,name TEXT NOT NULL,priority INTEGER NOT NULL DEFAULT 20,withdraw_money INTEGER NOT NULL DEFAULT 0,withdraw_items INTEGER NOT NULL DEFAULT 0,invite INTEGER NOT NULL DEFAULT 0,kick INTEGER NOT NULL DEFAULT 0,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,PRIMARY KEY(clan_id,role_key),UNIQUE(clan_id,name));''')
        create_social_guilds_schema(db);seed(db)
        before=tuple(c.execute('SELECT * FROM player_clan_roles WHERE clan_id=1 AND role_key="builder"').fetchone())
        migrate(db);migrate(db)
        role=db.guild_role_v0926(1,'builder')
        ck(tuple(role[k] for k in ('role_key','name','priority','withdraw_money','withdraw_items','invite','kick'))==before[1:8],'old role fields unchanged')
        ck(all(role[k]==0 for k in cols),'old custom rank starts disabled')
        ck(all(db.guild_role_v0926(1,'officer')[k]==0 for k in cols),'officer starts disabled')
        ck(all(db.guild_role_v0926(1,'member')[k]==0 for k in cols),'member starts disabled')
        ck(all(db.guild_role_v0926(1,'leader')[k]==1 for k in cols),'leader all permissions')
        ck(all(k in V0926_GUILD_PERMISSION_LABELS for k in cols),'labels')
        c.execute('UPDATE player_guild_halls_v0927 SET hall_level=7,training_level=1 WHERE clan_id=1');c.commit()
        server=SimpleNamespace(db=db,sessions=[],spawns=0);a,b,o,m,other,x=[Actor(i,server) for i in range(1,7)];server.sessions=[a,b,o,m,other,x]
        def state():
            return (tuple(c.execute('SELECT level,treasury FROM player_clans WHERE id=1').fetchone()),tuple(c.execute('SELECT hall_level,forge_level FROM player_guild_halls_v0927 WHERE clan_id=1').fetchone()),city_level(c,1,'warsztat'),c.execute('SELECT COUNT(*) FROM player_guild_boss_records_v0927').fetchone()[0],server.spawns)
        async def cmd(actor,raw):
            actor.messages.clear();await actor.handle_guild_v0926(raw)
        async def exercise():
            for actor in (b,o,m):
                for action,name in zip(actions,names):
                    old=state();await cmd(actor,action)
                    ck(state()==old and name in actor.messages[-1],('default denied',actor.account_id,action,actor.messages))
            await cmd(b,'ranga ustaw Budowniczy rozbudowa tak');ck('Tylko lider' in b.messages[-1],'no self elevation')
            await cmd(a,'ranga ustaw Członek rozbudowa tak');ck(not m.guild_has_permission_v0926(cols[0]),'member unchanged')
            await cmd(a,'ranga ustaw Oficer wyplata tak');ck(not o.guild_has_permission_v0926('withdraw_money'),'old officer rules unchanged')
            for i,(name,col,action) in enumerate(zip(names,cols,actions)):
                await cmd(a,f'ranga ustaw Budowniczy {name} tak')
                ck(b.guild_has_permission_v0926(col) and not x.guild_has_permission_v0926(col),('guild scope',name))
                for j,other_action in enumerate(actions):
                    if j==i:continue
                    old=state();await cmd(b,other_action);ck(state()==old,('independent grant',name,other_action))
                old=state();await cmd(b,action);new=state();ck(new!=old,('authorized action',action,b.messages))
                if i==0:ck(new[0][0]==old[0][0]+1 and new[0][1]<old[0][1],'guild exact level and cost')
                if i==1:ck(new[1][0]==old[1][0]+1 and new[0][1]<old[0][1],'hall exact level and cost')
                if i==2:ck(new[1][1]==old[1][1]+1 and new[0][1]<old[0][1],'building exact level and cost')
                if i==3:ck(new[2]==old[2]+1 and new[0][1]<old[0][1],'city exact level and cost')
                if i==4:
                    ck(new[3]==1 and new[4]==old[4]+1,'boss record and spawn')
                    await cmd(b,action);ck(state()==new and 'ponownie' in b.messages[-1],'cooldown before spawn')
                await cmd(a,f'ranga ustaw Budowniczy {name} nie');old=state();await cmd(b,action);ck(state()==old and not b.guild_has_permission_v0926(col),('immediate revoke',name))
                await cmd(a,f'ranga ustaw Oficer {name} tak');ck(o.guild_has_permission_v0926(col),('officer grant',name))
            await cmd(a,'ranga ustaw Oficer miasto literowka');ck(o.guild_has_permission_v0926(cols[3]),'invalid value does not revoke')
            await cmd(o,'ranga ustaw Oficer wyplata tak');ck(not o.guild_has_permission_v0926('withdraw_money'),'delegation cannot grant permissions')
            await cmd(o,'wojna start');ck('Tylko lider' in o.messages[-1],'war leader only')
            await cmd(o,'rangi');ck(any('rozbudowa poziomu gildii' in s and 'przyzywanie bossów' in s for s in o.messages),'rank display')
            ck(c.execute('SELECT COUNT(*) FROM player_clan_log WHERE actor_account_id=2').fetchone()[0]==5,'five authorized actions logged')
            await cmd(a,'ranga utworz Nowa');rr=db.guild_role_by_name_v0926(1,'Nowa');ck(all(rr[k]==0 for k in cols),'new role default denied')
            # Leadership still has its original privileges, even after revocation from custom roles.
            old=state();await cmd(a,'rozbuduj potwierdz');ck(state()[0][0]==old[0][0]+1,'leader still upgrades')
        with patch.dict(MOB_TEMPLATES,{'__guild_fixture':{'max_hp':100}}):asyncio.run(exercise())
        c.close();db=DB(path);migrate(db)
        ck(all(db.guild_role_v0926(1,'officer')[k]==1 for k in cols),'grants survive reopen and migration')
        ck(all(db.guild_role_v0926(1,'builder')[k]==0 for k in cols),'revocation survives reopen')
        ck(db.guild_role_v0926(1,'builder')['withdraw_items']==1,'old permission preserved')
        db.conn.close()
        fresh=DB(':memory:');create_social_guilds_schema(fresh);seed(fresh);migrate(fresh)
        ck(all(fresh.guild_role_v0926(1,'builder')[k]==0 for k in cols),'fresh database defaults')
        fresh.conn.close()
    print(f'GUILD DELEGATED PERMISSIONS v11685: {checks}/{checks} PASS',flush=True)
    return checks

if __name__=='__main__':run()
