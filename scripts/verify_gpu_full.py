"""Validate the real full-video GPU job and preserve a compact review sheet."""
import json
from pathlib import Path
import subprocess
import sys
import time
from PIL import Image, ImageDraw

root = Path(__file__).resolve().parents[1]
job = sys.argv[1] if len(sys.argv)>1 else '00000000000000000000000000000003'
p = root/'runs'/job
deadline = time.monotonic()+900
while True:
    m = json.loads((p/'manifest.json').read_text(encoding='utf-8'))
    if m['status'] in {'completed', 'failed', 'cancelled', 'interrupted'}:
        break
    assert time.monotonic()<deadline, 'GPU_JOB_TIMEOUT'
    time.sleep(10)
assert m['status']=='completed', m.get('error')
assert m['device']=='cuda' and bool(m['device_name'])
assert m['processing_range']==[0,437] and m['peak_gpu_allocated_bytes']>0
rows=[json.loads(line) for line in (p/'tracks.jsonl').read_text().splitlines()]
assert len(rows)==438 and {r['frame_index'] for r in rows}==set(range(438))
assert len(list((p/'masks/1').glob('*.png')))==438
for row in rows:
    assert row.get('mask_area', 0)>10000, ('Lost visible cat',row['frame_index'])
    assert row['source_timestamp']==m['timestamps'][row['frame_index']]
    assert Image.open(p/row['mask_path']).size==(1280,720)
probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration','-of','json',str(p/'preview.mp4')]))
assert abs(float(probe['format']['duration'])-438/30)<.2
sheet=Image.new('RGB',(960,600),'#0b1523')
draw=ImageDraw.Draw(sheet)
for i,frame in enumerate([0,87,174,239,350,437]):
    im=Image.open(p/'preview_frames'/f'{frame:08d}.png').convert('RGB')
    im.thumbnail((480,270))
    x,y=(i%2)*480,(i//2)*200
    im.thumbnail((480,180))
    sheet.paste(im,(x,y))
    draw.text((x+5,y+182),f'Frame {frame} / 437',fill='white')
sheet.save(root/'docs/gpu-full-review.jpg')
evidence={k:m[k] for k in ['job_id','device','device_name','processing_range','elapsed_seconds','peak_gpu_allocated_bytes','source_fingerprint','software_fingerprint']}
evidence.update(status='RUNTIME_TESTED_GPU_FULL_VIDEO',mask_count=438,records=438,preview_seconds=float(probe['format']['duration']),
                contact_sheet='docs/gpu-full-review.jpg',visual_review='PENDING',
                ui_checks=['GPU default','full 438-frame range','end clamp 468 to 437','24-frame short test','irrelevant point mode hidden','start enabled after box'],
                source_reference='https://rocm.docs.amd.com/projects/radeon-ryzen/en/docs-6.4.2/docs/limitations.html')
(root/'docs/gpu-full-validation.json').write_text(json.dumps(evidence,indent=2),encoding='utf-8')
print(json.dumps({k:v for k,v in evidence.items() if k!='software_fingerprint'},indent=2))
