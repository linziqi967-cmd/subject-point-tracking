"""Bounded, lossless UI frame reuse and indexed review of immutable job records."""
from collections import OrderedDict
import hashlib
import json
from pathlib import Path
import subprocess
import threading
import time

from . import core

LOCK = threading.RLock()
PROBES = OrderedDict()
INDICES = OrderedDict()
MAX_FRAMES = 96
MAX_BYTES = 512 * 1024**2


def stamp(path):
    stat = path.stat()
    return [stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_ino]


def probe_cached(path):
    path = core.local_path(str(path))
    identity = (str(path), tuple(stamp(path)))
    with LOCK:
        if identity not in PROBES:
            info = core.probe(path)
            if tuple(stamp(path)) != identity[1]:
                raise ValueError('SOURCE_CHANGED_DURING_PROBE')
            PROBES[identity] = (info, core.fingerprint(path))
            while len(PROBES) > 8:
                PROBES.popitem(last=False)
        PROBES.move_to_end(identity)
        return PROBES[identity]


def frame_cached(video, frame):
    started = time.perf_counter()
    source = core.local_path(video)
    if isinstance(frame, bool) or not isinstance(frame, int):
        raise ValueError('INVALID_REFERENCE_FRAME')
    with LOCK:
        info, source_hash = probe_cached(source)
        if not 0 <= frame < info['frame_count']:
            raise ValueError('FRAME_OUT_OF_BOUNDS')
        identity = stamp(source)
        key = hashlib.sha256(json.dumps(['lossless-ui-v1', source_hash, frame, info['rotation']]).encode()).hexdigest()
        folder = core.ROOT / 'runs/ui-cache'
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / (key + '.png')
        receipt = folder / (key + '.json')
        cached = target.exists() and receipt.exists()
        if cached:
            cached = core.read(receipt).get('sha256') == core.fingerprint(target)
        if not cached:
            temporary = folder / (key + '.partial.png')
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(source), '-vf', f'select=eq(n\\,{frame})',
                            '-frames:v', '1', str(temporary)], check=True, timeout=90)
            if stamp(source) != identity:
                temporary.unlink(missing_ok=True)
                raise ValueError('SOURCE_CHANGED_DURING_DECODE')
            temporary.replace(target)
            core.atomic(receipt, dict(sha256=core.fingerprint(target), source_sha256=source_hash, frame=frame))
        target.touch()
        files = sorted(folder.glob('*.png'), key=lambda p: p.stat().st_mtime_ns, reverse=True)
        used = 0
        for index, path in enumerate(files):
            used += path.stat().st_size
            if path != target and (index >= MAX_FRAMES or used > MAX_BYTES):
                path.unlink(missing_ok=True)
                path.with_suffix('.json').unlink(missing_ok=True)
        return target, info, dict(cache_hit=cached, frame_sha256=core.fingerprint(target),
                                 elapsed_ms=round((time.perf_counter() - started) * 1000, 2))


def review_rows(folder, frame):
    """Store byte offsets only; do not materialize every mask record in memory."""
    tracks = folder / 'tracks.jsonl'
    identity = (str(tracks), tuple(stamp(tracks)))
    with LOCK:
        if identity not in INDICES:
            offsets = {}
            with tracks.open('rb') as stream:
                while True:
                    offset = stream.tell()
                    line = stream.readline()
                    if not line:
                        break
                    item = json.loads(line)
                    offsets.setdefault(item['frame_index'], []).append(offset)
            if tuple(stamp(tracks)) != identity[1]:
                raise ValueError('RESULT_CHANGED_DURING_INDEX')
            INDICES[identity] = offsets
            while len(INDICES) > 4:
                INDICES.popitem(last=False)
        INDICES.move_to_end(identity)
        rows = []
        with tracks.open('rb') as stream:
            for offset in INDICES[identity].get(frame, []):
                stream.seek(offset)
                rows.append(json.loads(stream.readline()))
        return rows
