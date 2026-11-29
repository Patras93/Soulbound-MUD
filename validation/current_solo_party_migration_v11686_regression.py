# -*- coding: utf-8 -*-
"""Solo party lifecycle and strict additive guild migration on disposable data."""
import asyncio
import sqlite3
from types import SimpleNamespace
from unittest.mock import patch


def run():
    from player.session_mixins.minions_party_monitor_v11665 import SessionMinionsPartyMonitorV11665Mixin
    from player.session_mixins.party import SessionPartyMixin
    from player.session_mixins.atlas_codex import SessionAtlasCodexMixin
    from player.session_mixins.command_registry import SessionCommandRegistryMixin, resolve_session_command
    from server_parts_v109.party_members import MudPartyMembersV109Mixin
    from data.rooms import ROOMS
    from world.generation_systems import v0200_mega_identity
    from validation.predeploy_ultimate60_v2329 import snapshot, guild_permission_migration_projection, GUILD_PERMISSION_COLUMNS
    checks=0
    def ck(ok,label):
        nonlocal checks
        assert ok,label
        checks+=1
    class Server(MudPartyMembersV109Mixin):
        def __init__(self):
            self.parties={};self.party_goals={};self.party_ready_checks={};self.party_invites={};self.party_routes_v1193={};self.party_protectors={};self.sessions={};self.saved=[]
            self.db=SimpleNamespace(save_character=lambda c:self.saved.append((c.name,c.room_id)))
        def session_by_account(self,aid):return self.sessions.get(aid)
        async def broadcast_room(self,*a,**kw):return None
        async def party_broadcast(self,*a,**kw):return None
        def report_runtime_error(self,exc,**kw):raise exc
    class Actor(SessionMinionsPartyMonitorV11665Mixin,SessionPartyMixin,SessionCommandRegistryMixin):
        normalize_description_query=SessionAtlasCodexMixin.normalize_description_query
        def __init__(self,s,aid,name,rid):
            self.server=s;self.account_id=aid;self.character=SimpleNamespace(name=name,room_id=rid,party_capacity=lambda:3)
            self.closed=False;self.current_hp=100;self.previous_room_id='old';self.messages=[];self.looks=0;s.sessions[aid]=self
        async def send(self,msg):self.messages.append(msg)
        async def look(self):self.looks+=1
        async def show_party(self):await self.send('Fixture status')
        def is_downed_v0371(self):return self.current_hp<=0
        def guide_task_active(self):return False
        def smelt_task_active_v1124(self):return False
        def is_ignored_v03051(self,*a):return False
        def newbie_entry_block_v03051(self,*a):return ''
        def mythic_entry_error(self,*a):return ''
        def profession_dungeon_access_error(self,*a):return ''
    async def exercise():
        s=Server();a=Actor(s,1,'Lider','__solo_a');b=Actor(s,2,'Gracz','__solo_b')
        async def cmd(actor,raw):
            key,_,args=raw.partition(' ')
            assert await actor.dispatch_registered_command(resolve_session_command(key,args),args)
        await cmd(b,'druzyny');ck('druzyna utworz' in b.messages[-1],'empty list help')
        await cmd(a,'druzyna utwurz');ck(s.parties=={1:{1}} and a.party_key()==1,'one player creates through registry')
        original=s.parties[1]
        await cmd(a,'druzyna utworz');ck(s.parties[1] is original,'duplicate does not replace party')
        await cmd(b,'druzyny');ck('1/3' in b.messages[-1] and 'Lider: Lider' in b.messages[-1],'solo party public')
        await cmd(b,'druzyna dolacz 1');ck(b.party_key() is None and b.character.room_id=='__solo_b','request only')
        await cmd(a,'druzyna akceptuj Gracz');ck(s.parties=={1:{1,2}} and b.character.room_id=='__solo_a','first remote join')
        ck(s.saved==[('Gracz','__solo_a')] and b.looks==1,'saved teleport')
        await cmd(b,'druzyna utworz');ck(s.parties=={1:{1,2}},'member cannot create second')
        await b.leave_party();ck(s.parties=={1:{1}},'last member leaves solo party remains')
        await a.disband_party();ck(not s.parties,'solo disband')
        a.current_hp=0;await cmd(a,'druzyna utworz');ck(not s.parties,'downed cannot create')
        a.current_hp=100;await cmd(a,'druzyna utworz x');ck(not s.parties,'invalid argument')
        await cmd(a,'druzyna utwórz');ck(s.parties=={1:{1}},'accented alias')
        await b.handle_party('dolacz Lider');ck(2 in s.party_join_requests_v11679,'name request')
        await a.leave_party(announce=False);ck(not s.parties and not s.party_join_requests_v11679,'logout clears solo and requests')
    with patch.dict(ROOMS,{'__solo_a':{'name':'A'},'__solo_b':{'name':'B'}}):asyncio.run(exercise())
    # Exercise exact production snapshot and role-specific projection on
    # populated old schema. Other tables and old rights must remain strict.
    c=sqlite3.connect(':memory:')
    c.executescript("CREATE TABLE player_clan_roles(clan_id INTEGER,role_key TEXT,name TEXT,created_at TEXT,PRIMARY KEY(clan_id,role_key)); INSERT INTO player_clan_roles VALUES(1,'officer','Oficer','old'),(2,'custom','Budowniczy','old2'); CREATE TABLE other(id INTEGER); INSERT INTO other VALUES(5);")
    def cols():return [(r[1],r[2],r[3],r[5]) for r in c.execute('PRAGMA table_info(player_clan_roles)')]
    old=cols();before=snapshot(c)
    for name in sorted(GUILD_PERMISSION_COLUMNS):c.execute(f'ALTER TABLE player_clan_roles ADD COLUMN {name} INTEGER NOT NULL DEFAULT 0')
    def after():return snapshot(c,{'player_clan_roles':guild_permission_migration_projection(c,old)})
    ck(after()==before,'only default-zero additions permitted')
    def rejects(sql,raises=False):
        c.execute('SAVEPOINT test');c.execute(sql)
        try:
            if raises:
                try:after()
                except AssertionError:ck(True,sql)
                else:raise AssertionError('Accepted '+sql)
            else:ck(after()!=before,sql)
        finally:c.execute('ROLLBACK TO test');c.execute('RELEASE test')
    rejects("UPDATE player_clan_roles SET name='changed'",False)
    rejects("DELETE FROM player_clan_roles",False)
    rejects("INSERT INTO player_clan_roles(clan_id,role_key,name,created_at) VALUES(3,'a','b','c')",False)
    rejects("UPDATE other SET id=9",False)
    for name in sorted(GUILD_PERMISSION_COLUMNS):rejects(f'UPDATE player_clan_roles SET {name}=1',True)
    rejects('ALTER TABLE player_clan_roles ADD COLUMN surprise INTEGER DEFAULT 0',True)
    c.execute('UPDATE player_clan_roles SET upgrade_guild=1');old=cols();before=snapshot(c)
    ck(after()==before,'existing granted permission preserved')
    rejects('UPDATE player_clan_roles SET upgrade_guild=0',False)
    c.close()
    print(f'SOLO PARTY / GUILD MIGRATION v11686: {checks}/{checks} PASS',flush=True)
    return checks

if __name__=='__main__':run()
