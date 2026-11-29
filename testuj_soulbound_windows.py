# -*- coding: utf-8 -*-
"""Isolated Windows release gate. Readable by NVDA; returns FAIL on any skipped gate.

Runs the quick, exhaustive and five-player localhost TCP checks in disposable
workspaces. Stage processes have hard deadlines so the batch never hangs forever.
"""
from __future__ import annotations

import datetime as dt
from concurrent.futures import ThreadPoolExecutor
import shutil
from contextlib import closing
import sqlite3
import os
from pathlib import Path
import platform
import queue
import socket
import subprocess
import sys
import tempfile
import threading
import time
import traceback

ROOT = Path(__file__).resolve().parent
LOG = ROOT / 'logs' / 'TESTY_Soulbound.log'
STAGES = (
    ('SZYBKI PREDEPLOY', 'predeploy_check.py', 1800),
    ('PELNY AUDYT', 'predeploy_full.py', 2100),
    ('SCENARIUSZE 4.0 AI / OCEAN / PROFESJE', 'validation/v2200_master_depths_ai.py', 180),
    ('MISTRZOWSKIE RECEPTURY / MODULY FLOTY', 'validation/v2201_fleet_mastery.py', 180),
    ('SCENARIUSZE 5.0: AI / 42 RECEPTURY / OCEAN', 'validation/v2300_world_professions_ocean.py', 180),
    ('AUDYT POKRYCIA WZDLUZ I WSZERZ', 'validation/v2302_coverage_contract.py', 180),
    ('ZADANIA — PRAWDZIWE ZDARZENIA I IZOLACJA', 'validation/v2310_event_contract.py', 180),
    ('AUTOGRACZ — MAPA, NPC, SCIEZKI', 'validation/v2320_autonomous_routes.py', 180),
    ('5 KLIENTOW TCP + RESTART', 'validation/v2102_tcp_six_players.py', 900),
)
ULTRA_STAGES = (
    ('KLASY 14 - SKILLE I MISTRZOSTWO',10,120),
    ('RASY 14 - KOMBINACJE',11,120),
    ('PROFESJE - REGULY I NAGRODY',12,120),
    ('SWIAT - LOKACJE, QUESTY I ZDARZENIA',13,180),
    ('LOCHY I WYSOKIE TERENY LVL 100-600',14,120),
    ('BOSSOWIE - REGR. SPRAWNYCH SPAWNOW',15,120),
    ('NAJEMNICY - SKALOWANIE I DAMAGE',16,120),
    ('GOSPODARKA - CENY',17,120),
    ('GOSPODARKA - TRANSAKCJE I REGRESJE',18,120),
    ('BALANS REGIONALNY',19,120),
    ('QUESTY - EXP, FAME, ZLOTO',20,180),
    ('WINDOWS - ZAMYKANIE I BRAK BLOKAD',21,120),
    ('SQLITE WAL - BACKUP, RESTORE, BLAD',22,120),
    ('WATCHDOG - AWARIA, BACKOFF I STOP',23,120),
    ('5 SESJI TCP - PRYWATNY SERWER',24,240),
    ('SQLITE LIVE - KOPIA I MIGRACJA SCHEMATU',25,180),
)
STAGES = STAGES + tuple((name, f'validation/predeploy_ultra_v2327.py --case {number}', timeout)
                         for name, number, timeout in ULTRA_STAGES)
ULTIMATE_STAGES = (
    ('KOMENDY I QUESTY - POKRYCIE REJESTRU', 26, 240),
    ('KOPALNIE - KIERUNKI', 27, 180),
    ('KOPALNIE - TRWALOSC TUNELI', 28, 180),
    ('OBRAZENIA ZYWIOLOWE', 29, 180),
    ('AOE - AI I OPTYMALIZACJA', 30, 180),
    ('PROGRESJA 50+', 31, 240),
    ('BALANS TEMPA GRINDU', 32, 180),
    ('PROFESJE - KRZYWE EXP', 33, 180),
    ('NARZEDZIA - KRZYWE EXP', 34, 180),
    ('ZAMOWIENIA I ODDANIE', 35, 180),
    ('ODRADZANIE MOBOW', 36, 180),
    ('EXP CAP I FAME', 37, 180),
    ('ROWNOLEGLE SWIATY', 38, 180),
    ('FAUNA TERENOW', 39, 180),
    ('POCZATKOWE WALKI', 40, 180),
    ('CONSIDER - REGIONY', 41, 180),
    ('TYTANI', 42, 180),
    ('WINDOWS - KOPANIE', 43, 180),
    ('STAROZYTNE KROLESTWA', 44, 180),
    ('SQLite - NAGLA AWARIA I WAL', 45, 120),
    ('SQLite - 4 PISARZY 400 COMMITOW', 46, 120),
    ('SECURITY - ZLE ZIPY BLOKOWANE', 47, 120),
    ('SECURITY - STARY PASS I PODMIENIONY ZIP BLOKOWANY', 48, 120),
    ('SQLITE - ZACHOWANIE DANYCH POSTACI NA KLONIE', 49, 180),
    ('TCP - 3 FALE PO 5 POLACZEN', 50, 240),
)
STAGES = STAGES + tuple((name, f'validation/predeploy_ultimate_v2328.py --case {number}', timeout)
                         for name, number, timeout in ULTIMATE_STAGES)


ULTIMATE60_STAGES = (
    ('KOMENDY - ROUTING, ALIASY, IZOLACJA',51,240),
    ('LOWCY I NAJEMNICY - ZALICZANIE',52,120),
    ('GŁĘBOKIE LOCHY - PRESJA I BALANS',53,120),
    ('PORTALE DRUZYNY I CHECKPOINTY',54,330),
    ('ZAMOWIENIA - RZECZYWISTE NAGRODY',55,330),
    ('AUTOMATYCZNA EKSPLORACJA - TRWALOSC',56,120),
    ('ZADANIA KLASOWE - CYKL ODNOWY',57,330),
    ('GILDIE - SKALOWANIE I KOSZTY',58,120),
    ('LECZENIE I PRZYWOLANIA W DRUZYNIE',59,120),
    ('SQLITE KLON / MIGRACJA / PLUS 5000+ REGRESJI',60,360),
)
STAGES = STAGES + tuple((name, ('validation/predeploy_plus_gate_v2330.py' if number == 60 else
                          f'validation/predeploy_ultimate60_v2329.py --case {number}'), timeout)
                         for name,number,timeout in ULTIMATE60_STAGES)




