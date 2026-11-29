# -*- coding: utf-8 -*-
"""Exercise the shipped shutdown methods against real loopback TCP and SQLite.
Never bind the production port or open a player database.
"""
import ast
import asyncio
import os
import socket
import sqlite3
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from network.shutdown_v11687 import close_writer, disconnect_clients
from systems.windows_control_v1603 import start_control_v1603

ROOT = Path(__file__).resolve().parents[1]


def methods(file, class_name, names, base=object, namespace=None):
    node = next(n for n in ast.parse((ROOT / file).read_text('utf-8-sig')).body
                if isinstance(n, ast.ClassDef) and n.name == class_name)
    node.bases = [ast.Name(id='Base', ctx=ast.Load())]
    node.body = [n for n in node.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name in names]
    assert len(node.body) == len(names)
    ns = dict(namespace or {}, Base=base, asyncio=asyncio, os=os)
    exec(compile(ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[])), str(file), 'exec'), ns)
    return ns[class_name]


def run():
    checks = 0
    def ck(condition, label):
        nonlocal checks
        assert condition, label
        checks += 1
    class Native:
        async def read_line(self):
            value = await self.reader.readline()
            return value.decode().strip() if value else None
    SessionRead = methods('player/session.py', 'Session', {'read_line'}, base=Native)
    SessionClose = methods('player/session_mixins/command_loop.py', 'SessionCommandLoopMixin', {'close'}, base=SessionRead)
    Mud = methods('server/mud_server.py', 'MudServer', {'accept_client_v11687', 'client_done_v11687', 'shutdown_clients_v11687'})
    class FixtureSession(SessionClose):
        def __init__(self, server, reader, writer, aid):
            self.server, self.reader, self.writer = server, reader, writer
            self.account_id = aid
            self.character = SimpleNamespace(name=str(aid), account_id=aid) if aid <= 5 else None
            self.closed = False
            self.resting = True; self.rest_task = None
            self.auto_fishing = self.auto_mining = self.auto_woodcutting = self.auto_herbalism = True
            self.auto_fishing_task = self.auto_mining_task = self.auto_woodcutting_task = self.auto_herbalism_task = None
            self.cleaned = set()
        def clear_downed_v0371(self, **kw):self.cleaned.add('downed')
        def guide_task_active(self):return True
        async def cancel_guide(self, **kw):self.cleaned.add('guide')
        async def stop_realtime_combat(self):self.cleaned.add('combat')
        async def stop_rest(self, **kw):self.cleaned.add('rest')
        async def stop_smelt_v1124(self, **kw):self.cleaned.add('smelt')
        async def stop_standing_regen_v1124(self):self.cleaned.add('regen')
        async def stop_auto_fishing(self, **kw):self.cleaned.add('fish')
        async def stop_auto_mining(self, **kw):self.cleaned.add('mine')
        async def stop_auto_woodcutting(self, **kw):self.cleaned.add('wood')
        async def stop_auto_herbalism(self, **kw):self.cleaned.add('herbs')
        async def leave_party(self, **kw):self.cleaned.add('party')
    class DB:
        def __init__(self):
            self.conn = sqlite3.connect(':memory:')
            self.conn.execute('CREATE TABLE saved(aid INTEGER PRIMARY KEY, logged_out INTEGER DEFAULT 0)')
            self.conn.execute('CREATE TABLE commands(aid INTEGER, value TEXT)')
            self.conn.commit()
            self.fail = False
        def save_character(self, c):
            if self.fail:raise OSError('fixture save failure')
            self.conn.execute('INSERT INTO saved(aid) VALUES(?)', (c.account_id,))
        def mark_player_logout_v0363(self, aid):self.conn.execute('UPDATE saved SET logged_out=1 WHERE aid=?',(aid,))
    class Server(Mud):
        def __init__(self):
            self.db=DB();self._stopping_v11687=False;self._client_tasks_v11687={};self._shutdown_errors_v11687=[]
            self.actors=[];self.entered=asyncio.Event();self.finished=asyncio.Event()
        def release_all_engagements_for_session(self, actor):actor.cleaned.add('engagement')
        async def broadcast_all(self,*a,**kw):raise AssertionError('STOP must not await unrelated clients')
        async def handle_client(self,reader,writer):
            actor=FixtureSession(self,reader,writer,len(self.actors)+1);self.actors.append(actor)
            writer.write(b'READY\n');await writer.drain()
            try:
                while True:
                    command=await actor.read_line()
                    if command is None:break
                    self.entered.set()
                    # Current command finishes before session save; queued
                    # second command is never dispatched after STOP.
                    await asyncio.sleep(.15)
                    self.db.conn.execute('INSERT INTO commands VALUES(?,?)',(actor.account_id,command))
                    self.finished.set()
                if actor.account_id==2:actor.closed=True  # earlier send failure
            finally:await actor.close()
    async def idle():await asyncio.Event().wait()
    async def exercise(tmp):
        s=Server();server=await asyncio.start_server(s.accept_client_v11687,'127.0.0.1',0)
        addr=server.sockets[0].getsockname();serving=asyncio.create_task(server.serve_forever())
        clients=[]
        try:
            for i in range(6):
                rd,wr=await asyncio.open_connection(*addr);clients.append((rd,wr))
                assert await rd.readline()==b'READY\n'
            ck(len(s._client_tasks_v11687)==6,'all clients including login menu tracked')
            clients[0][1].write(b'first\nsecond\n');await clients[0][1].drain();await s.entered.wait()
            event=asyncio.Event();meta=tmp/'control.json';token='ab'*32
            with patch.dict(os.environ, {'SOULBOUND_CONTROL_TOKEN':token,'SOULBOUND_CONTROL_FILE':str(meta),'SOULBOUND_CONTROL_FALLBACK_FILE':'','SOULBOUND_STOP_RESULT_REQUIRED':'1'}):
                ctrl=await start_control_v1603(event)
            import json
            md=json.loads(meta.read_text('utf-8'));ck(md['stop_result_required'] is True,'host result protocol advertised')
            cr,cw=await asyncio.open_connection('127.0.0.1',md['port'])
            cw.write(('STOP '+token+'\n').encode());await cw.drain()
            ck(await cr.readline()==b'ZATRZYMYWANIE\n','authenticated stop acknowledged');await event.wait()
            background=asyncio.create_task(idle())
            await asyncio.wait_for(s.shutdown_clients_v11687(server,(background,)),5)
            ck(s._stopping_v11687 and not server.is_serving(),'listener closed')
            ck(background.cancelled(),'background stopped')
            ck(s.finished.is_set(),'in-flight command completed without cancellation')
            ck(s.db.conn.execute('SELECT value FROM commands').fetchall()==[('first',)],'buffered command discarded')
            ck(s.db.conn.execute('SELECT aid,logged_out FROM saved ORDER BY aid').fetchall()==[(i,1) for i in range(1,6)],'5 saved including previously closed peer')
            ck(all(len(a.cleaned)==12 for a in s.actors[:5]),'combat, guide, professions, party cleaned')
            ck(not s.db.conn.in_transaction and not s._client_tasks_v11687,'committed, no clients left')
            ck(all(a.closed for a in s.actors),'all sessions closed')
            await s.actors[0].close();ck(s.db.conn.execute('SELECT count(*) FROM saved').fetchone()==(5,),'idempotent close')
            for rd,wr in clients:
                await asyncio.wait_for(rd.read(),2)
            ck(all(rd.at_eof() for rd,wr in clients),'all TCP clients EOF')
            try:await asyncio.open_connection(*addr)
            except OSError:ck(True,'new connection refused')
            else:raise AssertionError('new connection allowed')
            await close_writer(cw);await ctrl.close();ck(not meta.exists(),'control metadata removed')
        finally:
            for rd,wr in clients:await close_writer(wr)
            server.close();await server.wait_closed();await asyncio.gather(serving,return_exceptions=True)
            s.db.conn.close()
        # A non-reading peer: abort the socket after the network grace period,
        # but allow the task's current command to finish and persist.
        class Blocked:
            def __init__(self):self.ready=asyncio.Event();self.transport=self;self.aborted=False
            def is_closing(self):return False
            def write(self,data):return None
            def close(self):return None
            def abort(self):self.aborted=True;self.ready.set()
            async def wait_closed(self):await self.ready.wait()
        w=Blocked();rd=asyncio.StreamReader();completed=[]
        async def delayed():await w.ready.wait();completed.append(True)
        t=asyncio.create_task(delayed());await disconnect_clients({t:(rd,w)},grace=.01,report_interval=.01)
        ck(w.aborted and completed and not t.cancelled(),'stalled TCP abort only, not task')
        # Fail-closed if a session save fails; no success commit or hidden error.
        s=Server();srv=await asyncio.start_server(s.accept_client_v11687,'127.0.0.1',0)
        rd,wr=await asyncio.open_connection(*srv.sockets[0].getsockname());await rd.readline();s.db.fail=True
        try:await asyncio.wait_for(s.shutdown_clients_v11687(srv,()),5)
        except RuntimeError as exc:ck('OSError' in str(exc),'failed save detected')
        else:raise AssertionError('save failure swallowed')
        await close_writer(wr);s.db.conn.close()
    with tempfile.TemporaryDirectory(prefix='sb-safe-stop-') as td:
        tmp=Path(td);asyncio.run(exercise(tmp))
        import stop_soulbound_windows as stop
        from windows_runtime_state import write_state
        result=tmp/'soulbound_stop_result.json';meta={'root':str(stop.ROOT),'pid':12345,'token':'token','stop_result_required':True}
        with patch.object(stop,'LOGS',tmp),patch.object(stop,'ALT',tmp):
            ck(not stop.verified_result(meta),'missing result denied')
            write_state(result,dict(meta,code=0,backup_ok=True));ck(stop.verified_result(meta),'exact success accepted')
            write_state(result,dict(meta,code=1,backup_ok=True));ck(not stop.verified_result(meta),'child failure denied')
            write_state(result,dict(meta,code=0,backup_ok=False));ck(not stop.verified_result(meta),'backup failure denied')
            write_state(result,dict(meta,code=0,backup_ok=True,token='old'));ck(not stop.verified_result(meta),'stale token denied')
            ck(stop.verified_result({}),'older control compatible')
            write_state(result,dict(meta,code=None,backup_ok=False))
            with patch.object(stop,'live_state',return_value={}),patch.object(stop,'controls',return_value=[]),patch.object(stop,'port_open',return_value=False):
                ck(stop.main()==4,'repeated STOP cannot bypass incomplete result')
    print(f'SAFE STOP v11687: {checks}/{checks} PASS',flush=True)
    return checks

if __name__=='__main__':run()
