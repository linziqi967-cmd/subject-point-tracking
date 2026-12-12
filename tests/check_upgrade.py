"""Run with the project venv; validates saved real inference, no model rerun."""
import json
from pathlib import Path
import numpy as np
from PIL import Image
from subject_point_tracking.core import atomic

ROOT = Path(__file__).resolve().parents[1]
BASE = '00000000000000000000000000000004'
FULL = '00000000000000000000000000000005'
SHORT = '00000000000000000000000000000006'

def read(path):
    return json.loads(path.read_text(encoding='utf-8'))

def records(job):
    return [json.loads(s) for s in (ROOT/'runs'/job/'tracks.jsonl').read_text(encoding='utf-8').splitlines()]

def main():
    full = ROOT/'runs'/FULL
    m = read(full/'manifest.json')
    assert m['status'] == 'completed', m.get('error')
    assert m['source_fingerprint'] == read(ROOT/'runs'/BASE/'manifest.json')['source_fingerprint']
    rows = records(FULL)
    assert len(rows) == 438
    assert all(r['mask_area'] > 0 for r in rows)
    assert not list(full.glob('masks/**/*.raw.npz'))
    assert not (full/'preview_frames').exists() and not (full/'frames').exists()
    ious, differences = [], []
    for frame in range(438):
        name = f'masks/1/{frame:08d}.png'
        a = np.array(Image.open(ROOT/'runs'/BASE/name)) > 0
        b = np.array(Image.open(full/name)) > 0
        ious.append(float(np.logical_and(a,b).sum()/np.logical_or(a,b).sum()))
        differences.append(int(np.count_nonzero(a != b)))
    assert min(ious) >= .98, min(ious)
    short = records(SHORT)
    assert len(short) == 16
    assert {(r['frame_index'],r['object_id']) for r in short} == {(f,i) for f in range(8) for i in (1,2)}
    assert all(r['mask_area'] > 0 for r in short)
    report = {'status':'RUNTIME_TESTED', 'baseline_job':BASE,'full_job':FULL,'short_bidirectional_job':SHORT,
              'baseline_seconds':703.136675,'upgraded_seconds':m['elapsed_seconds'],
              'reduction_percent':(1-m['elapsed_seconds']/703.136675)*100,
              'mask_iou_min':min(ious),'mask_iou_mean':float(np.mean(ious)),
              'different_pixels_total':sum(differences),'new_empty_masks':0,
              'timings':m['timings'],'peak_gpu_bytes':m['peak_gpu_allocated_bytes'],
              'source_sha256':m['source_fingerprint'],'visual_review':'PENDING',
              'software':m['software_fingerprint']}
    atomic(ROOT/'docs/upgrade-validation.json',report)
    print(json.dumps(report,ensure_ascii=False))

if __name__ == '__main__':
    main()
