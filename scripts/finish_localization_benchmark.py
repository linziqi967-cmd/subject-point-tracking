"""Stop redundant hybrid testing after a failed gate; preserve the in-flight slow case."""
import time
import psutil
from subject_point_tracking import core, localization_jobs as j

output=core.ROOT/'docs/locate-performance.json'
report=core.read(output)
hybrid={c['name']:c for c in report['cases'] if c['name'].endswith('_hybrid')}
assert 'woman_hybrid' in hybrid and 'apple_hybrid' in hybrid
assert len(hybrid['woman_hybrid']['result']['candidates'])>1
pointer=j.read(j.SERVICE/'current.json')['task_id']
task=core.read(j.task_path(pointer)/'task.json')
assert task['parameters']['generation_mode']=='slow' and task['request']['phrase']=='the woman on the left wearing a green jacket'
expected=str(core.ROOT/'scripts/benchmark_localization.py')
owners=[p for p in psutil.process_iter(['cmdline','status']) if expected in (p.info['cmdline'] or []) and p.info['status']!=psutil.STATUS_ZOMBIE]
assert len(owners)==1
owners[0].terminate(); owners[0].wait(5)
last=None
while True:
    state=j.status(pointer)
    if state['stage']!=last:
        print(state['stage'],state['elapsed_seconds'],flush=True);last=state['stage']
    if state['status'] in j.TERMINAL:break
    time.sleep(1)
entry=dict(name='complex_slow',submission_seconds=None,**state)
report['cases'].append(entry)
report.update(status='RUNTIME_MEASURED',finished_at=time.time(),default_mode='slow',
              hybrid_decision='REJECTED: slower on both inputs; woman includes wrong people and full-frame boxes; apple repeats boxes',
              skipped_cases={'complex_hybrid':'Both required hybrid gates already failed; skipped redundant GPU computation.'})
core.atomic(output,report)
print('Benchmark finished; hybrid rejected, default slow retained.',flush=True)