def v107_gate_proof(version, completed):
    """Fail closed for every release inheriting physical EQ v107.

    Only one actually executed, successful v107 functional suite is enough.
    A missing report, a nonzero result or a duplicate report rejects the
    release, including version 111.00.0.
    """
    try:
        numbers=tuple(int(part) for part in version.split('.'))
    except (ValueError,AttributeError,TypeError):
        return False
    if len(numbers)!=3:
        return False
    # Later releases inheriting physical EQ protection must explicitly run
    # this audit too; an unrecognized future version may never auto-PASS.
    return (numbers[0]<107 or
            (len(completed)==1 and completed[0][1]==0))



def future_release_proof(version, completed):
    """A future release inherits EQ safety through current, executed gates.

    Historical v107-v112 scripts are version-locked and cannot be required
    as installers or approval sources for v113+.  Instead require ALL three
    new gates, including read-only verification of real physical equipment.
    No individual PASS, synthetic fixture, or missing gate can approve a release.
    """
    try:
        number=tuple(int(part) for part in version.split('.'))
    except (ValueError,TypeError,AttributeError):return False
    if len(number)!=3:return False
    if number <= (112,0,0):return True
    expected=('UNIWERSALNE TESTY NOWEGO WYDANIA',
              'FIZYCZNE EQ NA KOPII BAZY',
              'SZESC GRACZY TCP, QUESTY I RESTART')
    return (len(completed)==len(expected) and
            all(row[0]==name and type(row[1]) is int and row[1]==0
                for name,row in zip(expected,completed)))


def source_db_for_gate():
    """Discover actual existing SQLite for read-only migration verification.

    No test DB, backup, or release-bundled DB is accepted as a substitute for
    a live installation. Explicit paths are authoritative (including errors).
    """
    configured = os.environ.get('SOULBOUND_ULTRA_SOURCE_DB', '').strip()
    inherited = os.environ.get('SOULBOUND_DB', '').strip()
    if configured:
        candidates = [Path(configured)]
    elif inherited:
        candidates = [Path(inherited)]
    else:
        candidates = [ROOT/'soulbound.db']
        # Standard Windows installation; only use it if the file truly exists.
        if os.name == 'nt':
            candidates.append(Path('C:/Soulbound-MUD/soulbound.db'))
    problems = []
    for candidate in candidates:
        try:
            candidate = candidate.expanduser().resolve()
            if not candidate.is_file():
                problems.append(f'nie istnieje: {candidate}')
                continue
            # Open strictly read-only: a malformed file is not an acceptable
            # "production snapshot" and must never generate a false PASS.
            with closing(sqlite3.connect(candidate.as_uri()+'?mode=ro',
                                         uri=True, timeout=10)) as db:
                db.execute('PRAGMA query_only=ON')
                table_names = {r[0] for r in db.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'")}
                if not {'accounts','characters'} <= table_names:
                    problems.append(f'brak kont/postaci w SQLite: {candidate}')
                    continue
            return candidate
        except (OSError, sqlite3.Error) as exc:
            problems.append(f'{candidate}: {type(exc).__name__}: {exc}')
    raise RuntimeError(
        'Brak prawdziwej bazy Soulbound do trzech testow migracji. '
        'Podaj sciezke: TESTUJ_Soulbound.bat "C:\\Soulbound-MUD\\soulbound.db" '
        'lub uruchom PREDEPLOY_NOWEJ_WERSJI.bat z folderu dzialajacej instalacji. '
        'Sprawdzone: ' + ('; '.join(problems) if problems else '(brak)'))


def kill_owned_process(proc):
    """Stop *only* a child started by this runner, including its TCP subprocess."""
    if proc.poll() is not None:
        return
    if os.name == 'nt':
        try:
            subprocess.run(['taskkill', '/PID', str(proc.pid), '/T', '/F'],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=8, check=False)
        except (OSError, subprocess.TimeoutExpired):
            proc.kill()
    else:
        import signal
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            return
        except OSError:
            proc.terminate()
    try:
        proc.wait(timeout=8)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=8)


def stage_env(temp):
    # Never inherit production DB, tokens, Railway ports, persistent seed paths.
    env = os.environ.copy()
    for key in ('PORT', 'RAILWAY_TCP_APPLICATION_PORT', 'RAILWAY_VOLUME_MOUNT_PATH',
                'DATABASE_URL', 'SOULBOUND_WORLD_SEED_FILE', 'SOULBOUND_WORLD_SEED',
                'SOULBOUND_ADMIN_ACCOUNTS', 'SOULBOUND_CONTROL_FILE',
                'SOULBOUND_CONTROL_TOKEN', 'SOULBOUND_FULL_AUDIT',
                'SOULBOUND_HISTORICAL_AUDITS', 'SOULBOUND_SMTP_PASSWORD',
                'SOULBOUND_MAIL_PASSWORD', 'SMTP_PASSWORD'):
        env.pop(key, None)
    env.update(PYTHONUTF8='1', PYTHONIOENCODING='utf-8', PYTHONUNBUFFERED='1',
               PYTHONDONTWRITEBYTECODE='1', SOULBOUND_HOST='127.0.0.1',
               SOULBOUND_V108_PREDEPLOY='1',
               SOULBOUND_DB=str(Path(temp) / 'audit.sqlite'),
               SOULBOUND_WORLD_SEED_FILE=str(Path(temp) / 'audit_seed.txt'))
    if (ROOT/'VERSION').read_text(encoding='utf-8-sig').strip() in ('110.00.0','111.00.0','112.00.0'):
        env.update(SOULBOUND_V107_STAGING='1', SOULBOUND_V109_STAGING='1',
                   SOULBOUND_V110_STAGING='1')
        if (ROOT/'VERSION').read_text(encoding='utf-8-sig').strip() in ('111.00.0','112.00.0'):
            env['SOULBOUND_V111_STAGING']='1'
        if (ROOT/'VERSION').read_text(encoding='utf-8-sig').strip()=='112.00.0':
            env['SOULBOUND_V112_STAGING']='1' 
    # All later releases reuse the same isolated PREDEPLOY contract.
    # They must not require an old version-specific staging activator.
    if tuple(map(int,(ROOT/'VERSION').read_text(encoding='utf-8-sig').strip().split('.'))) > (112,0,0):
        env['SOULBOUND_UNIVERSAL_STAGING']='1'
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(('127.0.0.1', 0))
        env['SOULBOUND_PORT'] = str(sock.getsockname()[1])
    return env


