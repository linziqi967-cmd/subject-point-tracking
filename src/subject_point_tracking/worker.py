"""Bounded model workers. Raw results survive errors and cooperative cancellation."""
import csv
import gc
import json
import math
import os
from pathlib import Path
import subprocess
import time
import traceback

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .pipeline import MaskWriter, prepared_segments, rgb_frames, target_metadata, merge_revision

from .core import ROOT, SCHEMA, atomic, fingerprint, job_dir, local_path, probe, read, require_model

class Cancelled(Exception):
    pass

def check_cancel(path):
    if (path / 'cancel.request').exists():
        raise Cancelled('Cancelled at a safe frame/window boundary')

def frame_path(path, index):
    return path / 'frames' / f'{index:08d}.png'

def decode(path, manifest):
    """FFmpeg autorotation and passthrough timestamps, one source frame per PNG."""
    req = manifest['request']
    info = probe(req['video'])
    lo, hi = req['start_frame'], req.get('end_frame', info['frame_count'] - 1)
    if lo >= info['frame_count'] or hi >= info['frame_count']:
        raise ValueError('FRAME_RANGE_OUT_OF_BOUNDS')
    if req['device'] == 'cpu' and (not req['allow_cpu'] or hi - lo + 1 > 60):
        raise ValueError('CPU_BOUNDED_ONLY: explicitly allow_cpu and select at most 60 frames')
    width, height = info['source_width'], info['source_height']
    if width < 2 or height < 2:
        raise ValueError('VIDEO_DIMENSIONS_TOO_SMALL')
    manifest.update(info, source_video=req['video'], source_fingerprint=fingerprint(req['video']),
                    processing_range=[lo, hi], coordinate_system='oriented_source_display_pixels_xy_top_left',
                    timestamp_mapping='decoded frame index -> original ffprobe best_effort_timestamp_time',
                    transforms={'encoded_to_display': {'rotation_degrees': info['rotation'], 'autorotate': True},
                                'display_to_export': {'scale': [1, 1], 'crop': [0, 0], 'padding': [0, 0]},
                                'sam_internal': 'predictor resizes to 1024 and returns logits at supplied frame resolution'},
                    quality_warnings=['No ground truth or identity confidence; engineering flags only',
                                      'Scene cut detection is a heuristic and can miss cuts',
                                      'Review required; SAM segmentation is not professional matting'])
    manifest['stage'] = 'decoding'
    if manifest.get('reuse') and manifest['source_fingerprint'] != manifest['reuse'].get('source_fingerprint', manifest['source_fingerprint']):
        raise ValueError('REUSE_UNAVAILABLE: source changed after correction submission')
    atomic(path / 'manifest.json', manifest)
    if req['backend'] == 'sam2':
        cuts = []
        previous = None
        with rgb_frames(req['video'], lo, hi, width, height, path / 'cut-scan.log', scale=(64, 64)) as frames:
            for index, rgb in frames:
                check_cancel(path)
                thumb = rgb.astype(np.float32) / 255
                if previous is not None and float(np.mean(np.abs(thumb-previous))) > req['cut_threshold']:
                    cuts.append(index)
                previous = thumb
        manifest['detected_cut_frames'] = cuts
        return lo, hi, cuts
    (path / 'frames').mkdir()
    command = ['ffmpeg', '-v', 'error', '-i', req['video'], '-map', '0:v:0', '-vf',
               f'select=between(n\\,{lo}\\,{hi})', '-frames:v', str(hi-lo+1), '-fps_mode', 'passthrough', '-f', 'rawvideo', '-pix_fmt', 'rgb24', 'pipe:1']
    cuts = []
    previous = None
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=(path / 'decode.log').open('w')) as proc:
        try:
            for index in range(lo, hi + 1):
                check_cancel(path)
                data = proc.stdout.read(width * height * 3)
                if len(data) != width * height * 3:
                    raise ValueError(f'DECODE_FRAME_MISMATCH at {index}; see decode.log')
                rgb = np.frombuffer(data, np.uint8).reshape(height, width, 3)
                Image.fromarray(rgb).save(frame_path(path, index))
                if (index-lo) % 24 == 0 or index == hi:
                    manifest['decoded_frames'] = index-lo+1
                    atomic(path / 'manifest.json', manifest)
                thumb = cv2.resize(rgb, (64, 64)).astype(np.float32) / 255
                difference = float(np.mean(np.abs(thumb - previous))) if previous is not None else 0
                if difference > req['cut_threshold']:
                    cuts.append(index)
                previous = thumb
            proc.stdout.close()
            if proc.wait() != 0:
                raise RuntimeError('FFMPEG_DECODE_FAILED')
        except BaseException:
            proc.kill()
            proc.wait()
            raise
    manifest['detected_cut_frames'] = cuts
    return lo, hi, cuts

