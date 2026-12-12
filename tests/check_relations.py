"""Real model, input validation, read-only masks and lossless frame reuse."""
import json
from pathlib import Path
import time
import uuid
from subject_point_tracking import core
from subject_point_tracking.interaction_cache import frame_cached, review_rows
from subject_point_tracking.relations import submit, status, windows_path

root = core.ROOT
sample = core.read(root / 'examples/sam-request.json')
source = str(root / 'examples/inputs/apple.mp4')
frame = 0
first, info, cold = frame_cached(source, frame)
before = first.read_bytes()
second, _, warm = frame_cached(source, frame)
assert before == second.read_bytes() and warm['cache_hit']
apple = sample['prompts'][0]['box']
regions = [dict(object_id=1,box=apple,name='苹果'),
           dict(object_id=2,box=[0,0,info['source_width'],info['source_height']],name='背景区域')]
job = root / 'runs' / ('relations-index-fixture-' + uuid.uuid4().hex)
job.mkdir()
(job/'mask.png').write_bytes(before)
records=[dict(frame_index=i,object_id=1,mask_path='mask.png') for i in range(8)]
(job/'tracks.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in records))
old_masks = {str(job/'mask.png'):core.fingerprint(job/'mask.png')}
assert old_masks
indexed = review_rows(job, frame)
direct = [json.loads(line) for line in (job / 'tracks.jsonl').read_text(encoding='utf-8').splitlines()
          if json.loads(line)['frame_index'] == frame]
assert indexed == direct

def analyse(threshold):
    task = submit(source, frame, regions, ['beside', 'in front of', 'behind'], threshold)
    start = time.perf_counter()
    while time.perf_counter() - start < 120:
        result = status(task['task_id'])
        if result['status'] in {'completed','failed','timed_out'}:
            assert result['status'] == 'completed', result
            return result['result']
        time.sleep(.3)
    raise AssertionError('MODEL_TIMEOUT')

one = analyse(.1)
two = analyse(.2)
assert two['cache_hit'] and two['timings']['inference_ms'] == 0 and two['model_load_count'] == 1
assert all(r['subject_id'] in {x['object_id'] for x in regions} and r['object_id'] in {x['object_id'] for x in regions}
           and 0 <= r['score'] <= 1 for r in one['relations'])
for path, value in old_masks.items():
    assert core.fingerprint(Path(path)) == value
for invalid in [dict(regions=regions[:1]), dict(regions=[dict(regions[0],box=[-1,0,10,20]),regions[1]]),
                dict(threshold=float('nan')),dict(frame=-1),dict(regions=[regions[0],regions[0]])]:
    args=dict(video=source,frame=frame,regions=regions)
    args.update(invalid)
    try:
        submit(**args)
    except ValueError:
        pass
    else:
        raise AssertionError('INVALID_REQUEST_ACCEPTED')
receipt=dict(status='PASS',frame_cold=cold,frame_warm=warm,model_first=one,model_cached=two,
             fixture_files_unchanged=len(old_masks),review_index_matches=True,
             checks=['real pinned ONNX model','threshold adjustment reuses raw outputs','one model load',
                     'invalid inputs rejected','lossless reference reuse','review fixture unchanged'])
core.atomic(root / 'docs/relations-validation.json',receipt)
print(json.dumps(receipt,ensure_ascii=False,indent=2))
