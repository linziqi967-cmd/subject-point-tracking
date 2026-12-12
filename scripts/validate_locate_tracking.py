"""Replay the visually reviewed green-jacket candidate into a separate 24-frame SAM job."""
import time
from subject_point_tracking import core
from subject_point_tracking.localize import confirm

report=core.read(core.ROOT/'docs/locate-performance.json')
case=next(c for c in report['cases'] if c['name']=='complex_slow')
assert case['status']=='completed'
result=case['result']
assert len(result['candidates'])==1
# Reviewed in output/playwright/locate-comparison.png: left person in a green jacket, no other person included.
candidate_id=result['candidates'][0]['candidate_id']
receipt=confirm(result['localization_id'],candidate_id,result['source_video'],result['frame'],3)
request=dict(video=result['source_video'],backend='sam2',device='cuda',start_frame=0,end_frame=23,
             direction='both',prompts=[receipt['prompt']],localization_id=result['localization_id'],
             targets=[{'object_id':3,'name':'绿色外套目标','color':'#AF52DE'}],seed=0)
deadline=time.monotonic()+330
announced=False
while True:
    try:
        submitted=core.start(request)
        break
    except RuntimeError as exc:
        if not any(code in str(exc) for code in ('LOCATE_BUSY','GPU_BUSY','LOCATE_SHUTDOWN_PENDING')) or time.monotonic()>deadline:
            raise
        if not announced:
            print('Waiting for existing user work; no validation GPU job queued.',flush=True);announced=True
        time.sleep(2)
output=core.ROOT/'docs/locate-tracking-validation.json'
evidence=dict(status='RUNNING',candidate_review='PASSED: inspected comparison image before explicit selection',
              confirmation=receipt,request=request,job_id=submitted['job_id'],visual_review='PENDING')
core.atomic(output,evidence)
print('Tracking validation:',submitted['job_id'],flush=True)
last=None
while True:
    state=core.status(submitted['job_id'])
    if state.get('stage')!=last:
        print(state.get('stage'),state.get('processed_frames',0),flush=True);last=state.get('stage')
    if state['status'] in core.TERMINAL:break
    time.sleep(2)
assert state['status']=='completed',state.get('error')
assert state['request']['prompts'][0]['object_id']==3
assert state['request']['prompts'][0]['frame']==result['frame']
assert state['request']['direction']=='both' and state['processing_range']==[0,23]
assert state['source_fingerprint']==result['source_fingerprint']
evidence.update(status='RUNTIME_TESTED',processed_frames=state['processed_frames'],
                elapsed_seconds=state['elapsed_seconds'],technical_qc=core.read(core.job_dir(submitted['job_id'])/'qc_report.json'))
core.atomic(output,evidence)
print('PASS: source hash, target ID 3, reference frame, both direction, 24 frames; visual playback pending',flush=True)
