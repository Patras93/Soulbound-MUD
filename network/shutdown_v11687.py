# -*- coding: utf-8 -*-
"""Bounded TCP teardown; command/session cleanup owns persistence."""
import asyncio


async def close_writer(writer):
    writer.close()
    waiter = asyncio.ensure_future(writer.wait_closed())
    try:
        await asyncio.wait_for(asyncio.shield(waiter), timeout=2)
    except (OSError, asyncio.TimeoutError):
        # Drop only the socket, not the process or SQLite transaction.
        writer.transport.abort()
        # Don't cancel the shared StreamWriter close future; the menu and
        # handler may both await it. Consume any delayed transport exception.
        def observe(task):
            if not task.cancelled():
                task.exception()
        waiter.add_done_callback(observe)


async def disconnect_clients(clients, *, grace=2.0, report_interval=5.0):
    snapshot = dict(clients)
    for reader, writer in snapshot.values():
        if not writer.is_closing():
            try:
                writer.write(b'\r\nSoulbound: serwer jest zatrzymywany.\r\n')
            except OSError:  # AUDIT_INTENTIONAL_PASS: peer disconnected before STOP notice
                pass
        writer.close()
        # Wake blocked readers, even if a peer stopped reading our output.
        reader.feed_eof()
    if snapshot:
        _, pending = await asyncio.wait(snapshot, timeout=grace)
        for task in pending:
            snapshot[task][1].transport.abort()
        while pending:
            # Don't cancel commands/saves just to claim a successful STOP.
            # The external STOP has its own deadline and fails closed.
            _, pending = await asyncio.wait(pending, timeout=report_interval)
            if pending:
                print(f'STOP: czekam na zakonczenie {len(pending)} sesji/zapisow.', flush=True)
    # Let task callbacks record any failures before committing the database.
    await asyncio.sleep(0)
