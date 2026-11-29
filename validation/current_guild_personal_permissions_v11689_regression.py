# -*- coding: utf-8 -*-
"""Direct personal rights, offline assignment, migration and real guild commands."""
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
    from systems.guild_personal_permissions_v11689 import DEVELOPMENT_PERMISSIONS
    from validation.predeploy_ultimate60_v2329 import snapshot, guild_member_migration_projection
    from data.mobs import MOB_TEMPLATES
    checks=0
    def ck(ok,label):
        nonlocal checks
        assert ok,label
        checks+=1
    class DB(DatabaseGuildMixin):
        def __init__(self,path):
            self.conn=sqlite3.connect(path);self.conn.row_factory=sqlite3.Row
    class Actor(SessionForgeGuildsMixin):
        def __init__(self,aid,name,s):
            self.account_id=aid;self.character=SimpleNamespace(name=name);self.server=s;self.closed=False;self.messages=[]
        async def send(self,message):self.messages.append(message)
        def refresh_guild_bonus_v0926(self):return None
        def ensure_guild_estate_rooms_v0927(self,*a):return 'fixture'
        def ensure_guild_boss_v0927(self,row):
            self.server.spawns+=1
            return SimpleNamespace(template_id='__personal_fixture'),'fixture','Boss testowy'
    def migrate(db):
        migrate_guild_schema(db,V0926_GUILD_DEFAULT_ROLES,V0927_GUILD_CONTRACTS);db.conn.commit()
    def cols(c):return [(r[1],r[2],r[3],r[5]) for r in c.execute('PRAGMA table_info(player_clan_members)')]
    with tempfile.TemporaryDirectory() as td:
        path=Path(td)/'test.sqlite';db=DB(path);c=db.conn
        c.executescript('''CREATE TABLE player_clan_members(clan_id INTEGER NOT NULL,account_id INTEGER NOT NULL UNIQUE,rank TEXT NOT NULL DEFAULT 'member',joined_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,PRIMARY KEY(clan_id,account_id));
        CREATE TABLE characters(account_id INTEGER PRIMARY KEY,name TEXT);
        INSERT INTO characters VALUES(1,'Lider'),(2,'Paja'),(3,'Eliza'),(4,'Obcy'),(5,'Offline'),(6,'Pa-ja');''')
        create_social_guilds_schema(db)
        c.executescript("""INSERT INTO player_clans(id,name,owner_account_id,treasury) VALUES(1,'Test',1,1000000000000),(2,'Obca',4,0);
        INSERT INTO player_clan_members(clan_id,account_id,rank) VALUES(1,1,'leader'),(1,2,'member'),(1,3,'member'),(2,4,'leader'),(1,5,'member'),(2,6,'member');""")
        old=cols(c);before=snapshot(c)['player_clan_members'];migrate(db);migrate(db)
        def projected():return snapshot(c,{'player_clan_members':guild_member_migration_projection(c,old)})['player_clan_members']
        ck(projected()==before,'original member data unchanged')
        ck(all(r[0]==0 for r in c.execute('SELECT delegated_access FROM player_clan_members')),'old members inherit')
        def reject(sql,raises):
            c.execute('SAVEPOINT corrupt');c.execute(sql)
            try:
                if raises:
                    try:projected()
                    except AssertionError:ck(True,sql)
                    else:raise AssertionError('accepted '+sql)
                else:ck(projected()!=before,sql)
            finally:c.execute('ROLLBACK TO corrupt');c.execute('RELEASE corrupt')
        reject('UPDATE player_clan_members SET delegated_access=1',True)
        reject('UPDATE player_clan_members SET delegated_access=-1',True)
        reject('ALTER TABLE player_clan_members ADD COLUMN surprise INTEGER',True)
        reject("UPDATE player_clan_members SET rank='officer' WHERE account_id=2",False)
        reject('DELETE FROM player_clan_members WHERE account_id=2',False)
        c.execute('UPDATE player_guild_halls_v0927 SET hall_level=7,training_level=1 WHERE clan_id=1');c.commit()
        s=SimpleNamespace(db=db,sessions=[],spawns=0);a,b,e,o,f=[Actor(i,n,s) for i,n in ((1,'Lider'),(2,'Paja'),(3,'Eliza'),(4,'Obcy'),(5,'Offline'))]
        async def cmd(x,text):x.messages.clear();await x.handle_guild_v0926(text)
        def override(aid):return db.clan_membership(aid)['delegated_access']
        def allrights(x):return all(x.guild_has_permission_v0926(k) for k in DEVELOPMENT_PERMISSIONS)
        def norights(x):return not any(x.guild_has_permission_v0926(k) for k in DEVELOPMENT_PERMISSIONS)
        async def exercise():
            ck(norights(b) and norights(e),'default denies development')
            await cmd(a,'nadaj uprawnienia Obcy');ck(override(4)==0,'foreign guild denied')
            await cmd(a,'nadaj uprawnienia Paj');ck(override(2)==0,'no partial name match')
            await cmd(b,'nadaj uprawnienia Eliza');ck(override(3)==0,'no self escalation')
            await cmd(a,'nadaj uprawnienia Paja');ck(allrights(b) and norights(e),'one offline member granted, same rank unaffected')
            ck(db.clan_membership(2)['rank']=='member','rank unchanged')
            ck(not b.guild_has_permission_v0926('withdraw_money') and not b.guild_has_permission_v0926('withdraw_items') and not b.guild_has_permission_v0926('invite') and not b.guild_has_permission_v0926('kick'),'no other permissions granted')
            s.sessions=[b,e]  # leader disconnected; actual action handlers
            from systems.published_35_finale import city_level
            def state():return (tuple(c.execute('SELECT level,treasury FROM player_clans WHERE id=1').fetchone()),tuple(c.execute('SELECT hall_level,forge_level FROM player_guild_halls_v0927 WHERE clan_id=1').fetchone()),city_level(c,1,'warsztat'),s.spawns)
            for command,index in (('rozbuduj potwierdz',0),('siedziba rozbuduj potwierdz',1),('budynek rozbuduj kowal',1),('miasto rozbuduj warsztat',2),('boss przyzwij',3)):
                before_action=state();await cmd(b,command);ck(state()[index]!=before_action[index],(command,b.messages))
            await cmd(b,'wojna start');ck('Tylko lider' in b.messages[-1],'war remains leader only')
            await cmd(b,'nadaj uprawnienia Eliza');ck(norights(e),'delegate cannot delegate')
            await cmd(a,'nadaj Offline Oficer');ck(db.clan_membership(5)['rank']=='officer','offline rank assignment')
            await cmd(a,'nadaj Offline Lider');ck(db.clan_membership(5)['rank']=='officer','cannot promote to leader')
            await cmd(a,'nadaj Paja Oficer');ck(allrights(b),'rank change preserves personal override')
            for name in ('rozbudowa','siedziba','budynki','miasto','bossowie'):await cmd(a,f'ranga ustaw Oficer {name} tak')
            await cmd(a,'odbierz uprawnienia Paja');ck(norights(b) and allrights(f),'personal deny overrides role only for target')
            ck(b.guild_has_permission_v0926('invite'),'existing officer rights unchanged')
            await cmd(b,'uprawnienia');ck('odebrane indywidualnie' in b.messages[-1] and 'rozbudowa poziomu gildii: nie' in b.messages[-1],'accurate permission display')
            await cmd(a,'dziedzicz uprawnienia Paja');ck(allrights(b) and override(2)==0,'restore inheritance')
            await cmd(a,'odbierz uprawnienia Lider');ck(allrights(a) and override(1)==0,'leader protected')
            await cmd(a,'nadaj uprawnienia Paja');await cmd(a,'nadaj uprawnienia Offline');ck(override(2)==override(5)==1,'persist grants')
            await cmd(a,'odbierz uprawnienia Eliza');ck(override(3)==-1,'persist deny')
            ck(c.execute('SELECT count(*) FROM player_clan_log WHERE message LIKE ?',( '%pięć uprawnień%',)).fetchone()[0]>=4,'changes audited')
        with patch.dict(MOB_TEMPLATES,{'__personal_fixture':{'max_hp':100}}):asyncio.run(exercise())
        c.close();db=DB(path);s.db=db;c=db.conn;migrate(db)
        ck(allrights(b) and allrights(f) and norights(e),'restart preserves explicit values')
        old=cols(c);before=snapshot(c)['player_clan_members'];ck(projected()==before,'existing override included in snapshot')
        reject('UPDATE player_clan_members SET delegated_access=0 WHERE account_id=2',False)
        asyncio.run(cmd(b,'opusc'));ck(db.clan_membership(2) is None,'leaving removes personal grant')
        c.execute("INSERT INTO player_clan_members(clan_id,account_id,rank) VALUES(1,2,'member')");c.commit()
        ck(norights(b) and override(2)==0,'rejoining does not inherit old personal grant')
        c.close()
    print(f'GUILD PERSONAL PERMISSIONS v11689: {checks}/{checks} PASS',flush=True)
    return checks

if __name__=='__main__':run()