def record_base(m, frame, segment, backend, revision):
    return {'schema_version': SCHEMA, 'job_id': m['job_id'], 'source_video': m['source_video'],
            'source_fingerprint': m['source_fingerprint'], 'source_width': m['source_width'],
            'source_height': m['source_height'], 'frame_index': frame, 'source_timestamp': m['timestamps'][frame],
            'segment_id': segment, 'backend': backend, 'backend_revision': revision,
            'model_score': None, 'identity_confidence': None, 'identity_verified': False,
            'correction_history': m['correction_history']}

def append_record(path, rec):
    with (path / 'tracks.jsonl').open('a', encoding='utf-8') as f:
        f.write(json.dumps(rec, ensure_ascii=False, allow_nan=False) + '\n')

def validate_prompt(p, m):
    w, h = m['source_width'], m['source_height']
    for x, y in p.get('points', []):
        if not (0 <= x < w and 0 <= y < h):
            raise ValueError('PROMPT_POINT_OUT_OF_BOUNDS')
    if p.get('box'):
        x1, y1, x2, y2 = p['box']
        if not (0 <= x1 < x2 <= w and 0 <= y1 < y2 <= h):
            raise ValueError('PROMPT_BOX_OUT_OF_BOUNDS')

def run_sam(path, m, lo, hi, cuts, torch):
    from sam2.build_sam import build_sam2_video_predictor
    cfg = require_model('sam2')
    req = m['request']
    started = time.monotonic()
    model = build_sam2_video_predictor('configs/sam2.1/sam2.1_hiera_b+.yaml', str(ROOT / cfg['weights']),
                                      device=req['device'], apply_postprocessing=False)
    m['timings']['model_load_seconds'] = time.monotonic()-started
    m['backend'] = cfg
    prompts = req['prompts']
    for p in prompts:
        validate_prompt(p, m)
        if not lo <= p['frame'] <= hi:
            raise ValueError('PROMPT_FRAME_OUTSIDE_PROCESSING_RANGE')
        if p.get('mask'):
            m.setdefault('initial_mask_fingerprints', {})[p['mask']] = fingerprint(local_path(p['mask']))
    direction = req.get('direction', 'forward')
    tasks = []
    groups = 0
    for shot_a, shot_b in zip([lo]+cuts, cuts+[hi+1]):
        shot_prompts = [p for p in prompts if shot_a <= p['frame'] < shot_b]
        seeds = {}
        for p in shot_prompts:
            seeds[p['object_id']] = min(seeds.get(p['object_id'], p['frame']), p['frame'])
        if not seeds:
            for frame in range(shot_a, shot_b):
                rec = record_base(m, frame, groups, 'sam2.1', cfg['code_revision'])
                rec.update(object_id=None, bbox=None, mask_path=None, visibility=None,
                           tracking_state='needs_annotation', quality_flags=['REINITIALIZATION_REQUIRED_AFTER_CUT'])
                append_record(path, rec)
        for seed in sorted(set(seeds.values())):
            ids = {obj for obj, first in seeds.items() if first == seed}
            selected = [p for p in shot_prompts if p['object_id'] in ids]
            for reverse in ([False, True] if direction == 'both' else [direction == 'backward']):
                if reverse and seed == shot_a and direction == 'both':
                    continue
                if reverse:
                    bounds = sorted(set([shot_a, seed]+[p['frame'] for p in selected if p['frame'] <= seed]))
                    for a, b in list(zip(bounds, bounds[1:])):
                        bounds.extend(range(b-req['max_frames_per_segment']+1, a, -req['max_frames_per_segment']+1))
                    bounds = sorted(set(bounds), reverse=True)
                    ranges = [(b, a) for a, b in zip(bounds, bounds[1:])]
                    if not ranges:
                        ranges = [(seed, seed)]
                else:
                    bounds = sorted(set([seed, shot_b-1]+[p['frame'] for p in selected]))
                    for a, b in list(zip(bounds, bounds[1:])):
                        bounds.extend(range(a+req['max_frames_per_segment']-1, b, req['max_frames_per_segment']-1))
                    bounds = sorted(set(bounds))
                    ranges = list(zip(bounds, bounds[1:])) or [(seed, seed)]
                for part, (a, end) in enumerate(ranges):
                    tasks.append({'a': a, 'end': end, 'reverse': reverse, 'group': groups,
                                  'prompts': selected, 'first': part == 0,
                                  'last': part == len(ranges)-1, 'seed': seed})
                groups += 1
    prepared = prepared_segments(path, m, [(i,t['a'],t['end']) for i,t in enumerate(tasks)], check_cancel)
    writer = MaskWriter(req.get('debug_output', False))
    carry, previous_areas, unresolved = {}, {}, set()
    emitted = set()
    m['pipeline'] = {'gpu_workers': 1, 'cpu_writers': 2, 'buffered_segments': 2,
                     'input_cache': 'JPEG quality 100, 4:4:4', 'raw_logits': writer.debug}
    try:
        for segment, (task, (directory, decode_seconds, cache, reused_cache)) in enumerate(zip(tasks, prepared)):
            check_cancel(path)
            m['timings']['decode_seconds'] += decode_seconds
            m.setdefault('input_cache', {}).update(cache)
            if reused_cache:
                m['reused_input_frames'] = m.get('reused_input_frames',0)+len(cache)
            a, end, reverse = task['a'], task['end'], task['reverse']
            anchor = end if reverse else a
            if task['first']:
                carry, previous_areas, unresolved = {}, {}, set()
            local_prompts = [p for p in task['prompts'] if p['frame'] == anchor]
            free = torch.cuda.mem_get_info()[0] if req['device'] == 'cuda' else 0
            needed = (end-a+1)*3*1024*1024*4 + 5*1024**3
            offload = free < needed
            m['offload_state_to_cpu'] = offload
            step_started = time.monotonic()
            state = model.init_state(video_path=str(directory), offload_video_to_cpu=offload,
                                     offload_state_to_cpu=offload, async_loading_frames=False)
            for obj, mask in carry.items():
                model.add_new_mask(state, frame_idx=anchor-a, obj_id=obj, mask=mask)
            for p in local_prompts:
                obj = p['object_id']
                unresolved.discard(obj)
                if p.get('mask'):
                    mask = np.asarray(Image.open(local_path(p['mask'])).convert('L')) > 0
                    if mask.shape != (m['source_height'], m['source_width']):
                        raise ValueError('INITIAL_MASK_DIMENSIONS_MISMATCH')
                    model.add_new_mask(state, frame_idx=anchor-a, obj_id=obj, mask=mask)
                else:
                    model.add_new_points_or_box(state, frame_idx=anchor-a, obj_id=obj,
                        points=np.array(p['points'], dtype=np.float32) if p.get('points') else None,
                        labels=np.array(p['labels'], dtype=np.int32) if p.get('points') else None,
                        box=np.array(p['box'], dtype=np.float32) if p.get('box') else None)
            m['timings']['state_prepare_seconds'] += time.monotonic()-step_started
            new_carry = {}
            generator = iter(model.propagate_in_video(state, start_frame_idx=anchor-a, reverse=reverse))
            while True:
                step_started = time.monotonic()
                try:
                    relative, ids, logits = next(generator)
                except StopIteration:
                    break
                raw = logits.float().cpu().numpy()
                m['timings']['inference_seconds'] += time.monotonic()-step_started
                check_cancel(path)
                frame = a+relative
                for offset, obj in enumerate(ids):
                    obj = int(obj)
                    mask = raw[offset,0] > 0
                    area = int(mask.sum())
                    flags = []
                    previous = previous_areas.get(obj)
                    if not area:
                        flags.append('EMPTY_MASK')
                        unresolved.add(obj)
                    if previous and area and max(previous/area, area/previous) > req['mask_area_jump_ratio']:
                        flags.append('AREA_JUMP_HEURISTIC')
                        unresolved.add(obj)
                    if frame == anchor and obj in carry:
                        union = np.logical_or(mask, carry[obj]).sum()
                        if union and np.logical_and(mask, carry[obj]).sum()/union < .8:
                            flags.append('OVERLAP_DISAGREEMENT_HEURISTIC')
                            unresolved.add(obj)
                    if obj in unresolved and area:
                        flags.append('UNCONFIRMED_RECOVERY_OR_IDENTITY')
                    previous_areas[obj] = area
                    edge = a if reverse else end
                    if frame == edge:
                        new_carry[obj] = mask
                        if not task['last']:
                            continue
                    if (frame,obj) in emitted:
                        continue
                    emitted.add((frame,obj))
                    filename = path / 'masks' / str(obj) / f'{frame:08d}.png'
                    writer.submit(filename, mask, raw[offset,0])
                    yy, xx = np.where(mask)
                    bbox = [int(xx.min()),int(yy.min()),int(xx.max())+1,int(yy.max())+1] if area else None
                    rec = record_base(m, frame, segment, 'sam2.1', cfg['code_revision'])
                    rec.update(object_id=obj, target=target_metadata(req,obj), bbox=bbox,
                               mask_path=str(filename.relative_to(path)), visibility=None,
                               tracking_state='lost' if not area else 'uncertain' if obj in unresolved else 'tracked',
                               quality_flags=flags, mask_area=area, alpha_source='segmentation_proxy',
                               postprocessing={'enabled':False,'threshold':0.0,'connected_component_removal':False})
                    append_record(path,rec)
                m['processed_frames'] = len({f for f,_ in emitted})
                m['progress'] = round((segment+(abs(frame-anchor)+1)/(end-a+1))/max(1,len(tasks)),4)
                atomic(path / 'manifest.json',m)
            carry = new_carry
            del state
            gc.collect()
    finally:
        prepared.close()
        writer.close()
        m['timings']['result_compression_seconds'] = writer.seconds
    del model


