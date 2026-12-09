# -*- coding: utf-8 -*-
"""Observe synchronous SQLite calls; never change timeouts, transactions or SQL.

Only fixed operation names and durations are emitted. Cursor fetch and raw
connection calls outside this proxy are not measured by this instrument.
"""
from time import perf_counter, thread_time
from core.perf_diagnostics_v11320 import current, note_sql

SLOW_SECONDS = 0.1
REPORT_INTERVAL = 5.0
_last = {}
_suppressed = {}


def observe_sql(operation, call, *args, **kwargs):
    start = perf_counter()
    cpu = thread_time()
    failed = True
    try:
        result = call(*args, **kwargs)
        failed = False
        return result
    finally:
        end = perf_counter()
        elapsed = end - start
        note_sql(elapsed, commit=(operation == 'commit'))
        if elapsed >= SLOW_SECONDS:
            if end - _last.get(operation, -1e12) >= REPORT_INTERVAL:
                _last[operation] = end
                skipped = _suppressed.pop(operation, 0)
                scope = current()
                where = 'command' if scope is not None and not scope.closed else 'background'
                # No SQL text, arguments, exceptions, database paths or accounts.
                print(f'[PERF SQLITE v11713] op={operation}; wall_ms={elapsed*1000:.1f}; '
                      f'CPU_watku_ms={(thread_time()-cpu)*1000:.1f}; scope={where}; '
                      f'failed={int(failed)}; pominiete={skipped}', flush=True)
            else:
                _suppressed[operation] = _suppressed.get(operation, 0) + 1
