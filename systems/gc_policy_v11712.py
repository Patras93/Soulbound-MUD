# -*- coding: utf-8 -*-
"""Cooperative GC scheduling for the single-threaded game process.

Automatic triggering is suspended only while this task owns the policy.
Young/middle collection remains active through explicit calls. Full collection
is preferred without any TCP sessions; pressure and age force eventual work.
No collection runs in a worker thread or during an open SQLite transaction.
"""
import asyncio
import gc
import os
import sys
from contextlib import contextmanager
from time import monotonic, perf_counter

MIB = 1024 * 1024
PRESSURE_BYTES = 128 * MIB
MAX_FULL_AGE = 90 * 60  # base/fallback when memory telemetry is unavailable
MAX_ADAPTIVE_AGE = 6 * 60 * 60
IDLE_FULL_AGE = 120


def memory_reader():
    """Current process memory, not system-wide free RAM or peak RSS."""
    if sys.platform == 'win32':
        import ctypes as c
        from ctypes import wintypes as w
        class Counters(c.Structure):
            _fields_ = [('cb', w.DWORD), ('PageFaultCount', w.DWORD)] + [
                (name, c.c_size_t) for name in ('PeakWorkingSetSize', 'WorkingSetSize',
                    'QuotaPeakPagedPoolUsage', 'QuotaPagedPoolUsage',
                    'QuotaPeakNonPagedPoolUsage', 'QuotaNonPagedPoolUsage',
                    'PagefileUsage', 'PeakPagefileUsage', 'PrivateUsage')]
        kernel = c.WinDLL('kernel32', use_last_error=True)
        kernel.GetCurrentProcess.restype = w.HANDLE
        handle = kernel.GetCurrentProcess()
        get = c.WinDLL('psapi', use_last_error=True).GetProcessMemoryInfo
        get.argtypes = [w.HANDLE, c.POINTER(Counters), w.DWORD]
        get.restype = w.BOOL
        def read():
            counter = Counters(); counter.cb = c.sizeof(counter)
            return int(counter.PrivateUsage) if get(handle, c.byref(counter), counter.cb) else None
        return read
    if sys.platform.startswith('linux'):
        page = os.sysconf('SC_PAGE_SIZE')
        def read():
            try:
                with open('/proc/self/statm', encoding='ascii') as f:
                    return int(f.read().split()[1]) * page
            except (OSError, ValueError, IndexError):
                return None
        return read
    return lambda: None


class GCPolicy:
    def __init__(self, now, memory, thresholds):
        self.last_full = now
        self.last_young = now
        self.baseline = memory
        self.young_threshold = max(1, thresholds[0])
        self.middle_every = max(1, thresholds[1])
        self.young_runs = 0
        self.debt = False
        self.idle_collected = False
        self.full_age_limit = MAX_FULL_AGE

    def choose(self, now, memory, count, *, idle, transaction=False):
        if not idle:
            self.idle_collected = False
        if transaction:
            return None
        age = now - self.last_full
        pressure = memory is not None and self.baseline is not None and memory - self.baseline >= PRESSURE_BYTES
        if pressure:
            return 2, 'memory'
        limit = self.full_age_limit if memory is not None and self.baseline is not None else MAX_FULL_AGE
        if age >= limit:
            return 2, 'age'
        idle_age = IDLE_FULL_AGE
        if memory is not None and self.baseline is not None and limit > MAX_FULL_AGE:
            idle_age = max(idle_age, limit / 2)
        if idle and not self.idle_collected and age >= idle_age and (self.debt or count >= self.young_threshold):
            return 2, 'idle'
        if count >= self.young_threshold or (count > 0 and now - self.last_young >= 30):
            return (1, 'middle') if self.young_runs >= self.middle_every else (0, 'young')
        return None

    def collected(self, generation, now, memory, *, idle=False, recovered=None, reason=None):
        self.last_young = now
        if generation == 2:
            # Zero-yield full scans are expensive. Back off only when memory
            # is measurable; a pressure-triggered scan never extends the limit.
            if recovered == 0 and memory is not None and reason != "memory":
                self.full_age_limit = min(MAX_ADAPTIVE_AGE, self.full_age_limit * 2)
            elif recovered is not None or memory is None:
                self.full_age_limit = MAX_FULL_AGE
            self.last_full = now
            self.baseline = memory
            self.young_runs = 0
            self.debt = False
            self.idle_collected = idle
        else:
            self.debt = True
            self.young_runs = self.young_runs + 1 if generation == 0 else 0


