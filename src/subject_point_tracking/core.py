"""Local job contract and process lifecycle shared by CLI, UI and MCP."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import uuid

ROOT = Path(os.environ.get('SPT_ROOT', Path(__file__).resolve().parents[2])).resolve()
RUNS = ROOT / 'runs'
SCHEMA = 'subject-point-tracking/v1'
TERMINAL = {'completed', 'failed', 'cancelled', 'interrupted'}

def atomic(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')
    os.replace(temp, path)

def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))

def fingerprint(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()

def local_path(value):
    value = str(value).strip().strip('"')
    if re.match(r'^[a-zA-Z]:[\\/]', str(value)) and os.name != 'nt':
        value = '/mnt/' + value[0].lower() + '/' + value[3:].replace('\\', '/')
    p = Path(value).expanduser().resolve()
    if p.is_dir():
        raise ValueError('DIRECTORY_NOT_VIDEO: 这是文件夹，请点击“选择视频”选中具体视频文件，或填写包含文件名和扩展名的完整路径。')
    if not p.is_file():
        raise ValueError(f'INVALID_PATH: local file does not exist: {p}')
    return p

def job_dir(job_id):
    if not re.fullmatch(r'[0-9a-f]{32}', job_id):
        raise ValueError('INVALID_JOB_ID')
    path = RUNS / job_id
    if not (path / 'manifest.json').is_file():
        raise ValueError('JOB_NOT_FOUND')
    return path

def model_config():
    return read(ROOT / 'configs/models.json')

def models():
    result = model_config()
    for name, info in result.items():
        if name in {'bytetrack', 'botsort'}:
            continue
        info['weights_present'] = (ROOT / info['weights']).is_file() if name != 'locate' else (ROOT / info['weights'] / 'model.safetensors.index.json').is_file()
        info['status'] = ('BLOCKED_LICENSE' if not info.get('enabled', False) else
                          info.get('validation_status', 'INSTALLED_UNTESTED') if info['weights_present'] else 'MISSING_WEIGHTS')
    return result

def require_model(name):
    info = models()[name]
    if not info.get('enabled'):
        raise ValueError(f'BLOCKED_LICENSE: {name}; see THIRD_PARTY_NOTICES.md')
    if not info['weights_present']:
        raise ValueError(f'MISSING_WEIGHTS: {name}; run spt models --download {name}')
    return info

def probe(path):
    result = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_streams',
                             '-show_frames', '-show_entries',
                             'stream=width,height,avg_frame_rate,duration:stream_tags=rotate:stream_side_data=rotation:frame=best_effort_timestamp_time',
                             '-of', 'json', str(path)], capture_output=True, text=True, check=True)
    data = json.loads(result.stdout)
    if not data.get('streams') or not data.get('frames'):
        raise ValueError('NO_VIDEO_FRAMES')
    stream = data['streams'][0]
    stamps = [float(f['best_effort_timestamp_time']) for f in data['frames']]
    if any(b <= a for a, b in zip(stamps, stamps[1:])):
        raise ValueError('UNSUPPORTED_NON_MONOTONIC_TIMESTAMPS')
    rotation = int(stream.get('tags', {}).get('rotate', 0))
    for item in stream.get('side_data_list', []):
        rotation = int(item.get('rotation', rotation))
    w, h = stream['width'], stream['height']
    if rotation % 180:
        w, h = h, w
    return {'source_width': w, 'source_height': h, 'encoded_width': stream['width'],
            'encoded_height': stream['height'], 'rotation': rotation, 'timestamps': stamps,
            'frame_count': len(stamps), 'avg_frame_rate': stream['avg_frame_rate']}

def validate_request(request):
    from .schema import Request
    return Request.model_validate(request).model_dump(exclude_none=True)

def start(request, *, reuse=None):
    # Reuse the existing worker lock and serialize startup with localization submissions.
    from . import localization_jobs as jobs
    validate_request(request)
    jobs.prepare_tracking()
    with jobs.file_lock(jobs.SERVICE / 'submit.lock', blocking=True):
        active = jobs.current_task()
        if active and active['status'] not in jobs.TERMINAL:
            raise RuntimeError('LOCATE_BUSY: 请先等待或取消定位。')
        jobs.assert_tracking_idle()
        with jobs.file_lock(ROOT / 'runs/worker.lock'):
            result = _start(request, reuse=reuse)
            import psutil
            pid = read(job_dir(result['job_id']) / 'process.json')['pid']
            atomic(jobs.SERVICE / 'tracking.json', dict(job_id=result['job_id'], pid=pid,
                                                       create_time=psutil.Process(pid).create_time()))
        return result


def _start(request, *, reuse=None):
    legacy_forward = 'direction' not in request
    req = validate_request(request)
    req['video'] = str(local_path(req['video']))
    if req.get('localization_id'):
        from .localization_jobs import task_path
        localization = task_path(req['localization_id'])
        candidate = read(localization / 'candidates.json')
        if (localization / 'task.json').exists() and read(localization / 'task.json')['status'] != 'completed':
            raise ValueError('LOCALIZATION_NOT_COMPLETED')
        if local_path(candidate['source_video']) != local_path(req['video']) or fingerprint(req['video']) != candidate['source_fingerprint']:
            raise ValueError('SOURCE_CHANGED_SINCE_LOCALIZATION')
    if req['backend'] == 'sam2' and legacy_forward and not any(p['frame'] == req['start_frame'] for p in req['prompts']):
        raise ValueError('INITIAL_PROMPT_REQUIRED: 请在处理起始帧标注主体；追踪全片请在第 1 帧框选。')
    require_model('cotracker_' + req['mode'] if req['backend'] == 'cotracker' else 'sam2')
    if req.get('language'):
        raise ValueError('CANDIDATE_CONFIRMATION_REQUIRED: call locate, then explicitly select a candidate')
    job_id = uuid.uuid4().hex
    path = RUNS / job_id
    path.mkdir(parents=True)
    atomic(path / 'manifest.json', {'schema_version': SCHEMA, 'job_id': job_id, 'status': 'queued',
                                  'request': req, 'progress': 0, 'created_at': time.time(),
                                  'correction_history': req.get('correction_history', []), 'reuse': reuse, 'outputs': []})
    with (path / 'run.log').open('a') as log:
        proc = subprocess.Popen([sys.executable, '-m', 'subject_point_tracking.cli', '_worker', job_id],
                                cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                start_new_session=True)
    atomic(path / 'process.json', {'pid': proc.pid, 'started': time.time()})
    return {'job_id': job_id, 'status': 'queued', 'result_path': str(path)}

def status(job_id):
    path = job_dir(job_id)
    result = read(path / 'manifest.json')
    if result['status'] not in TERMINAL and (path / 'process.json').exists():
        import psutil
        pid = read(path / 'process.json')['pid']
        if not psutil.pid_exists(pid) or psutil.Process(pid).status() == psutil.STATUS_ZOMBIE:
            result.update(status='interrupted', error='WORKER_EXITED: replay into a new job with resume')
    return result

def cancel(job_id):
    path = job_dir(job_id)
    current = status(job_id)
    if current['status'] in TERMINAL:
        return {'job_id': job_id, 'status': current['status']}
    (path / 'cancel.request').touch()
    return {'job_id': job_id, 'status': 'cancellation_requested',
            'detail': 'Stops at next decode/frame/model-window boundary; retains completed files.'}

def correct(job_id, prompts, target_ids=None, start_frame=None, end_frame=None):
    old = status(job_id)
    if old['status'] not in TERMINAL:
        raise ValueError('JOB_ACTIVE: cancel and wait before creating a corrected revision')
    if fingerprint(local_path(old['request']['video'])) != old.get('source_fingerprint'):
        raise ValueError('SOURCE_CHANGED')
    req = old['request'].copy()
    if req['backend'] != 'sam2':
        raise ValueError('POINT_CORRECTION: create a new point job with corrected queries; mask prompts do not correct point tracks')
    if target_ids is not None or start_frame is not None or end_frame is not None:
        from .schema import Prompt
        prompts = [Prompt.model_validate(p).model_dump(exclude_none=True) for p in prompts]
        if old['status'] != 'completed' or not prompts:
            raise ValueError('REUSE_UNAVAILABLE: completed result and correction prompts required; no full replay was started')
        cfg = require_model('sam2')
        if any(cfg.get(k) != old.get('backend', {}).get(k) for k in ('code_revision','weight_revision','weights')):
            raise ValueError('REUSE_UNAVAILABLE: model configuration differs from parent')
        ids = sorted(set(target_ids or [p['object_id'] for p in prompts]))
        seed = min(p['frame'] for p in prompts)
        lo = seed if start_frame is None else int(start_frame)
        hi = (next((c-1 for c in old.get('detected_cut_frames', []) if c > seed), old['processing_range'][1])
              if end_frame is None else int(end_frame))
        if not old['processing_range'][0] <= lo <= seed <= hi <= old['processing_range'][1]:
            raise ValueError('CORRECTION_RANGE_OUT_OF_BOUNDS')
        if any(p['object_id'] not in ids or not lo <= p['frame'] <= hi for p in prompts):
            raise ValueError('CORRECTION_PROMPT_TARGET_OR_RANGE_MISMATCH')
        if set(ids) != {p['object_id'] for p in prompts}:
            raise ValueError('EACH_CORRECTED_TARGET_NEEDS_PROMPT')
        parent = job_dir(job_id)
        records = [json.loads(line) for line in (parent / 'tracks.jsonl').read_text(encoding='utf-8').splitlines()]
        known = {r.get('object_id') for r in records}
        if not set(ids) <= known:
            raise ValueError('UNKNOWN_CORRECTION_TARGET')
        hashes = {}
        for rec in records:
            name = rec.get('mask_path')
            if name:
                artifact = (parent / name).resolve()
                if not artifact.is_relative_to(parent.resolve()) or not artifact.is_file():
                    raise ValueError('REUSE_UNAVAILABLE: incomplete parent masks')
                hashes[name] = fingerprint(artifact)
        reuse = {'parent_job_id': job_id, 'target_ids': ids, 'range': [lo, hi],
                 'source_fingerprint': old['source_fingerprint'],
                 'parent_manifest_sha256': fingerprint(parent / 'manifest.json'),
                 'parent_tracks_sha256': fingerprint(parent / 'tracks.jsonl'), 'mask_hashes': hashes,
                 'original_request': req.copy()}
        req.update(start_frame=lo, end_frame=hi, prompts=prompts, direction='both')
        req['correction_history'] = old.get('correction_history', []) + [
            {'parent_job_id': job_id, 'prompts': prompts, 'target_ids': ids, 'range': [lo,hi],
             'time': time.time(), 'method': 'partial_recompute'}]
        return start(req, reuse=reuse)
    req['prompts'] = req.get('prompts', []) + prompts
    req['correction_history'] = old.get('correction_history', []) + [
        {'parent_job_id': job_id, 'prompts': prompts, 'time': time.time(), 'method': 'replay_from_source'}]
    return start(req)

def resume(job_id):
    old = status(job_id)
    if old['status'] not in TERMINAL:
        raise ValueError('JOB_ACTIVE')
    if old.get('source_fingerprint') and fingerprint(local_path(old['request']['video'])) != old['source_fingerprint']:
        raise ValueError('SOURCE_CHANGED')
    req = old['request'].copy()
    req['correction_history'] = old.get('correction_history', []) + [
        {'parent_job_id': job_id, 'method': 'full_deterministic_replay', 'time': time.time()}]
    return start(req)

def export(job_id):
    path = job_dir(job_id)
    files = [str(p.relative_to(path)) for p in path.rglob('*') if p.is_file() and not p.name.endswith('.tmp')]
    return {'job_id': job_id, 'status': status(job_id)['status'], 'result_path': str(path),
            'file_count': len(files), 'manifest': str(path / 'manifest.json'),
            'preview': str(path / 'preview.mp4') if (path / 'preview.mp4').exists() else None,
            'detail': 'Lossless raw masks and/or CSV/NPZ already exported by the worker; see manifest.'}

def doctor(tensor_test=False):
    import platform
    result = {'python': sys.version, 'platform': platform.platform(), 'root': str(ROOT),
              'ffmpeg': shutil.which('ffmpeg'), 'ffprobe': shutil.which('ffprobe'), 'models': models()}
    if tensor_test:
        import torch
        result['torch'] = torch.__version__
        result['hip'] = torch.version.hip
        result['cuda_runtime'] = torch.version.cuda
        result['gpu_available'] = torch.cuda.is_available()
        if torch.cuda.is_available():
            device = torch.cuda.get_device_properties(0)
            x = torch.arange(9, device='cuda', dtype=torch.float32).reshape(3, 3)
            result['tensor_result'] = float((x @ x).sum().cpu())
            result['gpu'] = device.name
            result['vram_bytes'] = device.total_memory
        else:
            result['tensor_result_cpu'] = float((torch.ones(3, 3) @ torch.ones(3, 3)).sum())
        atomic(ROOT / 'docs/doctor.json', result)
    return result