def run_stage(path, env, deadline, say, *, root=None, stop_event=None):
    """Run one gate with a hard deadline and a spool file, never stdout PIPE.

    Some historical tests launch subprocesses that inherit stdout.  A reader
    waiting for pipe EOF can hang after the actual gate process has exited,
    which used to report a false timeout (124).  Only the gate PID determines
    success; a timeout still kills its own process tree and reports FAIL.
    """
    root = root or ROOT
    proc = None
    try:
        parts = path.split(' ')
        cmd = [sys.executable, '-u', str(root / parts[0]), *parts[1:]]
        flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == 'nt' else 0
        # TemporaryFile is seekable and does not rely on pipe EOF.  The file
        # also safely handles large verbose audits without PIPE deadlocks.
        with tempfile.TemporaryFile(mode='w+b') as output:
            proc = subprocess.Popen(
                cmd, cwd=str(root), env=env, creationflags=flags,
                start_new_session=(os.name != 'nt'), stdin=subprocess.DEVNULL,
                stdout=output, stderr=subprocess.STDOUT,
            )
            timed_out = False
            cancelled = False
            limit = time.monotonic() + deadline
            while True:
                if stop_event is not None and stop_event.is_set():
                    cancelled = True
                    code = 125  # Aborted after a different blocking FAIL.
                    kill_owned_process(proc)
                    break
                remaining = limit - time.monotonic()
                if remaining <= 0:
                    timed_out = True
                    code = 124
                    kill_owned_process(proc)
                    break
                try:
                    code = proc.wait(timeout=min(0.5, remaining))
                    break
                except subprocess.TimeoutExpired:
                    continue
            # Read *after* the direct PID ends; descendants cannot keep the
            # audit blocked merely by holding their inherited stdout open.
            output.seek(0)
            for line in output:
                say(line.decode('utf-8', errors='replace').rstrip('\r\n'))
            if timed_out:
                say(f'FAIL: Przekroczony limit czasu {deadline} sekund. Proces zakonczony.')
            if cancelled:
                say('POMINIETO: inny test zglosil blokujacy FAIL; proces tej proby zakonczony.')
            return code
    finally:
        if proc is not None and proc.poll() is None:
            kill_owned_process(proc)


# One independent candidate/SQLite per worker; each mandatory gate is run once.
# A 16-thread Ryzen runs up to eight simultaneous isolated stage processes.
# Never blindly fill all logical threads: protect RAM and leave CPU for Windows,
# NVDA, TCP child servers, the live Soulbound server and the filesystem cache.
MAX_PARALLEL_WORKERS = 8
# These four late gates each load the complete runtime/catalogue. Their
# simultaneous cold starts can contend for CPU/RAM on Windows. Do not reduce
# concurrency for unrelated short gates, and never charge queue time to a gate.
LATE_RUNTIME_GATE_TITLES = frozenset((
    'PORTALE DRUZYNY I CHECKPOINTY',
    'ZAMOWIENIA - RZECZYWISTE NAGRODY',
    'ZADANIA KLASOWE - CYKL ODNOWY',
    'SQLITE KLON / MIGRACJA / PLUS 5000+ REGRESJI',
))
LATE_RUNTIME_GATE_CONCURRENCY = 2
_MIB = 1024 * 1024


def available_predeploy_memory_bytes():
    """Current available RAM, not total installed RAM; no third-party packages."""
    if sys.platform == 'win32':
        import ctypes
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ('dwLength', ctypes.c_ulong), ('dwMemoryLoad', ctypes.c_ulong),
                ('ullTotalPhys', ctypes.c_ulonglong), ('ullAvailPhys', ctypes.c_ulonglong),
                ('ullTotalPageFile', ctypes.c_ulonglong), ('ullAvailPageFile', ctypes.c_ulonglong),
                ('ullTotalVirtual', ctypes.c_ulonglong), ('ullAvailVirtual', ctypes.c_ulonglong),
                ('ullAvailExtendedVirtual', ctypes.c_ulonglong),
            ]
        status = MEMORYSTATUSEX()
        status.dwLength = ctypes.sizeof(status)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return int(status.ullAvailPhys)
        return None
    if sys.platform.startswith('linux'):
        try:
            with open('/proc/meminfo', encoding='ascii') as info:
                memory = next(int(line.split()[1]) * 1024 for line in info
                              if line.startswith('MemAvailable:'))
        except (OSError, ValueError, StopIteration):
            return None
        # Respect cgroup v2 when available. A v1/non-cgroup host has no
        # memory.max and uses MemAvailable; an unreadable v2 cgroup fails
        # closed (unknown RAM => at most four parallel workers).
        cgroup_root = Path('/sys/fs/cgroup')
        try:
            max_text = (cgroup_root / 'memory.max').read_text(encoding='ascii').strip()
        except FileNotFoundError:
            return memory
        except (OSError, ValueError):
            return None
        if max_text == 'max':
            return memory
        try:
            current = int((cgroup_root / 'memory.current').read_text(encoding='ascii').strip())
            cgroup_limit = int(max_text)
        except (OSError, ValueError):
            return None
        return min(memory, max(0, cgroup_limit - current))
    return None


