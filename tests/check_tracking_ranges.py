"""Check early range initialization guard and decoder progress with real frames."""
from pathlib import Path
import tempfile
from subject_point_tracking import core
from subject_point_tracking.worker import decode

request = {'video': str(core.ROOT/'examples/inputs/apple.mp4'), 'backend': 'sam2',
           'device': 'cpu', 'allow_cpu': True, 'start_frame': 0, 'end_frame': 3,
           'prompts': [{'object_id': 1, 'frame': 2, 'box': [10, 10, 100, 100]}]}
try:
    core.start(request)
except ValueError as error:
    assert 'INITIAL_PROMPT_REQUIRED' in str(error), error
else:
    raise AssertionError('Missing initial prompt was accepted')
request['prompts'][0]['frame'] = 0
path = Path(tempfile.mkdtemp(prefix='validation-decode-', dir=core.RUNS))
assert path.resolve().is_relative_to(core.RUNS.resolve())
m = {'request': core.validate_request(request)}
lo, hi, cuts = decode(path, m)
assert (lo, hi) == (0, 3) and not (path/'frames').exists()
assert m['detected_cut_frames'] == []
assert m['stage'] == 'decoding'
print('PASS: early initial-prompt guard and real decoder progress', path)