class RuntimeGCPolicy(GCPolicy):
    """Prefer a quiet server and stable memory, without suppressing young GC.

    Full-age is a soft deadline with clients, and an absolute two-times
    deadline when process memory is measurable (never more than 12 hours).
    Pressure and the conservative no-telemetry policy always take precedence.
    """
    def choose(self, now, memory, count, *, idle, transaction=False):
        if not idle:
            self.idle_collected = False
        if transaction:
            return None
        if memory is None or self.baseline is None:
            return super().choose(now, memory, count, idle=idle, transaction=False)
        if memory - self.baseline >= PRESSURE_BYTES:
            return 2, 'memory'
        age = now - self.last_full
        soft = self.full_age_limit
        hard = min(12 * 60 * 60, soft * 2)
        if age >= hard:
            return 2, 'age_hard'
        # Avoid boot's expensive two-minute scan of newly allocated catalogues.
        # After a zero-yield scan do not spend half the backoff interval again.
        idle_due = 30 * 60 if soft == MAX_FULL_AGE else soft
        if idle and age >= soft:
            return 2, 'age'
        if (idle and not self.idle_collected and age >= idle_due
                and (self.debt or count >= self.young_threshold)):
            return 2, 'idle'
        if count >= self.young_threshold or (count > 0 and now - self.last_young >= 30):
            return (1, 'middle') if self.young_runs >= self.middle_every else (0, 'young')
        return None


@contextmanager
def suspend_automatic_gc():
    original = gc.get_threshold()
    enabled = gc.isenabled() and original[0] > 0
    if enabled:
        gc.set_threshold(0, original[1], original[2])
    try:
        yield original if enabled else None
    finally:
        if enabled:
            gc.set_threshold(*original)


async def manage_gc(server):
    # Policy ownership is scoped to the task, including normal shutdown and
    # cancellation. A pre-existing intentionally disabled policy is respected.
    with suspend_automatic_gc() as thresholds:
        if thresholds is None:
            return
        try:
            read_memory = memory_reader()
        except (OSError, AttributeError, ValueError):
            read_memory = lambda: None
        memory = read_memory()
        policy = RuntimeGCPolicy(monotonic(), memory, thresholds)
        next_sample = 0.0
        print('[GC POLICY v11719] mlode kolekcje aktywne; przy pomiarze RAM pierwszy idle po 30 min, po zerowym odzysku idle 180-360 min; gracze: twardy limit 180-720 min; bez pomiaru 90 min; prog 128 MiB', flush=True)
        while True:
            await asyncio.sleep(0.5)
            now = monotonic()
            if now >= next_sample:
                memory = read_memory()
                next_sample = now + 5.0
            if policy.baseline is None and memory is not None:
                policy.baseline = memory
            conn = getattr(getattr(server, 'db', None), 'conn', None)
            idle = not server.sessions and not getattr(server, "_client_tasks_v11687", ())
            action = policy.choose(now, memory, gc.get_count()[0], idle=idle,
                                   transaction=bool(getattr(conn, 'in_transaction', False)))
            if action is None:
                continue
            generation, reason = action
            start = perf_counter()
            count = gc.collect(generation)
            elapsed = perf_counter() - start
            if generation == 2:
                memory = read_memory()
            policy.collected(generation, monotonic(), memory, idle=idle, recovered=count, reason=reason)
            if generation == 2 or elapsed >= 0.1:
                mem_text = f'{memory / MIB:.1f}' if memory is not None else 'brak'
                limit = policy.full_age_limit if memory is not None else MAX_FULL_AGE
                print(f'[GC POLICY v11713] generacja={generation}; powod={reason}; czas_ms={elapsed*1000:.1f}; zebrane={count}; sesje={len(server.sessions)}; pamiec_MiB={mem_text}; limit_min={limit//60}', flush=True)
