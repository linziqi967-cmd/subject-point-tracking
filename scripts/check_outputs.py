import json
from pathlib import Path
from PIL import Image
import numpy as np
from subject_point_tracking import core

root = Path(__file__).resolve().parents[1]
evidence = core.read(root/'docs/validation.json')
results = {}
for name, entry in evidence['tests'].items():
    if not entry.get('job_id') or entry.get('status') != 'completed':
        continue
    path = core.job_dir(entry['job_id'])
    m = core.read(path/'manifest.json')
    records = [json.loads(line) for line in (path/'tracks.jsonl').read_text().splitlines()]
    keys = set()
    for r in records:
        key = (r['frame_index'],r.get('object_id'),r.get('point_id'))
        assert key not in keys, key
        keys.add(key)
        assert r['source_timestamp']==m['timestamps'][r['frame_index']]
        if r.get('mask_path'):
            assert Image.open(path/r['mask_path']).size==(m['source_width'],m['source_height'])
        if r.get('point_id'):
            assert isinstance(r['visibility'],bool)
    if (path/'points.npz').exists():
        with np.load(path/'points.npz',allow_pickle=False) as points:
            assert points['data'].shape[1]==7
    results[name]={'records':len(records),'timestamps_dimensions_unique_ids_visibility':'PASSED'}
evidence['data_checks']=results
evidence['engineering']={'plugin_validator':'PASSED','skill_validator':'PASSED','lint':'PASSED','wheel':'PASSED',
    'cli_other_cwd':'PASSED','ui_reference_frame_and_drag_annotation':'PASSED',
    'full_ui_all_controls':'NOT_FULLY_TESTED','type_checks':'Pydantic request validation tested; static type pass not completed'}
core.atomic(root/'docs/validation.json',evidence)
print(json.dumps(results,indent=2))
