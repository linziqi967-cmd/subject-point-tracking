"""Bounded JPEG preparation and lossless result writing for the SAM worker."""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
import subprocess
import time
import hashlib
import io
import shutil

import numpy as np
from PIL import Image

PALETTE = ['#007AFF', '#FF9500', '#AF52DE', '#34C759', '#FF2D55', '#00A7A7', '#A2845E', '#5856D6']

def target_metadata(request, object_id):
    for target in request.get('targets', []):
        if target['object_id'] == object_id:
            return target
    return {'object_id': object_id, 'name': f'目标 {object_id}', 'color': PALETTE[(object_id - 1) % len(PALETTE)]}

@contextmanager
def rgb_frames(video, lo, hi, width, height, log, scale=None):
    filters = f'select=between(n\\,{lo}\\,{hi})'
    if scale:
        filters += f',scale={scale[0]}:{scale[1]}'
        width, height = scale
    command = ['ffmpeg', '-v', 'error', '-i', str(video), '-map', '0:v:0', '-vf', filters,
               '-frames:v', str(hi-lo+1), '-fps_mode', 'passthrough', '-f', 'rawvideo', '-pix_fmt', 'rgb24', 'pipe:1']
    with Path(log).open('w') as err, subprocess.Popen(command, stdout=subprocess.PIPE, stderr=err) as proc:
        def frames():
            for frame in range(lo, hi+1):
                data = proc.stdout.read(width*height*3)
                if len(data) != width*height*3:
                    raise ValueError(f'DECODE_FRAME_MISMATCH: {frame}; {log}')
                yield frame, np.frombuffer(data, np.uint8).reshape(height, width, 3)
            if proc.wait() != 0:
                raise RuntimeError(f'FFMPEG_DECODE_FAILED: {log}')
        try:
            yield frames()
        finally:
            proc.stdout.close()
            if proc.poll() is None:
                proc.kill()
            proc.wait()

def prepared_segments(path, manifest, segments, check_cancel):
    """One producer, at most two prepared segments ahead of the consumer."""
    def prepare(item):
        from .core import fingerprint, job_dir, read
        index, a, end = item
        started = time.monotonic()
        folder = path / 'segments' / f'{index:05d}'
        folder.mkdir(parents=True, exist_ok=True)
        cache = {}
        reuse = manifest.get('reuse')
        if reuse:
            parent = job_dir(reuse['parent_job_id'])
            old_cache = read(parent / 'manifest.json').get('input_cache', {})
            if all(str(frame) in old_cache for frame in range(a,end+1)):
                for frame in range(a,end+1):
                    check_cancel(path)
                    entry = old_cache[str(frame)]
                    source = (parent / entry['path']).resolve()
                    if not source.is_relative_to(parent.resolve()) or fingerprint(source) != entry['sha256']:
                        raise ValueError('REUSE_UNAVAILABLE: input cache integrity mismatch')
                    target = folder / f'{frame-a:08d}.jpg'
                    shutil.copy2(source,target)
                    cache[str(frame)] = {'path':str(target.relative_to(path)), 'sha256':entry['sha256']}
                return folder, time.monotonic()-started, cache, True
        with rgb_frames(manifest['request']['video'], a, end, manifest['source_width'],
                        manifest['source_height'], folder / 'decode.log') as frames:
            for frame, rgb in frames:
                check_cancel(path)
                buffer = io.BytesIO()
                Image.fromarray(rgb).save(buffer, format='JPEG', quality=100, subsampling=0)
                data = buffer.getvalue()
                target = folder / f'{frame-a:08d}.jpg'
                target.write_bytes(data)
                cache[str(frame)] = {'path':str(target.relative_to(path)), 'sha256':hashlib.sha256(data).hexdigest()}
        return folder, time.monotonic()-started, cache, False
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = deque()
        iterator = iter(segments)
        for _ in range(2):
            item = next(iterator, None)
            if item is not None:
                pending.append(pool.submit(prepare, item))
        while pending:
            yield pending.popleft().result()
            item = next(iterator, None)
            if item is not None:
                pending.append(pool.submit(prepare, item))

