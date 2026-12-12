"""One local, warm localization worker; durable receipts and bounded supervision."""
from contextlib import contextmanager
import hashlib
import json
import multiprocessing
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import uuid

# Keep dynamic model code and library caches inside the existing isolated runtime even for direct CLI scripts.

import portalocker
import psutil

from .core import ROOT, atomic, fingerprint, local_path, read, require_model

os.environ.setdefault('HF_HOME', str(ROOT / '.cache/huggingface'))
os.environ.setdefault('HF_MODULES_CACHE', str(ROOT / '.cache/hf-modules'))
os.environ.setdefault('TORCH_HOME', str(ROOT / '.cache/torch'))

SERVICE = ROOT / 'runs/localization-service'
TERMINAL = {'completed', 'empty', 'failed', 'cancelled', 'timed_out'}
TIMEOUT = 300
IDLE = 60
PARAMETERS = dict(seed=0, generation_mode='slow', max_new_tokens=256, attention='sdpa', dtype='bfloat16')


@contextmanager
def file_lock(path, blocking=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a+b') as handle:
        try:
            portalocker.lock(handle, portalocker.LOCK_EX | (0 if blocking else portalocker.LOCK_NB))
        except portalocker.LockException as exc:
            raise RuntimeError('GPU_BUSY: 已有任务正在使用资源，请等待完成或取消定位。') from exc
        try:
            yield
        finally:
            portalocker.unlock(handle)


def task_path(task_id):
    if not isinstance(task_id, str) or not re.fullmatch('[0-9a-f]{32}', task_id):
        raise ValueError('INVALID_LOCALIZATION_ID')
    return ROOT / 'runs' / ('locate-' + task_id)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def source_stamp(source):
    s = source.stat()
    return [s.st_size, s.st_mtime_ns, s.st_ctime_ns, s.st_ino]


def backend_binding():
    cfg = require_model('locate')
    if cfg.get('remote_code_review') != 'REVIEWED_PINNED':
        raise ValueError('REMOTE_CODE_REVIEW_REQUIRED')
    review = ROOT / 'docs/remote-code-review.json'
    code = {name: fingerprint(Path(__file__).with_name(name))
            for name in ('localization_jobs.py', 'localize.py', 'core.py')}
    # Bind weight files by pinned revision plus local identity; full tensor hashing is not a per-click operation.
    weights = {p.name: source_stamp(p) for p in sorted((ROOT / cfg['weights']).glob('*.safetensors'))}
    return dict(config=cfg, code=code, review_sha256=fingerprint(review), weights=weights)


def owned_process(receipt):
    try:
        p = psutil.Process(receipt['pid'])
        if abs(p.create_time() - receipt['create_time']) > .01 or p.status() == psutil.STATUS_ZOMBIE:
            return None
        if 'subject_point_tracking.localization_jobs' not in p.cmdline():
            return None
        return p
    except (KeyError, psutil.Error):
        return None


def current_task():
    pointer = SERVICE / 'current.json'
    if pointer.exists():
        task = read(task_path(read(pointer)['task_id']) / 'task.json')
        if task['status'] not in TERMINAL:
            receipt = SERVICE / 'supervisor.json'
            if not receipt.exists() or not owned_process(read(receipt)):
                task.update(status='failed', error='SUPERVISOR_EXITED', finished_at=time.time())
                atomic(task_path(task['task_id']) / 'task.json', task)
        return task
    return None


def submit(video, frame, original_request, phrase, *, generation_mode='slow', use_cache=True):
    if isinstance(frame, bool) or not isinstance(frame, int) or frame < 0:
        raise ValueError('INVALID_REFERENCE_FRAME')
    if not isinstance(phrase, str) or not phrase.strip() or len(phrase) > 1000:
        raise ValueError('请填写不超过 1000 字符的英文目标描述。')
    if not isinstance(original_request, str) or len(original_request) > 2000:
        raise ValueError('INVALID_ORIGINAL_REQUEST')
    source = local_path(video)
    binding = backend_binding()
    parameters = dict(PARAMETERS, generation_mode=generation_mode)
    if generation_mode != 'slow':
        review = read(ROOT / 'docs/locate-decoding-review.json')
        if generation_mode not in review['approved_for_experiment'] or review['review_sha256'] != binding['review_sha256']:
            raise ValueError('DECODING_MODE_REVIEW_REQUIRED')
    request = dict(video=str(source), frame=frame, original_request=original_request, phrase=phrase.strip())
    stamp = source_stamp(source)
    key = digest([str(source), stamp, frame, phrase.strip(), binding, parameters])
    with file_lock(SERVICE / 'submit.lock', blocking=True):
        receipt = SERVICE / 'supervisor.json'
        if (SERVICE / 'stop.request').exists() and receipt.exists() and owned_process(read(receipt)):
            raise RuntimeError('LOCATE_SHUTDOWN_PENDING: 定位资源正在释放，请稍后重试。')
        old = current_task()
        if old and old['status'] not in TERMINAL:
            if old['request_key'] == key:
                # Preserve each user's wording even when computation is coalesced.
                atomic(task_path(old['task_id']) / ('submission-' + uuid.uuid4().hex + '.json'), request)
                return dict(task_id=old['task_id'], status=old['status'], reused=True)
            raise RuntimeError('LOCATE_BUSY: 已有定位正在执行，请等待或取消。')
        with file_lock(ROOT / 'runs/worker.lock'):
            pass
        assert_tracking_idle()
        task_id = uuid.uuid4().hex
        path = task_path(task_id)
        path.mkdir()
        atomic(path / 'request.json', request)
        atomic(path / 'task.json', dict(task_id=task_id, status='queued', stage='preparing',
               created_at=time.time(), request=request, source_stamp=stamp, request_key=key,
               binding=binding, parameters=parameters, use_cache=use_cache, timings={}, cache_hit=False, model_load_count=0))
        receipt = SERVICE / 'supervisor.json'
        if not receipt.exists() or not owned_process(read(receipt)):
            (SERVICE / 'stop.request').unlink(missing_ok=True)
            with (SERVICE / 'supervisor.log').open('ab') as log:
                proc = subprocess.Popen([sys.executable, '-m', 'subject_point_tracking.localization_jobs', 'serve'],
                                        cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                        start_new_session=True)
            atomic(receipt, dict(pid=proc.pid, create_time=psutil.Process(proc.pid).create_time()))
        atomic(SERVICE / 'current.json', {'task_id': task_id})
    return dict(task_id=task_id, status='queued', reused=False)


def status(task_id):
    path = task_path(task_id)
    with file_lock(SERVICE / 'submit.lock', blocking=True):
        current_task()  # Reconcile a crashed supervisor; never report an endless spinner.
        task = read(path / 'task.json')
    result = {k: task.get(k) for k in ('task_id', 'status', 'stage', 'error', 'timings', 'cache_hit', 'model_load_count')}
    result['elapsed_seconds'] = round(task.get('finished_at', time.time()) - task['created_at'], 3)
    if task['status'] in {'completed', 'empty'}:
        result['result'] = read(path / 'candidates.json')
    return result


def cancel(task_id):
    with file_lock(SERVICE / 'submit.lock', blocking=True):
        task = read(task_path(task_id) / 'task.json')
        if task['status'] not in TERMINAL:
            (task_path(task_id) / 'cancel.request').touch()
    return dict(task_id=task_id, status=task['status'] if task['status'] in TERMINAL else 'cancellation_requested')


def prepare_tracking():
    """Release idle tensor memory before tracking, without waiting under the mutex."""
    proc = None
    with file_lock(SERVICE / 'submit.lock', blocking=True):
        task = current_task()
        if task and task['status'] not in TERMINAL:
            raise RuntimeError('LOCATE_BUSY: 请先等待定位完成或取消定位，再开始追踪。')
        receipt = SERVICE / 'supervisor.json'
        if receipt.exists() and (proc := owned_process(read(receipt))):
            (SERVICE / 'stop.request').touch()
    if proc:
        try:
            proc.wait(timeout=5)
        except psutil.TimeoutExpired as exc:
            raise RuntimeError('LOCATE_SHUTDOWN_PENDING: 定位资源尚未释放，请稍后重试。') from exc
    with file_lock(ROOT / 'runs/worker.lock'):
        pass


def assert_tracking_idle():
    pointer = SERVICE / 'tracking.json'
    if pointer.exists():
        entry = read(pointer)
        try:
            p = psutil.Process(entry['pid'])
            if abs(p.create_time()-entry['create_time']) < .01 and p.status() != psutil.STATUS_ZOMBIE and \
                    '_worker' in p.cmdline() and entry['job_id'] in p.cmdline():
                raise RuntimeError('GPU_BUSY: 追踪任务尚未结束。')
        except psutil.Error:
            pass


def stop_child(child):
    if child is None:
        return
    if child.is_alive():
        try:
            descendants = psutil.Process(child.pid).children(recursive=True)
        except psutil.Error:
            descendants = []
        child.terminate()
        for p in descendants:
            try:
                p.terminate()
            except psutil.Error:
                pass
        child.join(2)
        if child.is_alive():
            child.kill()
        for p in descendants:
            try:
                p.wait(1)
            except psutil.TimeoutExpired:
                p.kill()
            except psutil.Error:
                pass
    child.join(2)


def engine(pipe):
    """Only this process imports tensors. The supervisor remains responsive during inference."""
    import threading
    parent = os.getppid()
    def guard_parent():
        while os.getppid() == parent:
            time.sleep(1)
        os._exit(1)
    threading.Thread(target=guard_parent, daemon=True).start()
    from .localize import Runtime
    runtime = Runtime()
    while True:
        task_id = pipe.recv()
        try:
            with file_lock(ROOT / 'runs/worker.lock'):
                runtime.run(task_id)
            pipe.send(None)
        except Exception as exc:
            import traceback
            traceback.print_exc()
            pipe.send(f'{type(exc).__name__}: {exc}')
            return  # A failed tensor state is never reused.


def supervise():
    context = multiprocessing.get_context('spawn')
    child = pipe = None
    idle_since = time.monotonic()
    try:
        with file_lock(SERVICE / 'service.lock'):
            while True:
                with file_lock(SERVICE / 'submit.lock', blocking=True):
                    if (SERVICE / 'stop.request').exists():
                        return
                    task = current_task()
                    if task and task['status'] == 'queued':
                        task.update(status='running', started_at=time.time())
                        atomic(task_path(task['task_id']) / 'task.json', task)
                    else:
                        task = None
                if task is None:
                    if child is not None and time.monotonic()-idle_since > IDLE:
                        stop_child(child)
                        child = None
                    time.sleep(.1)
                    continue
                path = task_path(task['task_id'])
                if child is None or not child.is_alive():
                    if pipe:
                        pipe.close()
                    pipe, other = context.Pipe()
                    child = context.Process(target=engine, args=(other,), daemon=True)
                    child.start()
                    other.close()
                pipe.send(task['task_id'])
                error = None
                terminal = 'completed'
                while True:
                    if (path / 'cancel.request').exists():
                        terminal, error = 'cancelled', 'USER_CANCELLED'
                        break
                    if time.time() - task['created_at'] >= TIMEOUT:
                        terminal, error = 'timed_out', 'LOCALIZATION_TIMEOUT_300S'
                        break
                    if pipe.poll(.1):
                        try:
                            error = pipe.recv()
                        except EOFError:
                            error = 'WORKER_EXITED'
                        terminal = 'failed' if error else 'completed'
                        break
                    if not child.is_alive():
                        terminal, error = 'failed', 'WORKER_EXITED'
                        break
                if error:
                    stop_child(child)
                    child = None
                with file_lock(SERVICE / 'submit.lock', blocking=True):
                    latest = read(path / 'task.json')
                    if error and latest.get('stage_started_at'):
                        name = latest['stage'] + '_seconds'
                        latest['timings'][name] = latest['timings'].get(name, 0) + time.time()-latest['stage_started_at']
                    if not error:
                        candidate = read(path / 'candidates.json')
                        terminal = 'completed' if candidate['candidates'] else 'empty'
                    latest.update(status=terminal, error=error, finished_at=time.time())
                    latest['timings']['total_seconds'] = latest['finished_at'] - latest['created_at']
                    atomic(path / 'task.json', latest)
                    if terminal == 'completed':
                        atomic(SERVICE / 'cache' / (latest['content_key'] + '.json'),
                               {'task_id': task['task_id'], 'result_sha256': fingerprint(path / 'candidates.json'),
                                'reference_sha256': fingerprint(path / 'reference.png')})
                idle_since = time.monotonic()
    finally:
        stop_child(child)


if __name__ == '__main__':
    if sys.argv[1:] != ['serve']:
        raise SystemExit('Internal entry point: serve')
    supervise()
