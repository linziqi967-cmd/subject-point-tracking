"""Serial pinned-input runtime comparison. No implicit candidate selection or tracking."""
import time
import shutil
from subject_point_tracking import core, localization_jobs as jobs

WOMAN = core.ROOT/'runs/imports/00000000000000000000000000000001/source.mp4'
APPLE = core.ROOT/'examples/inputs/apple.mp4'
CASES = [
    ('woman_cold', WOMAN, 'woman', 'slow', False, True),
    ('woman_warm', WOMAN, 'woman', 'slow', False, False),
    ('woman_cached', WOMAN, 'woman', 'slow', True, False),
    ('apple_cold', APPLE, 'the red apple', 'slow', False, True),
    ('apple_warm', APPLE, 'the red apple', 'slow', False, False),
    ('apple_cached', APPLE, 'the red apple', 'slow', True, False),
    ('woman_hybrid', WOMAN, 'woman', 'hybrid', False, False),
    ('apple_hybrid', APPLE, 'the red apple', 'hybrid', False, False),
    ('complex_slow', WOMAN, 'the woman on the left wearing a green jacket', 'slow', False, False),
    ('complex_hybrid', WOMAN, 'the woman on the left wearing a green jacket', 'hybrid', False, False),
]


def main():
    report={'status':'RUNNING','created_at':time.time(),'cases':[], 'visual_review':'PENDING', 'default_mode':'slow'}
    output=core.ROOT/'docs/locate-performance.json'
    if output.exists():
        archive=core.ROOT/'docs/locate-performance-history'
        archive.mkdir(exist_ok=True)
        shutil.copy2(output,archive/(str(time.time_ns())+'.json'))
    for name, video, phrase, mode, cache, cold in CASES:
        if name=='complex_hybrid' and report.get('hybrid_decision','').startswith('REJECTED'):
            report['skipped_cases']={name:'Required hybrid comparison gate already failed; no redundant GPU run.'}
            continue
        if cold:
            jobs.prepare_tracking()
        tick=time.monotonic()
        submitted=jobs.submit(str(video),0,phrase,phrase,generation_mode=mode,use_cache=cache)
        seconds=time.monotonic()-tick
        print(f'{name}: submitted {submitted["task_id"]} in {seconds:.3f}s',flush=True)
        last=None
        while True:
            state=jobs.status(submitted['task_id'])
            if state['stage']!=last:
                print(f'{name}: {state["stage"]} {state["elapsed_seconds"]:.1f}s',flush=True)
                last=state['stage']
            if state['status'] in jobs.TERMINAL:
                break
            time.sleep(1)
        task=core.read(jobs.task_path(submitted['task_id'])/'task.json')
        record=dict(name=name,submission_seconds=seconds,**state)
        record['source_fingerprint']=task.get('source_fingerprint')
        record['gpu_allocated_after_release']=task.get('gpu_allocated_after_release')
        report['cases'].append(record)
        if name=='apple_hybrid':
            indexed={c['name']:c for c in report['cases']}
            failed=False
            for sample in ('woman','apple'):
                baseline=indexed[sample+'_warm'];fast=indexed[sample+'_hybrid']
                failed |= (fast['status']!='completed' or len(fast.get('result',{}).get('candidates',[]))!=1 or
                           fast.get('timings',{}).get('inference_seconds',float('inf')) >
                           .8*baseline.get('timings',{}).get('inference_seconds',0))
            report['hybrid_decision']='REJECTED: speed or candidate-count gate failed' if failed else 'VISUAL_REVIEW_REQUIRED: do not automatically promote'
        core.atomic(output,report)
        print(f'{name}: {state["status"]} {state["elapsed_seconds"]:.3f}s {state.get("error") or ""}',flush=True)
    report.update(status='RUNTIME_MEASURED',finished_at=time.time())
    core.atomic(output,report)
    print(output,flush=True)


if __name__=='__main__':
    main()