class MaskWriter:
    def __init__(self, debug=False):
        self.pool = ThreadPoolExecutor(max_workers=2)
        self.pending = deque()
        self.seconds = 0.0
        self.debug = debug

    def submit(self, filename, mask, logits):
        def write():
            started = time.monotonic()
            filename.parent.mkdir(parents=True, exist_ok=True)
            Image.fromarray(mask.astype(np.uint8)*255).save(filename, compress_level=1)
            if self.debug:
                np.savez_compressed(filename.with_suffix('.raw.npz'), logits=logits)
            return time.monotonic()-started
        # Two workers plus two waiting masks; never accumulate full-video logits.
        if len(self.pending) >= 4:
            self.seconds += self.pending.popleft().result()
        self.pending.append(self.pool.submit(write))

    def close(self):
        try:
            while self.pending:
                self.seconds += self.pending.popleft().result()
        finally:
            self.pool.shutdown(wait=True, cancel_futures=True)

def merge_revision(path, manifest):
    """Copy verified immutable masks outside the correction; never mutate the parent."""
    import json
    import shutil
    from .core import atomic, fingerprint, job_dir, read
    reuse = manifest.get('reuse')
    if not reuse:
        return
    parent = job_dir(reuse['parent_job_id'])
    for name, expected in [('manifest.json', reuse['parent_manifest_sha256']),
                           ('tracks.jsonl', reuse['parent_tracks_sha256'])]:
        if fingerprint(parent / name) != expected:
            raise ValueError('REUSE_UNAVAILABLE: parent changed; no full replay attempted')
    old = read(parent / 'manifest.json')
    lo, hi = reuse['range']
    ids = reuse['target_ids']
    records = [json.loads(line) for line in (path / 'tracks.jsonl').read_text(encoding='utf-8').splitlines()]
    for line in (parent / 'tracks.jsonl').read_text(encoding='utf-8').splitlines():
        rec = json.loads(line)
        if rec.get('object_id') in ids and lo <= rec['frame_index'] <= hi:
            continue
        name = rec.get('mask_path')
        if name:
            original = (parent / name).resolve()
            target = (path / name).resolve()
            if not original.is_relative_to(parent.resolve()) or not target.is_relative_to(path.resolve()):
                raise ValueError('UNSAFE_RESULT_PATH')
            if fingerprint(original) != reuse['mask_hashes'][name]:
                raise ValueError('REUSE_UNAVAILABLE: parent mask changed')
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(original, target)
        rec.update(job_id=manifest['job_id'], reused_from=reuse['parent_job_id'])
        records.append(rec)
    by_key = {(r['frame_index'],r.get('object_id')):r for r in records}
    for obj in ids:
        for edge, outside in [(lo,lo-1),(hi,hi+1)]:
            current, previous = by_key.get((edge,obj)), by_key.get((outside,obj))
            if current and previous and current.get('mask_path') and previous.get('mask_path'):
                a = np.array(Image.open(path/current['mask_path'])) > 0
                b = np.array(Image.open(path/previous['mask_path'])) > 0
                union = np.logical_or(a,b).sum()
                if union and np.logical_and(a,b).sum()/union < .8:
                    current.setdefault('quality_flags', []).append('CORRECTION_BOUNDARY_DISAGREEMENT_HEURISTIC')
    records.sort(key=lambda r:(r['frame_index'], r.get('object_id') or 0))
    (path / 'tracks.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in records), encoding='utf-8')
    manifest['processing_range'] = old['processing_range']
    manifest['detected_cut_frames'] = old['detected_cut_frames']
    manifest['request'] = reuse['original_request'] | {'correction_history': manifest['correction_history']}
    corrected_prompts = manifest['correction_history'][-1]['prompts']
    corrected_keys = {(p['object_id'], p['frame']) for p in corrected_prompts}
    manifest['request']['prompts'] = [p for p in manifest['request']['prompts']
                                    if (p['object_id'],p['frame']) not in corrected_keys] + corrected_prompts
    manifest['recomputed_range'] = [lo,hi]
    manifest['recomputed_target_ids'] = ids
    atomic(path / 'reuse-verification.json', {'parent_job_id': reuse['parent_job_id'],
           'retained_mask_count': sum('reused_from' in r for r in records), 'status':'HASH_VERIFIED'})
