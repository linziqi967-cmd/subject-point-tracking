"""Async relation analysis. Windows ONNX worker is isolated from the ROCm runtime."""
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import time
import uuid

from . import core
from .interaction_cache import frame_cached
from .localization_jobs import file_lock

SERVICE = core.ROOT / 'runs/relations-service'
PRESETS = {
    'spatial': ['beside', 'in front of', 'behind', 'above', 'below', 'inside', 'on', 'to the left of', 'to the right of'],
    'interaction': ['holding', 'carrying', 'riding', 'wearing', 'using', 'looking at', 'sitting on', 'standing beside'],
}


def windows_path(path):
    text = str(path)
    match = re.match(r'^/mnt/([a-z])/(.*)', text)
    return match[1].upper() + ':/' + match[2] if match else text


def status(task_id):
    if not isinstance(task_id, str) or not re.fullmatch('[a-f0-9]{32}', task_id):
        raise ValueError('INVALID_RELATION_TASK')
    folder = SERVICE / 'tasks' / task_id
    result = core.read(folder / 'status.json')
    if result['status'] in {'queued', 'running'} and time.time() - result['created_at'] > 180:
        result.update(status='timed_out', error='关系分析超时，请重试。')
    if result['status'] == 'completed':
        result['result'] = core.read(folder / 'result.json')
    return result


def submit(video, frame, regions, predicates=None, threshold=0.4, topk=12):
    if not isinstance(regions, list) or not 2 <= len(regions) <= 32:
        raise ValueError('请在当前帧框选至少两个目标，最多 32 个。')
    image, info, frame_receipt = frame_cached(video, frame)
    cleaned, ids = [], set()
    for region in regions:
        object_id = region.get('object_id')
        box = region.get('box')
        if isinstance(object_id, bool) or not isinstance(object_id, int) or not 1 <= object_id <= 100000 or object_id in ids:
            raise ValueError('INVALID_RELATION_OBJECT_ID')
        if not isinstance(box, (list, tuple)) or len(box) != 4 or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in box):
            raise ValueError('INVALID_RELATION_BOX')
        x1, y1, x2, y2 = box
        if not (0 <= x1 < x2 <= info['source_width'] and 0 <= y1 < y2 <= info['source_height']):
            raise ValueError('RELATION_BOX_OUT_OF_BOUNDS')
        ids.add(object_id)
        cleaned.append(dict(object_id=object_id, box=list(box), name=str(region.get('name', f'目标 {object_id}'))[:80]))
    predicates = predicates or PRESETS['spatial'] + PRESETS['interaction']
    if not isinstance(predicates, list) or not 1 <= len(predicates) <= 64 or any(not isinstance(p, str) or not p.strip() or len(p) > 80 for p in predicates):
        raise ValueError('关系词需为 1–64 个英文短语。')
    if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) or not math.isfinite(threshold) or not 0 <= threshold <= 1:
        raise ValueError('INVALID_RELATION_THRESHOLD')
    if isinstance(topk, bool) or not isinstance(topk, int) or not 1 <= topk <= 64:
        raise ValueError('INVALID_RELATION_TOPK')
    model_info = core.read(core.ROOT / 'docs/relations-model-install.json')
    task_id = uuid.uuid4().hex
    with file_lock(SERVICE / 'submit.lock', blocking=True):
        task_dir = SERVICE / 'tasks' / task_id
        task_dir.mkdir(parents=True)
        # A lossless snapshot protects the request from LRU frame eviction.
        import shutil
        shutil.copyfile(image, task_dir / 'frame.png')
        request = dict(task_id=task_id, image=windows_path(task_dir / 'frame.png'),
                       frame=frame, frame_sha256=frame_receipt['frame_sha256'], regions=cleaned,
                       predicates=list(dict.fromkeys(p.strip() for p in predicates)), threshold=threshold, topk=topk,
                       source_video=str(core.local_path(video)), model_binding=model_info['hashes'])
        key = hashlib.sha256(json.dumps(request, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        core.atomic(task_dir / 'status.json', dict(task_id=task_id, status='queued', created_at=time.time(), request_key=key))
        core.atomic(task_dir / 'request.json', request)
        # Worker takes a native Windows exclusive lock. A stale heartbeat cannot create two model instances.
        heartbeat = SERVICE / 'heartbeat.json'
        if not heartbeat.exists() or time.time() - heartbeat.stat().st_mtime > 8:
            root = core.ROOT
            python = root / '.venv-relations/Scripts/python.exe'
            script = Path(__file__).resolve().parents[2] / 'scripts/relations_worker.py'
            flags = dict(creationflags=subprocess.CREATE_NO_WINDOW) if os.name == 'nt' else {}
            with (SERVICE / 'worker.log').open('ab') as log:
                subprocess.Popen([str(python), windows_path(script), windows_path(root)], stdin=subprocess.DEVNULL,
                                 stdout=log, stderr=log, **flags)
    return dict(task_id=task_id, status='queued', frame=frame)
