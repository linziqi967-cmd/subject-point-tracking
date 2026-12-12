"""Isolated ONNX CPU service; pinned upstream inference and calibrated decoding."""
import hashlib
import json
import msvcrt
import os
from pathlib import Path
import sys
import time

root = Path(sys.argv[1]).resolve()
service = root / 'runs/relations-service'
service.mkdir(parents=True, exist_ok=True)
lock = (service / 'native-worker.lock').open('a+b')
lock.seek(0)
lock.write(b'0')
lock.flush()
lock.seek(0)
try:
    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
except OSError:
    sys.exit(0)


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def atomic(path, value):
    tmp = path.with_name(path.name + '.partial')
    tmp.write_text(json.dumps(value, ensure_ascii=False, allow_nan=False), encoding='utf-8')
    os.replace(tmp, path)


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


sys.path.insert(0, str(root / 'vendor/relateanything-06766fdf'))
import cv2
import numpy as np
from deploy.runtime import OnnxRelationHead
from deploy.postprocess import ThresholdConfig, decode

model_dir = root / 'models/relations-vits16plus'
cache = service / 'raw-cache'
cache.mkdir(exist_ok=True)
head = None
model_loads = 0
last_work = time.time()
model_ms = 0
binding = read(root / 'docs/relations-model-install.json')
# Verify pinned model artifacts once per warm service, not on every slider event.
for name, expected in binding['hashes'].items():
    if sha(model_dir / name) != expected:
        raise ValueError('RELATION_MODEL_FINGERPRINT_MISMATCH:' + name)
code_binding = {str(p.relative_to(root)): sha(p) for p in [Path(__file__),
    root / 'vendor/relateanything-06766fdf/deploy/runtime.py',
    root / 'vendor/relateanything-06766fdf/deploy/postprocess.py',
    root / 'vendor/relateanything-06766fdf/relsgg/scoring.py']}
try:
    while time.time() - last_work < 120:
        atomic(service / 'heartbeat.json', dict(pid=os.getpid(), model_load_count=model_loads, updated_at=time.time()))
        requests = sorted((service / 'tasks').glob('*/request.json'), key=lambda p: p.stat().st_mtime)
        handled = False
        for request_file in requests:
            folder = request_file.parent
            state = read(folder / 'status.json')
            if state['status'] != 'queued':
                continue
            handled = True
            last_work = time.time()
            started = time.perf_counter()
            state.update(status='running', stage='loading' if head is None else 'analysing')
            atomic(folder / 'status.json', state)
            try:
                req = read(request_file)
                if time.time() - state['created_at'] > 180:
                    raise ValueError('EXPIRED_RELATION_REQUEST')
                if sha(folder / 'frame.png') != req['frame_sha256'] or req['model_binding'] != binding['hashes']:
                    raise ValueError('RELATION_INPUT_FINGERPRINT_MISMATCH')
                if head is None:
                    loading = time.perf_counter()
                    head = OnnxRelationHead(str(model_dir / 'relateanything.onnx'),
                                            str(model_dir / 'predicate_bank.npz'), threads=4,
                                            providers=['CPUExecutionProvider'])
                    if not head.emits_logits:
                        raise ValueError('RAW_LOGIT_GRAPH_REQUIRED')
                    model_ms = (time.perf_counter() - loading) * 1000
                    model_loads += 1
                head.set_predicates(req['predicates'])
                raw_key = hashlib.sha256(json.dumps([req['frame_sha256'], [r['box'] for r in req['regions']],
                                                      req['predicates'], binding, code_binding], sort_keys=True).encode()).hexdigest()
                raw_file = cache / (raw_key + '.npz')
                receipt = cache / (raw_key + '.json')
                cached = raw_file.exists() and receipt.exists() and read(receipt)['sha256'] == sha(raw_file)
                infer_ms = 0
                boxes = np.array([r['box'] for r in req['regions']], dtype=np.float32)
                if cached:
                    with np.load(raw_file, allow_pickle=False) as saved:
                        raw = tuple(saved[f'a{i}'] for i in range(5))
                else:
                    image = cv2.imread(str(folder / 'frame.png'))
                    if image is None:
                        raise ValueError('UNREADABLE_RELATION_FRAME')
                    infer_start = time.perf_counter()
                    raw = head(image, boxes)
                    infer_ms = (time.perf_counter() - infer_start) * 1000
                    np.savez_compressed(raw_file, **{f'a{i}': v for i, v in enumerate(raw)})
                    atomic(receipt, dict(sha256=sha(raw_file)))
                raw_file.touch()
                cfg = ThresholdConfig(threshold=req['threshold'], topk=req['topk'], box_score_weight=False,
                                      calib_a=head.contract.calib_a, calib_b=head.contract.calib_b)
                decode_start = time.perf_counter()
                triplets = decode(*raw, head.predicates, cfg, boxes_xyxy=boxes,
                                  box_labels=[r['name'] for r in req['regions']])
                relations = []
                for item in triplets:
                    subject, obj = req['regions'][item.subject_idx], req['regions'][item.object_idx]
                    relations.append(dict(subject_id=subject['object_id'], subject_name=subject['name'],
                                          object_id=obj['object_id'], object_name=obj['name'],
                                          predicate=item.predicate, score=float(item.score)))
                result = dict(frame=req['frame'], relations=relations, regions=req['regions'],
                              predicates=req['predicates'], threshold=req['threshold'], cache_hit=cached,
                              model_load_count=model_loads, backend='ONNX CPU FP32', model_revision=binding['model_revision'],
                              timings=dict(inference_ms=round(infer_ms, 2), model_load_ms=round(model_ms, 2),
                                           decode_ms=round((time.perf_counter()-decode_start)*1000, 2),
                                           worker_ms=round((time.perf_counter()-started)*1000, 2)),
                              review_status='PENDING', source_frame_sha256=req['frame_sha256'],
                              limits='关系分数不代表追踪身份或蒙版质量；只分析当前参考帧。')
                atomic(folder / 'result.json', result)
                state.update(status='completed', finished_at=time.time())
                atomic(folder / 'status.json', state)
                (folder / 'frame.png').unlink(missing_ok=True)
                for path in sorted(cache.glob('*.npz'), key=lambda p: p.stat().st_mtime, reverse=True)[64:]:
                    path.unlink(missing_ok=True)
                    path.with_suffix('.json').unlink(missing_ok=True)
            except Exception as exc:
                state.update(status='failed', error=str(exc), finished_at=time.time())
                atomic(folder / 'status.json', state)
                (folder / 'frame.png').unlink(missing_ok=True)
        if not handled:
            time.sleep(.2)
finally:
    (service / 'heartbeat.json').unlink(missing_ok=True)
    msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
    lock.close()
