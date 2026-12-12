"""Real local smoke tests, retaining all evidence and distinct failure states."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import tempfile

root = Path(__file__).resolve().parents[1]
os.environ.update(SPT_ROOT=str(root), HF_HOME=str(root / '.cache/huggingface'),
                  HF_MODULES_CACHE=str(root / '.cache/hf-modules'), TORCH_HOME=str(root / '.cache/torch'))
from subject_point_tracking import core  # noqa: E402 - configure isolated caches before import

evidence = {'validation_date': '2026-09-07', 'long_real_60_second': 'NOT_TESTED_NO_AUTHORIZED_LONG_SAMPLE',
            'visual_review': 'PENDING', 'tests': {}}
def save():
    core.atomic(root / 'docs/validation.json', evidence)

def command(name, args, timeout=240):
    started = time.monotonic()
    try:
        r = subprocess.run(args, cwd=tempfile.gettempdir(), capture_output=True, text=True, timeout=timeout, env=os.environ)
        (root / 'docs' / (name + '.log')).write_text(r.stdout + '\n' + r.stderr)
        out = {'returncode': r.returncode, 'elapsed_seconds': time.monotonic() - started}
        try:
            out['result'] = json.loads(r.stdout)
        except ValueError:
            out['summary'] = r.stdout[-2000:]
        if r.returncode:
            out['error'] = r.stderr[-2000:]
    except subprocess.TimeoutExpired:
        out = {'status': 'TIMEOUT', 'elapsed_seconds': timeout}
    evidence['tests'][name] = out
    save()
    print(name, json.dumps(out)[:1200], flush=True)
    return out

def wait_job(name, request):
    result = core.start(request)
    job_id = result['job_id']
    deadline = time.monotonic() + 360
    while time.monotonic() < deadline:
        state = core.status(job_id)
        if state['status'] in core.TERMINAL:
            break
        time.sleep(2)
    else:
        core.cancel(job_id)
        state = core.status(job_id)
    evidence['tests'][name] = {k: state.get(k) for k in ['job_id', 'status', 'error', 'elapsed_seconds', 'device_name',
                                                        'peak_gpu_allocated_bytes', 'peak_process_rss_kib', 'processing_range']}
    save()
    print(name, json.dumps(evidence['tests'][name]), flush=True)
    return state

doctor = command('doctor', [sys.executable, '-m', 'subject_point_tracking.cli', 'doctor', '--tensor-test'])
command('contract_mcp', [sys.executable, str(root / 'tests/check_contract.py')])
sam = core.read(root / 'examples/sam-request.json')
if os.name == 'nt':
    sam.update(device='cpu', allow_cpu=True, end_frame=7)
sam_result = wait_job('sam2_manual', sam)
if sam_result['status'] == 'completed':
    corrected = core.correct(sam_result['job_id'], [{'object_id': 1, 'frame': 4, 'box': [325, 140, 630, 450]}])
    while core.status(corrected['job_id'])['status'] not in core.TERMINAL:
        time.sleep(2)
    result = core.status(corrected['job_id'])
    old = core.job_dir(sam_result['job_id']) / 'masks/1/00000004.png'
    new = core.job_dir(corrected['job_id']) / 'masks/1/00000004.png'
    evidence['tests']['sam_correction'] = {'job_id': corrected['job_id'], 'status': result['status'],
        'old_preserved': old.exists(), 'mask_changed': new.exists() and core.fingerprint(old) != core.fingerprint(new)}
    save()
points = core.read(root / 'examples/points-request.json')
if os.name == 'nt':
    points.update(device='cpu', allow_cpu=True, end_frame=15, max_side=384)
wait_job('cotracker_offline', points)
points['mode'] = 'online'
wait_job('cotracker_online', points)
cancelled = core.start(sam)
core.cancel(cancelled['job_id'])
for _ in range(30):
    result = core.status(cancelled['job_id'])
    if result['status'] in core.TERMINAL:
        break
    time.sleep(1)
evidence['tests']['cancellation'] = {'job_id': cancelled['job_id'], 'status': result['status']}
save()
if os.name != 'nt':
    command('locate', [sys.executable, '-m', 'subject_point_tracking.cli', 'locate', '--video', str(root / 'examples/inputs/apple.mp4'),
                      '--frame', '0', '--request', '追踪红苹果', '--phrase', 'the red apple'], timeout=300)
else:
    evidence['tests']['locate'] = {'status': 'BLOCKED_GPU_RUNTIME', 'detail': 'WSL service E_UNEXPECTED; native worker only has CPU PyTorch. No CPU substitute is presented as GPU validation.'}
    save()
print('Finished, inspect candidates and output images before any selection or visual claims.', flush=True)