def run_points(path, m, lo, hi, cuts, torch):
    from cotracker.predictor import CoTrackerOnlinePredictor, CoTrackerPredictor
    req = m['request']
    cfg = require_model('cotracker_' + req['mode'])
    m['backend'] = cfg
    w, h = m['source_width'], m['source_height']
    scale = min(1, req['max_side'] / max(w, h))
    pw, ph = max(2, round(w * scale)), max(2, round(h * scale))
    sx, sy = (pw - 1) / (w - 1), (ph - 1) / (h - 1)
    m['transforms']['point_proxy'] = {'size': [pw, ph], 'forward_scale': [sx, sy], 'inverse_scale': [1 / sx, 1 / sy], 'align_corners': True}
    queries = req['queries'].copy()
    if req.get('grid_roi'):
        x1, y1, x2, y2 = req['grid_roi']
        if not (0 <= x1 < x2 < w and 0 <= y1 < y2 < h):
            raise ValueError('GRID_ROI_OUT_OF_BOUNDS')
        next_id = max([q['point_id'] for q in queries], default=0) + 1
        for y in np.linspace(y1, y2, req['grid_size']):
            for x in np.linspace(x1, x2, req['grid_size']):
                queries.append({'point_id': next_id, 'frame': lo, 'x': float(x), 'y': float(y)})
                next_id += 1
    if len(queries) > 1024:
        raise ValueError('POINT_LIMIT_1024')
    for q in queries:
        if not (lo <= q['frame'] <= hi and 0 <= q['x'] < w and 0 <= q['y'] < h):
            raise ValueError('QUERY_OUT_OF_BOUNDS')
    def tensor(indices):
        tick = time.monotonic()
        frames = [cv2.resize(np.asarray(Image.open(frame_path(path, i))), (pw, ph)) for i in indices]
        result = torch.from_numpy(np.stack(frames)).permute(0, 3, 1, 2)[None].float().to(req['device'])
        m['timings']['state_prepare_seconds'] += time.monotonic()-tick
        return result
    all_rows = []
    for segment, (a, b) in enumerate(zip([lo] + cuts, cuts + [hi + 1])):
        selected = [q for q in queries if a <= q['frame'] < b]
        if not selected:
            for frame in range(a, b):
                rec = record_base(m, frame, segment, 'cotracker3', cfg['code_revision'])
                rec.update(point_id=None, coordinates=None, visibility=False, tracking_state='lost',
                           quality_flags=['REINITIALIZATION_REQUIRED_AFTER_CUT'])
                append_record(path, rec)
            continue
        qt = torch.tensor([[[q['frame'] - a, q['x'] * sx, q['y'] * sy] for q in selected]], device=req['device'])
        if req['mode'] == 'offline':
            if b - a > req['max_frames_per_segment']:
                raise ValueError('OFFLINE_FRAME_LIMIT: select online mode for longer shots')
            tick = time.monotonic()
            model = CoTrackerPredictor(checkpoint=str(ROOT / cfg['weights']), v2=False, offline=True, window_len=60).to(req['device'])
            m['timings']['model_load_seconds'] += time.monotonic()-tick
            check_cancel(path)
            video_tensor = tensor(range(a,b))
            tick = time.monotonic()
            tracks, visible = model(video_tensor, queries=qt, backward_tracking=True)
            if req['device']=='cuda':
                torch.cuda.synchronize()
            m['timings']['inference_seconds'] += time.monotonic()-tick
            del video_tensor
            emit_until = b - a
            windows = [(0, emit_until, tracks, visible)]
        else:
            tick = time.monotonic()
            model = CoTrackerOnlinePredictor(checkpoint=str(ROOT / cfg['weights']), v2=False, window_len=16).to(req['device'])
            m['timings']['model_load_seconds'] += time.monotonic()-tick
            model(tensor(range(a, min(b, a + 1))), is_first_step=True, queries=qt, add_support_grid=True)
            def online_windows(model=model):
                emitted = 0
                for start in range(a, b, model.step):
                    check_cancel(path)
                    end = min(b, start + 2 * model.step)
                    if start > a and start + model.step >= b:
                        break
                    video_tensor = tensor(range(start,end))
                    tick = time.monotonic()
                    tr, vi = model(video_tensor, add_support_grid=True)
                    if req['device']=='cuda':
                        torch.cuda.synchronize()
                    m['timings']['inference_seconds'] += time.monotonic()-tick
                    del video_tensor
                    stable_end = end - a if end == b else start - a + model.step
                    yield emitted, stable_end, tr, vi
                    emitted = stable_end
            windows = online_windows()
        seen_hidden = set()
        for start, end, tracks, visible in windows:
            check_cancel(path)
            xy = tracks[0].float().cpu().numpy()
            vi = visible[0].cpu().numpy().astype(bool)
            for relative in range(start, end):
                frame = a + relative
                for index, q in enumerate(selected):
                    x, y = float(xy[relative, index, 0] / sx), float(xy[relative, index, 1] / sy)
                    finite = math.isfinite(x) and math.isfinite(y)
                    is_visible = bool(vi[relative, index]) and finite and frame >= q['frame']
                    out = finite and not (0 <= x < w and 0 <= y < h)
                    flags = []
                    if frame == q['frame']:
                        seen_hidden.discard(q['point_id'])
                    if not is_visible:
                        seen_hidden.add(q['point_id'])
                    if is_visible and q['point_id'] in seen_hidden:
                        flags.append('REAPPEARANCE_NOT_IDENTITY_VERIFIED')
                    state = ('out_of_frame' if out else 'lost' if not finite else 'occluded' if not is_visible
                             else 'uncertain' if flags else 'tracked')
                    rec = record_base(m, frame, segment, 'cotracker3', cfg['code_revision'])
                    rec.update(point_id=q['point_id'], target=target_metadata(req,q['point_id']), coordinates=[x, y] if finite else None,
                               visibility=is_visible, reliable_anchor=is_visible and state == 'tracked',
                               tracking_state=state, quality_flags=flags)
                    append_record(path, rec)
                    all_rows.append([frame, m['timestamps'][frame], segment, q['point_id'], x if finite else None,
                                     y if finite else None, is_visible, state])
            m['progress'] = round((a + end - lo) / (hi - lo + 1), 4)
            atomic(path / 'manifest.json', m)
        del model, windows, tracks, visible
        gc.collect()
        if req['device'] == 'cuda':
            torch.cuda.empty_cache()
    tick = time.monotonic()
    with (path / 'points.csv').open('w', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['frame_index', 'source_timestamp', 'segment_id', 'point_id', 'x', 'y', 'visibility', 'tracking_state'])
        writer.writerows(all_rows)
    # Numeric columns only: no pickled object arrays are required to consume NPZ.
    np.savez_compressed(path / 'points.npz', columns=np.array(['frame', 'timestamp', 'segment', 'point_id', 'x', 'y', 'visibility']),
                        data=np.array([row[:7] for row in all_rows], dtype=float))
    m['timings']['result_compression_seconds'] += time.monotonic()-tick

