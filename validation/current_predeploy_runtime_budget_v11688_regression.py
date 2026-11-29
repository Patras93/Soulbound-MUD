# -*- coding: utf-8 -*-
"""Late full-runtime gates: bounded concurrency, real deadlines, fail closed."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import subprocess
import threading
import time


def run():
    import testuj_soulbound_windows as runner
    from validation import predeploy_ultimate60_v2329 as historical
    checks = 0
    def ck(condition, label):
        nonlocal checks
        assert condition, label
        checks += 1
    titles = runner.LATE_RUNTIME_GATE_TITLES
    ck(len(runner.STAGES) == 60 and len(titles) == 4, 'all historical stages retained')
    ck(runner.MAX_PARALLEL_WORKERS == 8 and runner.LATE_RUNTIME_GATE_CONCURRENCY == 2, 'independent resource limits')
    for number in (54, 55, 57):
        title, script, outer = runner.STAGES[number-1]
        inner = historical.FULL_RUNTIME_REGRESSION_TIMEOUTS[number]
        ck(title in titles and outer == 330 and inner == 300 and outer > inner, 'aligned finite timeout')
    ck(runner.STAGES[59][0] in titles and runner.STAGES[59][2] == 360, 'full PLUS finite limit')
    with TemporaryDirectory(prefix='sb-runtime-budget-') as td:
        root = Path(td)/'source'; root.mkdir()
        (root/'VERSION').write_text('116.00.88\n')
        cases = tuple((title, f'heavy{i}.py', 330) for i,title in enumerate(sorted(titles))) + tuple((f'SHORT {i}',f'short{i}.py',120) for i in range(4))
        for _, script, _ in cases:
            (root/script).touch()
        lock = threading.Lock(); two = threading.Event(); short = threading.Event()
        active = 0; maximum = 0; seen = []; dbs = []
        def fake(script, env, deadline, say, *, root, stop_event):
            nonlocal active, maximum
            heavy = script.startswith('heavy')
            with lock:
                seen.append(script); dbs.append(env['SOULBOUND_DB'])
                if heavy:
                    active += 1; maximum = max(maximum, active)
                    if active == 2: two.set()
                else:
                    short.set()
            if heavy:
                assert two.wait(3) and short.wait(3), 'short stages must run alongside the heavy pair'
                time.sleep(.025)
                with lock: active -= 1
            return 0
        def env(td): return {'SOULBOUND_DB': str(Path(td)/'audit.sqlite')}
        with patch.object(runner,'ROOT',root), patch.object(runner,'stage_env',side_effect=env), patch.object(runner,'run_stage',side_effect=fake):
            outcome = runner.run_parallel_stages(cases,lambda _:None,phase='CURRENT',max_workers=8)
        ck(all(code == 0 for _,code in outcome), 'all eight gates pass')
        ck(maximum == 2 and short.is_set(), 'heavy cap does not block unrelated short gates')
        ck(sorted(seen) == sorted(s for _,s,_ in cases) and len(dbs)==len(set(dbs))==8, 'exactly once and private DBs')
        # Fail after the second heavy process has started; the two waiting
        # gates must not launch. No retry, synthetic success, or skipped PASS.
        first_pair = threading.Barrier(2,timeout=3); started=[]
        def fail(script, env, deadline, say, *, root, stop_event):
            with lock:
                started.append(script)
                first = len(started) == 1
            first_pair.wait()
            if first: return 124
            assert stop_event.wait(3), 'running sibling receives abort'
            return 125
        with patch.object(runner,'ROOT',root), patch.object(runner,'stage_env',side_effect=env), patch.object(runner,'run_stage',side_effect=fail):
            outcome = runner.run_parallel_stages(cases[:4],lambda _:None,phase='CURRENT',max_workers=4)
        ck(len(started)==2, 'waiting gates never launch after failure')
        ck(sorted(code for _,code in outcome)==[124,125,125,125] and outcome[int(started[0][5])][1]==124, 'timeout and abort remain failures')
    # The actual child wrapper must still require success and nonempty output.
    for code, output, accepted in ((0,'50 checks PASS',True),(1,'failure',False),(0,'',False)):
        with patch.object(historical.subprocess,'run',return_value=subprocess.CompletedProcess([],code,output,'')) as child, redirect_stdout(StringIO()):
            success=True
            try: historical.regression(54)
            except AssertionError: success=False
        ck(success==accepted and child.call_args.kwargs['timeout']==300, 'real exit/output checks retained')
    stream=StringIO()
    timeout=subprocess.TimeoutExpired(['python'],300,output=b'bootstrap reached',stderr=b'last phase')
    with patch.object(historical.subprocess,'run',side_effect=timeout),redirect_stdout(stream):
        failed=False
        try: historical.regression(54)
        except AssertionError as exc: failed='300 s' in str(exc)
    ck(failed,'inner timeout is a hard failure')
    ck('bootstrap reached' in stream.getvalue() and 'last phase' in stream.getvalue(),'partial diagnostic output preserved')
    ck(historical.REGRESSIONS[54][1]=='validation.v2010_unlocked_portals', 'original portal suite unchanged')
    ck(historical.REGRESSIONS[55][1]=='validation.v1406_orders_regression' and historical.REGRESSIONS[57][1]=='validation.v1289_class_quest_cadence', 'other full-runtime assertions unchanged')
    print(f'PREDEPLOY RUNTIME BUDGET v11688: {checks}/{checks} PASS',flush=True)
    return checks

if __name__=='__main__':run()
