"""Check real multi-object results and byte-preserving partial correction."""
import json
from pathlib import Path
from collections import Counter
import cv2
import numpy as np
from PIL import Image, ImageDraw
from subject_point_tracking.core import atomic, fingerprint

ROOT = Path(__file__).resolve().parents[1]
def read(p):
    return json.loads(p.read_text(encoding='utf-8'))
def rows(p):
    return [json.loads(line) for line in (p/'tracks.jsonl').read_text(encoding='utf-8').splitlines()]
jobs = read(ROOT/'docs/upgrade-check-jobs.json')
multi = ROOT/'runs'/jobs['multi']['job_id']
revision = ROOT/'runs'/jobs['correction']['job_id']
parent = ROOT/'runs/00000000000000000000000000000006'
assert read(multi/'manifest.json')['status']=='completed'
assert read(revision/'manifest.json')['status']=='completed'
records = rows(multi)
assert len(records)==876
assert {(r['frame_index'],r['object_id']) for r in records}=={(f,i) for f in range(438) for i in (1,2)}
assert len({r['target']['color'] for r in records})==2
front = [r for r in records if r['object_id']==1]
rear = [r for r in records if r['object_id']==2]
assert all(r['mask_area'] for r in front)
assert rear[-1]['mask_area']==0 and 'EMPTY_MASK' in rear[-1]['quality_flags']
assert all(r['identity_confidence'] is None for r in records)
for r in rows(parent):
    if r['object_id']==1 and 2<=r['frame_index']<=5:
        continue
    assert fingerprint(parent/r['mask_path'])==fingerprint(revision/r['mask_path'])
assert len(rows(revision))==16
assert read(revision/'manifest.json')['recomputed_range']==[2,5]
assert read(revision/'manifest.json')['recomputed_target_ids']==[1]
assert (parent/'preview.mp4').is_file()

samples=[0,120,200,239,300,437]
sheet=Image.new('RGB',(960,3*294),'#eeeeee')
cap=cv2.VideoCapture(str(multi/'preview.mp4'))
for i,frame in enumerate(samples):
    cap.set(cv2.CAP_PROP_POS_FRAMES,frame)
    ok,bgr=cap.read()
    assert ok
    tile=Image.fromarray(cv2.cvtColor(bgr,cv2.COLOR_BGR2RGB)).resize((480,270))
    x,y=(i%2)*480,(i//2)*294
    sheet.paste(tile,(x,y))
    ImageDraw.Draw(sheet).text((x+8,y+273),f'frame {frame}',fill='black')
cap.release()
sheet.save(ROOT/'docs/upgrade-multi-review.jpg')
base=ROOT/'runs/00000000000000000000000000000004'
ious=[]
for frame in samples:
    a=np.array(Image.open(base/f'masks/1/{frame:08d}.png'))>0
    b=np.array(Image.open(multi/f'masks/1/{frame:08d}.png'))>0
    ious.append(float(np.logical_and(a,b).sum()/np.logical_or(a,b).sum()))
assert min(ious)>.98
report={'status':'RUNTIME_TESTED','multi_job':multi.name,'correction_job':revision.name,'multi_frames':438,
        'mask_count':876,'front_empty_masks':0,'rear_state_counts':dict(Counter(r['tracking_state'] for r in rear)),
        'rear_first_empty_frame':next(r['frame_index'] for r in rear if not r['mask_area']),
        'multi_seconds':read(multi/'manifest.json')['elapsed_seconds'],
        'correction_range':[2,5],'correction_target_ids':[1],'retained_masks_byte_identical':12,
        'old_revision_preserved':True,'sample_front_iou_min':min(ious),'visual_review':'PENDING'}
atomic(ROOT/'docs/upgrade-results-validation.json',report)
print(json.dumps(report))