def preview(path, m):
    records = {}
    counts = {}
    with (path / 'tracks.jsonl').open(encoding='utf-8') as f:
        for line in f:
            rec = json.loads(line)
            records.setdefault(rec['frame_index'], []).append(rec)
            counts[rec['tracking_state']] = counts.get(rec['tracking_state'], 0) + 1
    anomalies = []
    trails = {}
    font_path = Path('C:/Windows/Fonts/msyh.ttc' if os.name == 'nt' else '/mnt/c/Windows/Fonts/msyh.ttc')
    font = ImageFont.truetype(str(font_path),18) if font_path.exists() else ImageFont.load_default()
    lo, hi = m['processing_range']
    stamps = m['timestamps']
    durations = np.diff(stamps[lo:hi+1])
    fps = m['avg_frame_rate']
    filters = 'pad=ceil(iw/2)*2:ceil(ih/2)*2'
    if len(durations) and np.max(np.abs(durations-durations[0])) > 0.00001:
        def timestamp_expression(a, b):
            if b-a == 1:
                return str(round((stamps[lo+a]-stamps[lo])*1000000))
            mid = (a+b)//2
            return f'if(lt(N,{mid}),{timestamp_expression(a,mid)},{timestamp_expression(mid,b)})'
        filters += ",settb=1/1000000,setpts='"+timestamp_expression(0,hi-lo+1)+"'"
    filter_file = path / 'preview.filter'
    filter_file.write_text(filters)
    filter_args = ['-vf', filters]
    if len(filters) > 8192:
        version = subprocess.check_output(['ffmpeg','-version'],text=True).splitlines()[0]
        import re
        major = int(re.search(r'ffmpeg version (?:n)?(\d+)',version)[1])
        filter_args = ['-/filter:v' if major >= 8 else '-filter_script:v',str(filter_file)]
    command = ['ffmpeg', '-v', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s',
               f"{m['source_width']}x{m['source_height']}", '-r', fps, '-i', 'pipe:0',
               *filter_args, '-fps_mode', 'vfr', '-enc_time_base:v', '1:1000000', '-c:v', 'libx264', '-crf', '18',
               '-pix_fmt', 'yuv420p', '-movflags', '+faststart', str(path / 'preview.mp4')]
    with (path / 'preview.log').open('w') as log, subprocess.Popen(command, stdin=subprocess.PIPE, stderr=log) as encoder:
      try:
       with rgb_frames(m['source_video'], lo, hi, m['source_width'], m['source_height'], path / 'preview-decode.log') as frames:
        for frame, original in frames:
         check_cancel(path)
         rgb = original.copy()
         union = np.zeros(rgb.shape[:2], bool)
         for r in records.get(frame, []):
             obj = r.get('object_id') or r.get('point_id') or 0
             meta = target_metadata(m['request'], obj or 1)
             color = tuple(bytes.fromhex(meta['color'][1:]))
             flags = [f for f in r.get('quality_flags', []) if f != 'SEGMENT_REINITIALIZED_FROM_OVERLAP_MASK']
             if r.get('visibility') is False:
                 flags.append('POINT_NOT_VISIBLE')
             if flags:
                 anomalies.append({'frame': frame, 'object_id': obj, 'flags': flags})
             if r.get('mask_path'):
                 mask = np.array(Image.open(path / r['mask_path'])) > 0
                 union |= mask
                 rgb[mask] = (rgb[mask] * .55 + np.array(color) * .45).astype(np.uint8)
                 contours, _ = cv2.findContours(mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                 cv2.drawContours(rgb, contours, -1, color, 1)
                 if r['bbox']:
                     cv2.putText(rgb, f'ID {obj} {r["tracking_state"]}', tuple(r['bbox'][:2]), cv2.FONT_HERSHEY_SIMPLEX, .45, color, 1)
             if r.get('coordinates'):
                 x, y = map(round, r['coordinates'])
                 trail = trails.setdefault((r['segment_id'], obj), [])
                 if r['visibility']:
                     trail.append((x, y))
                     del trail[:-12]
                     if len(trail) > 1:
                         cv2.polylines(rgb, [np.asarray(trail, np.int32)], False, color, 1)
                 else:
                     trail.clear()
                 if 0 <= x < rgb.shape[1] and 0 <= y < rgb.shape[0]:
                     cv2.circle(rgb, (x, y), 4, color, -1 if r['visibility'] else 1)
                     cv2.putText(rgb, str(obj), (x + 5, y), cv2.FONT_HERSHEY_SIMPLEX, .4, color, 1)
         cv2.putText(rgb, f'frame {frame}  source {m["timestamps"][frame]:.6f}s', (6, 18), cv2.FONT_HERSHEY_SIMPLEX, .45, (255, 255, 255), 1)
         labeled = Image.fromarray(rgb)
         pen = ImageDraw.Draw(labeled)
         for rec in records.get(frame, []):
             if rec.get('bbox') and rec.get('object_id'):
                 meta = target_metadata(m['request'],rec['object_id'])
                 x,y = rec['bbox'][:2]
                 pen.text((x,max(0,y-24)),f"{meta['name']} · ID {meta['object_id']}",font=font,fill=meta['color'],stroke_width=1,stroke_fill='black')
         encoder.stdin.write(np.asarray(labeled).tobytes())
         if frame in {lo, (lo + hi) // 2, hi}:
             for name, value in [('black', 0), ('white', 255)]:
                 bg = np.full_like(original, value)
                 bg[union] = original[union]
                 Image.fromarray(bg).save(path / f'review-{frame:08d}-{name}.png')
 
       encoder.stdin.close()
       if encoder.wait() != 0:
           raise RuntimeError('PREVIEW_ENCODE_FAILED: see preview.log')
      except BaseException:
       encoder.stdin.close()
       encoder.kill()
       encoder.wait()
       raise
    m['anomaly_summary'] = {'event_count': len(anomalies), 'frame_count': len({a['frame'] for a in anomalies})}
    atomic(path / 'anomalies.json', {'events': anomalies, 'kind': 'engineering_heuristics_not_confidence'})
    qc = {'schema_version': SCHEMA, 'status_counts': counts, 'ground_truth_metrics': None,
          'visual_review': 'PENDING', 'source_frame_count': hi - lo + 1, 'frames_with_records': len(records),
          'preview_audio': 'not included', 'preview_time_origin': m['timestamps'][lo],
          'preview_note': 'Direct RGB pipe; source timestamps, no duplicate final frame.',
          'identity_validation': 'not established by model scores', 'detected_cut_frames': m['detected_cut_frames']}
    atomic(path / 'qc_report.json', qc)

def execute(job_id):
    path = job_dir(job_id)
    m = read(path / 'manifest.json')
    start = time.monotonic()
    try:
        # One plugin-owned GPU job at a time. File locking releases even after a process crash.
        import portalocker
        with (ROOT / 'runs/worker.lock').open('w') as lock:
            while True:
                check_cancel(path)
                try:
                    portalocker.lock(lock, portalocker.LOCK_EX | portalocker.LOCK_NB)
                    break
                except portalocker.LockException:
                    if time.monotonic()-start > 5:
                        raise RuntimeError('GPU_BUSY: 其他任务正在使用 GPU；未无限排队。')
                    time.sleep(.25)
            m.update(status='running', started_at=time.time(), queue_wait_seconds=time.monotonic()-start, device=m['request']['device'],
                     software_fingerprint={p.name: fingerprint(p) for p in Path(__file__).parent.glob('*.py')})
            atomic(path / 'manifest.json', m)
            import torch
            torch.set_num_threads(8)
            torch.manual_seed(m['request']['seed'])
            np.random.seed(m['request']['seed'])
            if m['request']['device'] == 'cuda':
                if not torch.cuda.is_available():
                    raise RuntimeError('BACKEND_UNAVAILABLE: GPU unavailable; no automatic CPU fallback')
                torch.cuda.reset_peak_memory_stats()
                m['device_name'] = torch.cuda.get_device_name()
                if torch.version.hip:
                    # ROCm fused attention requires validation per GPU; use the portable math kernel.
                    torch.backends.cuda.enable_flash_sdp(False)
                    torch.backends.cuda.enable_mem_efficient_sdp(False)
                    torch.backends.cuda.enable_cudnn_sdp(False)
                    m['attention_backend'] = 'math'
            m['timings'] = dict(decode_seconds=0.0, model_load_seconds=0.0, state_prepare_seconds=0.0,
                                inference_seconds=0.0, result_compression_seconds=0.0, preview_encode_seconds=0.0)
            tick = time.monotonic()
            lo, hi, cuts = decode(path, m)
            m['timings']['decode_seconds'] += time.monotonic()-tick
            m['stage'] = 'tracking'
            atomic(path / 'manifest.json', m)
            with torch.inference_mode():
                if m['request']['backend'] == 'sam2':
                    run_sam(path, m, lo, hi, cuts, torch)
                else:
                    run_points(path, m, lo, hi, cuts, torch)
            check_cancel(path)
            merge_revision(path, m)
            m['stage'] = 'exporting'
            atomic(path / 'manifest.json', m)
            tick = time.monotonic()
            preview(path, m)
            m['timings']['preview_encode_seconds'] = time.monotonic()-tick
            m.update(status='completed', progress=1)
            if m['request']['device'] == 'cuda':
                m['peak_gpu_allocated_bytes'] = torch.cuda.max_memory_allocated()
    except Cancelled as e:
        m.update(status='cancelled', error=str(e))
    except Exception as e:
        m.update(status='failed', error=f'{type(e).__name__}: {e}')
        traceback.print_exc()
    finally:
        if os.name == 'nt':
            import psutil
            memory = psutil.Process().memory_info()
            m['peak_process_rss_kib'] = getattr(memory, 'peak_wset', memory.rss) // 1024
        else:
            import resource
            m['peak_process_rss_kib'] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        m['elapsed_seconds'] = time.monotonic() - start
        m.setdefault('timings', {})['total_seconds'] = m['elapsed_seconds']
        m['review_status'] = 'PENDING'
        m['processing_seconds'] = m['elapsed_seconds']-m.get('queue_wait_seconds',0)
        m['finished_at'] = time.time()
        m['outputs'] = [str(p.relative_to(path)) for p in path.rglob('*') if p.is_file() and not p.name.endswith('.tmp')]
        atomic(path / 'manifest.json', m)