def recommended_predeploy_workers(logical_threads=None, available_bytes=None):
    """Limit concurrent full candidates by threads AND available physical RAM.

    A worker may spawn further Python/TCP subprocesses; budget 768 MiB per
    worker and keep 2 GiB free for the OS, live game and screen reader.
    Unknown available RAM fails safe to four workers, never assumes 16 GiB.
    """
    if logical_threads is None:
        logical_threads = os.cpu_count() or 2
    if available_bytes is None:
        available_bytes = available_predeploy_memory_bytes()
    cpu_limit = min(MAX_PARALLEL_WORKERS, max(1, int(logical_threads) // 2))
    if available_bytes is None:
        return min(cpu_limit, 4)
    memory_budget = max(0, int(available_bytes) - 2048 * _MIB)
    memory_limit = max(1, memory_budget // (768 * _MIB))
    return min(cpu_limit, memory_limit)


AVAILABLE_RAM_AT_START = available_predeploy_memory_bytes()
PARALLEL_WORKERS = recommended_predeploy_workers(available_bytes=AVAILABLE_RAM_AT_START)


def critical_path_stage_order(stages, *, post60_count=0, phase='ETAP'):
    """Schedule independent long gates early; preserve original proof indices.

    No gate is cached, skipped, merged, or replaced. All workers continue to
    use disposable per-worker copies plus a fresh SQLite/localhost scratch.
    """
    indices=list(range(len(stages)))
    if phase == 'ETAP' and post60_count:
        if post60_count < 1 or len(stages)-post60_count != len(STAGES):
            raise ValueError('Nieprawidlowy zestaw bramek PREDEPLOY')
        priority=(
            'SZYBKI PREDEPLOY',
            'PELNY AUDYT',
            '5 KLIENTOW TCP + RESTART',
            'V105 BOSSOWIE TCP 5 KLIENTOW / QUEST I NAGRODY',
            'SZESC GRACZY TCP, QUESTY I RESTART',
            'V105 KATALOGI I BALANS',
        )
        ordered=[i for title in priority for i,item in enumerate(stages)
                 if item[0]==title]
        return ordered+[i for i in indices if i not in ordered]
    if phase == 'ETAP':
        indices.sort(key=lambda index: stages[index][0] == '5 KLIENTOW TCP + RESTART')
    return indices


def run_parallel_stages(stages, say, *, phase='ETAP', staging_v106=False,
                        max_workers=PARALLEL_WORKERS, post60_count=0):
    """Run every mandatory gate exactly once, fail closed, with isolated roots.

    Return results in the original stage order. Each worker owns its private
    copy of the *exact* staged candidate; every stage still gets a fresh
    temporary SQLite DB and a separate localhost port via stage_env().
    """
    stages = tuple(stages)
    if not stages:
        return []
    workers = min(max(1, max_workers), len(stages))
    pending = queue.Queue()
    indices = critical_path_stage_order(stages, post60_count=post60_count,
                                        phase=phase)
    old_gate_count = len(stages) - post60_count
    for index in indices:
        pending.put(index)
    results = [None] * len(stages)
    report_lock = threading.Lock()
    abort = threading.Event()  # first hard FAIL stops queued and running stages
    late_runtime_slots = threading.BoundedSemaphore(LATE_RUNTIME_GATE_CONCURRENCY)
    # Five-client TCP and six-client TCP/boss gates use isolated worker copies,
    # scratch SQLite and separate localhost ports. On future releases they may
    # start before unrelated short audits. Historical releases retain their
    # previous queue order. No proof is accepted before every gate finishes.
    # v113.00.30: return to real concurrent progression. A Windows 11
    # measurement found that limiting all non-audit stages to two slots while
    # the long audits run INCREASED overall PREDEPLOY from ~29 to ~36 minutes.
    # The RAM-aware max_workers cap remains in force. No stage is skipped.

    with tempfile.TemporaryDirectory(prefix='soulbound-predeploy-workers-') as root_temp:
        roots = []
        # Read-only candidate source is cloned only once per worker, rather
        # than once per one of the 60 legacy stages.
        for worker_id in range(workers):
            worker_root = Path(root_temp) / f'candidate-{worker_id}'
            shutil.copytree(ROOT, worker_root, ignore=shutil.ignore_patterns('__pycache__', '*.pyc', 'logs'))
            (worker_root / 'logs').mkdir(exist_ok=True)
            roots.append(worker_root)

        def worker(worker_id):
            root = roots[worker_id]
            while True:
                try:
                    index = pending.get_nowait()
                except queue.Empty:
                    return
                title, script, deadline = stages[index]
                if abort.is_set():
                    results[index] = (title, 125)
                    pending.task_done()
                    continue
                # Wait for the limited late-runtime slot BEFORE launching a
                # process or starting its deadline. A different hard FAIL
                # must still cancel any stage waiting here.
                acquired = False
                if title in LATE_RUNTIME_GATE_TITLES:
                    while not abort.is_set():
                        if late_runtime_slots.acquire(timeout=0.25):
                            acquired = True
                            break
                    if not acquired or abort.is_set():
                        if acquired:
                            late_runtime_slots.release()
                        results[index] = (title, 125)
                        pending.task_done()
                        continue
                began = time.monotonic()
                output_lines = []
                try:
                    if abort.is_set():
                        raise RuntimeError('Przerwano: poprzedni etap FAIL')
                    with report_lock:
                        gate_group=('DODATKOWE' if post60_count and index>=old_gate_count else phase)
                        gate_index=(index-old_gate_count+1 if post60_count and index>=old_gate_count else index+1)
                        gate_total=(post60_count if post60_count and index>=old_gate_count else old_gate_count)
                        say(f'\nSTART: {gate_group} {gate_index}/{gate_total}: {title} [{script}]')
                    if not (root / script.split()[0]).is_file():
                        output_lines.append('FAIL: Brak wymaganego pliku: ' + script)
                        code = 2
                    else:
                        v110_stage=(ROOT/'VERSION').read_text(encoding='utf-8-sig').strip()=='110.00.0'
                        stage_prefix='sb110_predeploy_stage_' if v110_stage else 'soulbound-predeploy-stage-'
                        with tempfile.TemporaryDirectory(prefix=stage_prefix) as scratch:
                            env = stage_env(scratch)
                            if staging_v106 and 'KOPII' not in title:
                                env['SOULBOUND_V106_STAGING'] = '1'
                            code = run_stage(script, env, deadline, output_lines.append, root=root, stop_event=abort)
                except BaseException as exc:
                    code = 99
                    output_lines.append('BLAD TESTERA: ' + type(exc).__name__ + ': ' + str(exc))
                    output_lines.append(traceback.format_exc().strip())
                finally:
                    # Publish failure before waking another waiting runtime gate.
                    if code not in (0, 125):
                        abort.set()
                    if acquired:
                        late_runtime_slots.release()
                elapsed = time.monotonic() - began
                # Keep each stage's messages together for human/NVDA readability.
                with report_lock:
                    for line in output_lines:
                        say(line)
                    say(f'KONIEC: {title} | {"PASS" if code == 0 else "FAIL"} | '
                        f'kod {code} | czas {elapsed:.1f} s')
                results[index] = (title, code)
                if code not in (0, 125):
                    abort.set()
                pending.task_done()

        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix='sb-predeploy') as executor:
            jobs = [executor.submit(worker, i) for i in range(workers)]
            for job in jobs:
                job.result()
    if any(result is None for result in results):
        raise RuntimeError('PREDEPLOY: zabraklo wyniku jednego z etapow.')
    if abort.is_set():
        say('PREDEPLOY PRZERWANY PO FAIL: pominięte etapy mają kod 125; nie ma zgody na wdrożenie.')
    return results


def main():
    LOG.parent.mkdir(exist_ok=True, parents=True)
    try:
        sys.stdout.reconfigure(errors='replace')
    except (ValueError, AttributeError):  # AUDIT_INTENTIONAL_PASS: non-console hosts may lack reconfigure
        pass
    status = []
    with LOG.open('w', encoding='utf-8', errors='replace', buffering=1) as logfile:
        def say(msg=''):
            print(msg, flush=True)
            logfile.write(msg + '\n')
            logfile.flush()

        say('SOULBOUND v3.31.5 - PREDEPLOY 5 GRACZY ULTIMATE 60 PLUS')
        say('Start: '+dt.datetime.now().astimezone().isoformat(timespec='seconds'))
        overall_started = time.monotonic()
        say('Python: '+sys.version.splitlines()[0])
        say('System: '+platform.platform())
        say('Folder gry: '+str(ROOT))
        say('Baza prawdziwych graczy: tylko odczyt przez backup SQLite w etapach 25/49/60; zapisy wylacznie w TEMP')
        say('TCP: tylko 127.0.0.1, 5 zalogowanych graczy, 5 TCP i 3 fale po 5 TCP localhost')
        say('PASS: 60 etapow PLUS + 3 bramki v105; dla v106 osobne 2 bramki; dla v107 dodatkowo 33 regresje v107.')
        say('-' * 72)
        candidate_version = (ROOT/'VERSION').read_text(encoding='utf-8').strip()
        from validation.v10800_release_readiness import (release_at_least_108,
                                                          unmet_requirements as v108_missing)
        if candidate_version == '108.00.0':
            missing_v108 = v108_missing(ROOT)
            if missing_v108:
                say('V108 PREDEPLOY: FAIL PRZED 60 ETAPAMI; stare 60/60 nie zatwierdza wersji v108.')
                for number, reason in enumerate(missing_v108, 1):
                    say(f'BLOKADA V108 {number}: {reason}')
                say('WYNIK KONCOWY: FAIL - NIE WDRAZAJ; produkcja i baza bez zmian.')
                return 3
        if candidate_version == '112.00.0':
            from validation.v11200_release_readiness import unmet_requirements as v112_missing
            missing_v112=v112_missing(ROOT)
            if missing_v112:
                for number,reason in enumerate(missing_v112,1):
                    say(f'BLOKADA V112 {number}: {reason}')
                say('WYNIK KONCOWY: FAIL - NIE WDRAZAJ')
                return 3
        if candidate_version == '111.00.0':
            from validation.v11100_release_readiness import unmet_requirements as v111_missing
            missing_v111=v111_missing(ROOT)
            if missing_v111:
                for number,reason in enumerate(missing_v111,1):
                    say(f'BLOKADA V111 {number}: {reason}')
                say('WYNIK KONCOWY: FAIL - NIE WDRAZAJ')
                return 3
        if candidate_version == '110.00.0':
            from validation.v11000_release_readiness import unmet_requirements as v110_missing
            missing_v110=v110_missing(ROOT)
            if missing_v110:
                for number,reason in enumerate(missing_v110,1):
                    say(f'BLOKADA V110 {number}: {reason}')
                say('WYNIK KONCOWY: FAIL - NIE WDRAZAJ')
                return 3
        if candidate_version == '109.00.0':
            from validation.v10900_release_readiness import unmet_requirements as v109_missing
            missing_v109 = v109_missing(ROOT)
            if missing_v109:
                for number, reason in enumerate(missing_v109, 1):
                    say(f'BLOKADA V109 {number}: {reason}')
                say('WYNIK KONCOWY: FAIL - NIE WDRAZAJ')
                return 3
        # v107: stop immediately if the staged release has known production
        # blockers. Historical 60/60 tests mostly inspect pre-v107 gameplay;
        # a green result without this gate would be dangerously misleading.
        if (ROOT/'VERSION').read_text(encoding='utf-8').strip() == '107.00.0':
            from validation.v10700_release_readiness import unmet_requirements, eq_readiness_diagnostics
            missing = unmet_requirements()
            if missing:
                say('V107 PREDEPLOY: FAIL PRZED STARTEM; nie tracimy godziny na 60 historycznych etapów.')
                for index,reason in enumerate(missing,1):
                    say(f'BLOKADA {index}: {reason}')
                for detail in eq_readiness_diagnostics():
                    say('V107 DIAGNOSTYKA TESTU EQ: '+detail)
                # The past Windows logs repeated only the known blockers;
                # collect the actionable physical-EQ counts on a read-only
                # snapshot so the owner needn't guess which BAT to launch.
                # Never turn that diagnostic into a release PASS.
                if any('EQ' in reason or 'ekwipunku' in reason for reason in missing):
                    say('V107 EQ: dodatkowy AUDYT KOPII PRAWDZIWEJ BAZY - bez STOP i bez zapisu do oryginalu.')
                    try:
                        real_db=source_db_for_gate()
                        test_env=os.environ.copy()
                        test_env['PYTHONDONTWRITEBYTECODE']='1'
                        test_env['SOULBOUND_HOST']='127.0.0.1'
                        report=subprocess.run(
                            [sys.executable,'-B','-m','validation.v10700_eq_ledger_live_clone',
                             '--db',str(real_db)], cwd=ROOT,env=test_env,
                            stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT,timeout=180,check=False)
                        for detail in report.stdout.decode('utf-8',errors='replace').splitlines():
                            say('  EQ: '+detail)
                        say('  EQ AUDYT KOD: '+str(report.returncode)+' (to NIE jest zgoda na wdrozenie).')
                        # The existing count-only audit cannot prove that
                        # trade/banking/evolution adapters actually work on
                        # a backup of the user's data. Rehearse transactions
                        # only on a SECOND disposable SQLite clone and roll
                        # back all hypothetical player changes.
                        if report.returncode == 4:
                            routes=subprocess.run(
                                [sys.executable,'-B','-m','validation.v10700_eq_routes_on_real_backup',
                                 '--db',str(real_db)],cwd=ROOT,env=test_env,
                                stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT,timeout=300,check=False)
                            for detail in routes.stdout.decode('utf-8',errors='replace').splitlines():
                                say('  EQ TRANSAKCJE: '+detail)
                            say('  EQ TRANSAKCJE KOD: '+str(routes.returncode)+
                                ' (bez zgody na wdrozenie).')
                    except (OSError,ValueError,RuntimeError,subprocess.TimeoutExpired) as diagnostic_error:
                        say('  EQ AUDYT NIEPELNY: '+type(diagnostic_error).__name__+': '+str(diagnostic_error))
                say('WYNIK KONCOWY: FAIL - NIE WDRAZAJ; gra i baza bez zmian.')
                return 3
        try:
            source = source_db_for_gate()
            # Keep this setting when a stage overrides SOULBOUND_DB with its
            # private scratch SQLite. Stage migrations read source in mode=ro.
            os.environ['SOULBOUND_ULTRA_SOURCE_DB'] = str(source)
            say('SQLITE SOURCE (wylacznie do odczytu): '+str(source))
            say('Weryfikacja kont/postaci bazy wejsciowej: PASS')
        except (OSError, ValueError, RuntimeError) as exc:
            say('FAIL PRZED STARTEM: '+str(exc))
            say('WYNIK KONCOWY: FAIL - NIE WDRAZAJ, brak wymaganej bazy SQLite')
            say('Koniec: '+dt.datetime.now().astimezone().isoformat(timespec='seconds'))
            return 2
        say('KONTROLA WSTEPNA: 298 metod AST, silnik, ciala, EQ, upiory przed 60 etapami.')
        with tempfile.TemporaryDirectory(prefix='soulbound-predeploy-fastgate-') as preflight_dir:
            env = stage_env(preflight_dir)
            code = run_stage('predeploy_fast_gate.py', env, 180, say)
        if code != 0:
            say('KONTROLA WSTEPNA FAIL: 60 etapow nie rozpoczeto. Bez STOP i bez wdrozenia.')
            say('WYNIK KONCOWY: FAIL - NIE WDRAZAJ')
            say('Koniec: '+dt.datetime.now().astimezone().isoformat(timespec='seconds'))
            return 1
        # Run the current-version universal checks BEFORE the expensive legacy
        # 60 PLUS gates. A missing import/new release regression must fail fast;
        # successful preflight is retained as the exact required first future
        # gate and is NOT run again after the 60. EQ and authenticated TCP
        # remain mandatory, but can overlap legacy tests. No PASS is issued early.
        universal_preflight = None
        if tuple(map(int, candidate_version.split('.'))) > (112, 0, 0):
            say('PRZED 60 PLUS: 25 aktualnych bramek uniwersalnych (fail-fast).')
            with tempfile.TemporaryDirectory(prefix='soulbound-universal-preflight-') as quick_dir:
                quick_env = stage_env(quick_dir)
                quick_code = run_stage('validation/current_universal_release_suite.py',
                                       quick_env, 1200, say)
            universal_preflight = ('UNIWERSALNE TESTY NOWEGO WYDANIA', quick_code)
            if quick_code != 0:
                say('UNIWERSALNE BRAMKI FAIL: nie uruchamiam kosztownego 60 PLUS.')
                say('WYNIK KONCOWY: FAIL - NIE WDRAZAJ, test uniwersalny nie przeszedl')
                say('Log do przeslania: ' + str(LOG))
                say('Koniec: ' + dt.datetime.now().astimezone().isoformat(timespec='seconds'))
                return 1
            say('UNIWERSALNE BRAMKI PRZED 60 PLUS: PASS; test nie bedzie powtarzany.')
        ram_msg = ('nieznany' if AVAILABLE_RAM_AT_START is None else
                   f'{AVAILABLE_RAM_AT_START / (1024 ** 3):.1f} GiB')
        say('PLAN CPU: 60/60 PLUS oraz wymagane dodatkowe testy TCP, EQ i SQLite '
            'w osobnych kopiach; dlugie testy na poczatku, bez pomijania bramek.')
        say(f'TRYB: {PARALLEL_WORKERS} izolowane kopie kodu; '
            f'{os.cpu_count() or 2} watkow CPU, wolny RAM {ram_msg}; '
            '60/60 PLUS bez pomijania, przerwanie po pierwszym FAIL.')
        # Future releases run the same 60 old gates AND the five independent
        # mandatory additional gates as ONE capped 8-worker batch. The long
        # TCP/audit/boss tests can start immediately after the fail-fast checks;
        # there is no second serial wave after 60/60. Results are still split
        # into identical historical and additional proof identities.
        v105_extra=[]
        future_post60=[]
        candidate_number = tuple(map(int, candidate_version.split('.')))
        v105_stages=(
            ('V105 KATALOGI I BALANS', 'validation/v10500_release_predeploy.py', 420),
            ('V105 MIGRACJA PRAWDZIWEJ BAZY TYLKO KOPIA', 'validation/v10500_windows_migration_gate.py', 240),
            ('V105 BOSSOWIE TCP 5 KLIENTOW / QUEST I NAGRODY', 'validation/v10500_tcp_boss_rewards.py', 900),
        )
        future_stages=(
            ('FIZYCZNE EQ NA KOPII BAZY', 'validation/v10800_v107_equipment_compat_gate.py',1200),
            ('SZESC GRACZY TCP, QUESTY I RESTART', 'validation/v11000_tcp_six_players.py',900),
        )
        future_batch = candidate_number > (112,0,0)
        all_gates = STAGES+(v105_stages+future_stages if future_batch else ())
        if future_batch:
            say('HARMONOGRAM: 60 PLUS i 5 dodatkowych bramek w jednym limicie '
                f'{PARALLEL_WORKERS} izolowanych procesow; nic nie jest pomijane.')
        try:
            all_results=run_parallel_stages(
                all_gates,say,post60_count=5 if future_batch else 0)
            status=all_results[:len(STAGES)]
            if future_batch:
                additional=all_results[len(STAGES):]
                v105_extra=additional[:3]
                future_post60=additional[3:]
        except KeyboardInterrupt:
            say('PRZERWANO: CTRL+C, nie wydawaj tej wersji jako PASS')
            status.append(('RECZNIE PRZERWANE', 130))
        except BaseException as exc:
            say('BLAD TESTERA: '+type(exc).__name__+': '+str(exc))
            say(traceback.format_exc().strip())
            status.append(('BLAD TESTERA', 99))
        if not future_batch and len(status)==60 and all(code==0 for _,code in status):
            v105_extra=run_parallel_stages(v105_stages, say, phase='V105')
        # v106: Mandatory release-candidate checks. The 60 legacy stages run
        # with the historical defaults and cannot validate new staging-only v106.
        # Never advertise 60/60 PASS without exercising real v106 gameplay.
        v106_extra=[]
        actual_version=(ROOT/'VERSION').read_text(encoding='utf-8').strip()
        if actual_version == '106.00.0':
            if len(status)==60 and all(code==0 for _,code in status) and len(v105_extra)==3 and all(code==0 for _,code in v105_extra):
                v106_extra=run_parallel_stages((
                    ('V106 AKTYWNE NOWE RAJDY / TCP / NAGRODY 1-6',
                     'validation/v10600_kompletny_audyt_jedna_paczka.py --szybko', 2400),
                    ('V106 HISTORYCZNE EQ NA KOPII Z PRAWDZIWEJ BAZY',
                     'validation/v10600_kopia_realnego_eq_audyt.py', 420),
                ), say, phase='V106', staging_v106=True)
            else:
                say('V106: historyczne bramki nie zaliczone; dodatkowe testy nie mogą dać PASS.')
        # v107: all 33 dedicated gameplay/SQLite regressions are mandatory,
        # in addition to 60 legacy tests and 3 v105 checks. Unlike the old
        # predeploy, a green historical suite alone cannot approve v107.
        v107_extra=[]
        if actual_version in ('107.00.0', '108.00.0', '109.00.0', '110.00.0', '111.00.0', '112.00.0'):
            if (len(status)==60 and all(code==0 for _,code in status)
                    and len(v105_extra)==3 and all(code==0 for _,code in v105_extra)):
                legacy_audit = ('validation/v11100_v107_functional_audit.py' if actual_version in ('111.00.0','112.00.0')
                                else 'validation/v11000_v107_functional_audit.py' if actual_version == '110.00.0'
                                else 'validation/v11100_v107_functional_audit.py')
                v107_extra=run_parallel_stages((
                    ('V107 33 REGRESJE MECHANIKI + AKTUALNA OCHRONA INSTALACJI',
                     legacy_audit, 2400),
                ), say, phase='V107')
            else:
                say('V107: stare bramki nie przeszly; dodatkowy audyt nie daje PASS.')
        say('\n' + '=' * 72)
        say('PODSUMOWANIE ETAPOW:')
        for title, ret in status:
            say(('PASS' if ret == 0 else 'FAIL') + ' - ' + title + ' (kod '+str(ret)+')')
        # Check the PLUS sub-suite was *actually executed*, not merely skipped.
        logfile.flush()
        plus_proof = 'PLUS CHECKS PASS' in LOG.read_text(encoding='utf-8',errors='replace')
        if len(status)==len(STAGES) and all(ret == 0 for _,ret in status):
            for title,ret in v105_extra:
                say(('PASS' if ret == 0 else 'FAIL') + ' - '+title+' (kod '+str(ret)+')')
        extra_proof = (len(v105_extra)==3 and all(ret==0 for _,ret in v105_extra))
        if not extra_proof: say('FAIL: Nie przeszly wszystkie trzy dodatkowe bramki v105')
        if actual_version == '106.00.0':
            for title,ret in v106_extra:
                say(('PASS' if ret==0 else 'FAIL')+' - '+title+' (kod '+str(ret)+')')
            if len(v106_extra)!=2:
                say('FAIL: Nie wykonano dwoch dodatkowych bramek v106.')
        v106_proof = (actual_version!='106.00.0' or
                      (len(v106_extra)==2 and all(ret==0 for _,ret in v106_extra)))
        if actual_version in ('107.00.0', '108.00.0', '109.00.0', '110.00.0', '111.00.0', '112.00.0'):
            for title,ret in v107_extra:
                say(('PASS' if ret==0 else 'FAIL')+' - '+title+' (kod '+str(ret)+')')
            if len(v107_extra)!=1:
                say('FAIL: Nie wykonano obowiazkowego audytu regresji v107.')
        v107_proof = v107_gate_proof(actual_version,v107_extra)
        # v108 executes its own mandatory suite on an isolated candidate and
        # the FULL REAL snapshot (already detached by predeploy_nowej_wersji).
        v108_extra = []
        if actual_version == '108.00.0':
            if (len(status) == 60 and all(code == 0 for _,code in status)
                    and extra_proof and v107_proof and plus_proof):
                v108_extra = run_parallel_stages((
                    ('V108 27+ TESTOW BEZ REGRESJI',
                     'validation/v10800_offline_suite.py', 2400),
                    ('V108 ZGODNOSC ISTNIEJACEGO EQ V107 / BEZ MIGRACJI',
                     'validation/v10800_v107_equipment_compat_gate.py', 1200),
                ), say, phase='V108', max_workers=1)
            else:
                say('FAIL: V108 nie uruchamia bramek przed zaliczeniem 60 + v105 + v107.')
            for title,ret in v108_extra:
                say(('PASS' if ret==0 else 'FAIL')+' - '+title+' (kod '+str(ret)+')')
        v108_additional_proof = (actual_version!='108.00.0' or
                                 (len(v108_extra)==2 and all(ret==0 for _,ret in v108_extra)))
        if not v108_additional_proof:
            say('FAIL: V108 zgodnosc danych v107 i osobne regresje nie zaliczone.')
        # v109 uses new release identity/activation checks and re-executes
        # all 32 version-neutral v108 regressions. The 3 historical checks
        # hardcoding 108.00.0 are replaced with version-specific v109 tests.
        v109_extra=[]
        if actual_version == '109.00.0':
            if (len(status)==60 and all(code==0 for _,code in status)
                    and plus_proof and extra_proof and v107_proof):
                v109_extra=run_parallel_stages((
                    ('V109 ROZWOJ SWIATA, PREZENTY, AKTYWACJA, REGRESJE V108',
                     'validation/v10900_release_suite.py', 2400),
                    ('V109 BEZ ZMIAN FIZYCZNEGO EQ V108 - KOPIA SQLITE',
                     'validation/v10800_v107_equipment_compat_gate.py', 1200),
                    ('V109 KONTA POSTACIE PORTFELE I PELNA KOPIA SQLITE 1 DO 1',
                     'validation/v10900_snapshot_preservation.py', 1200),
                ),say,phase='V109',max_workers=1)
            else:
                say('FAIL: bramki v109 nie ruszyły: 60, v105 lub v107 FAIL')
            for title,ret in v109_extra:
                say(('PASS' if ret==0 else 'FAIL')+' - '+title+' (kod '+str(ret)+')')
        v109_proof=(actual_version!='109.00.0' or
                    (len(v109_extra)==3 and all(ret==0 for _,ret in v109_extra)))
        if not v109_proof:
            say('FAIL: brak osobnego kompletu testów i migawki EQ v109')
        # v110: all 60 old stages + v105 + v107 are compulsory, not bypassed.
        # Run the full SIX-player authenticated TCP gate in its own isolated
        # stage; the historical five-player gate above remains unchanged.
        v110_extra=[]
        if actual_version == '110.00.0':
            if (len(status)==60 and all(code==0 for _,code in status)
                and plus_proof and extra_proof and v107_proof):
                v110_extra=run_parallel_stages((
                    ('V110 6 BRAMEK: MODULY, WYDARZENIA, ROLLBACK, ROZRUCH',
                     'validation/v11000_release_suite.py',2400),
                    ('V110 FIZYCZNE EQ I DANE GRACZY BEZ MIGRACJI',
                     'validation/v10800_v107_equipment_compat_gate.py',1200),
                    ('V110 MIGAWKA BAZY SQLITE, WIERNE ODTWORZENIE 1 DO 1',
                     'validation/v11000_snapshot_preservation.py',1200),
                    ('V110 SZESC PRAWDZIWYCH GRACZY TCP, PARTY, QUESTY, RESTART',
                     'validation/v11000_tcp_six_players.py',900),
                ),say,phase='V110',max_workers=1)
            else:
                say('FAIL: bramki v110 nie ruszyły: 60, v105 lub v107 FAIL')
            for title,ret in v110_extra:
                say(('PASS' if ret==0 else 'FAIL')+' - '+title+' (kod '+str(ret)+')')
        v110_proof=(actual_version!='110.00.0' or
                     (len(v110_extra)==4 and all(ret==0 for _,ret in v110_extra)))
        if not v110_proof:
            say('FAIL: brak osobnych bramek v110 i porównania danych SQLite')
        future_extra=[]
        if tuple(map(int,actual_version.split('.'))) > (112,0,0):
            # Future releases inherit v107 EQ safety, but the old 33-slot
            # launcher contains fixed v107-v112 version assumptions. Require
            # the current 60 PLUS, v105 checks, the read-only physical-EQ
            # verification, six live TCP players and version-neutral suite
            # instead. ALL of these must PASS; no old launcher is executed.
            if (len(status)==60 and all(code==0 for _,code in status)
                and plus_proof and extra_proof and universal_preflight is not None
                and universal_preflight[1] == 0):
                # All five post-60 checks were already executed together.
                # Read the *actual* individual results, never manufacture PASS.
                future_extra=[universal_preflight, *future_post60]
            else:
                say('FAIL: uniwersalne bramki nie ruszyly: 60 PLUS albo historyczne regresje FAIL')
            for title,ret in future_extra:
                say(('PASS' if ret==0 else 'FAIL')+' - '+title+' (kod '+str(ret)+')')
        future_proof=future_release_proof(actual_version,future_extra)
        if tuple(map(int,actual_version.split('.'))) > (112,0,0):
            # The full current physical-EQ gate is mandatory inheritance
            # evidence for v107 equipment; no old version-locked launcher.
            v107_proof = future_proof
        v111_extra=[]
        v112_extra=[]
        if actual_version == '112.00.0':
            if (len(status)==60 and all(code==0 for _,code in status)
                and plus_proof and extra_proof and v107_proof):
                v112_extra=run_parallel_stages((
                    ('V112 KOMPLETNY TEST OCHRONY I SWIATA',
                     'validation/v11200_release_suite.py',1200),
                    ('V112 FIZYCZNE EQ NA KOPII BAZY',
                     'validation/v10800_v107_equipment_compat_gate.py',1200),
                    ('V112 SZESC GRACZY TCP, QUESTY I RESTART',
                     'validation/v11000_tcp_six_players.py',900),
                ),say,phase='V112',max_workers=3)
            else:
                say('FAIL: bramki v112 nie ruszyly: 60, v105 lub v107 FAIL')
            for title,ret in v112_extra:
                say(('PASS' if ret==0 else 'FAIL')+' - '+title+' (kod '+str(ret)+')')
        else:
            v112_extra=[]
        if actual_version == '111.00.0':
            if (len(status)==60 and all(code==0 for _,code in status)
                and plus_proof and extra_proof and v107_proof):
                v111_extra=run_parallel_stages((
                    ('V111 WSZYSTKIE BRAMKI KALENDARZA I NAGROD',
                     'validation/v11100_release_suite.py',1200),
                    ('V111 ZACHOWANIE EQ NA KOPII BAZY',
                     'validation/v10800_v107_equipment_compat_gate.py',1200),
                    ('V111 SZESC GRACZY TCP, QUESTY I RESTART',
                     'validation/v11000_tcp_six_players.py',900),
                ),say,phase='V111',max_workers=1)
            else:
                say('FAIL: bramki v111 nie ruszyły: 60, v105 lub v107 FAIL')
            for title,ret in v111_extra:
                say(('PASS' if ret==0 else 'FAIL')+' - '+title+' (kod '+str(ret)+')')
        v111_proof=(actual_version!='111.00.0' or
                     (len(v111_extra)==3 and all(ret==0 for _,ret in v111_extra)))
        v112_proof=(actual_version!='112.00.0' or
                     (len(v112_extra)==3 and all(ret==0 for _,ret in v112_extra)))
        good = (len(status) == len(STAGES) and all(ret == 0 for _,ret in status)
                and plus_proof and extra_proof and v106_proof and v107_proof
                and v108_additional_proof and v109_proof and v110_proof and v111_proof and v112_proof and future_proof)
        if good and actual_version == '108.00.0':
            say('V108 RELEASE GATES PASS')
        if good and actual_version == '109.00.0':
            say('V109 RELEASE GATES PASS')
        if good and actual_version == '110.00.0':
            say('V110 RELEASE GATES PASS')
        if good and actual_version == '111.00.0':
            say('V111 RELEASE GATES PASS')
        if good and actual_version == '112.00.0':
            say('V112 RELEASE GATES PASS')
        if good and tuple(map(int,actual_version.split('.'))) > (112,0,0):
            say('SOULBOUND RELEASE GATES PASS')
        if not plus_proof: say('FAIL: Brak dowodu wykonania regresji PLUS')
        say('WYNIK KONCOWY: '+('PASS - WSZYSTKIE 60 ETAPOW PLUS' if good else
                                'FAIL - NIE WDRAZAJ, popraw bledy wskazane wyzej'))
        say(f'CZAS TESTOW BEZ PRZYGOTOWANIA ZIP: {time.monotonic()-overall_started:.1f} s')
        say('Log do przeslania: '+str(LOG))
        say('Koniec: '+dt.datetime.now().astimezone().isoformat(timespec='seconds'))
        return 0 if good else 1


if __name__ == '__main__':
    raise SystemExit(main())
