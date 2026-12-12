"""Submit the two remaining real checks through the existing local UI API."""
import json
from pathlib import Path
import re
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
BASE = 'http://127.0.0.1:8765/'
html = urllib.request.urlopen(BASE, timeout=10).read().decode()
token = re.search(r"'X-SPT-Token'\s*:\s*'([^']+)'", html)[1]

def api(action, data):
    request = urllib.request.Request(BASE+'api/'+action, json.dumps(data).encode(),
              {'Content-Type':'application/json','X-SPT-Token':token})
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.load(response)

record = ROOT/'docs/upgrade-check-jobs.json'
if record.exists():
    print(record.read_text(encoding='utf-8'))
else:
    correction = api('correct', {'job_id':'00000000000000000000000000000006',
        'prompts':[{'object_id':1,'frame':3,'box':[455,80,865,678]}],
        'target_ids':[1], 'start_frame':2, 'end_frame':5})
    multi = api('start',json.loads((ROOT/'examples/upgrade-multi-full.json').read_text(encoding='utf-8')))
    result = {'correction':correction,'multi':multi}
    record.write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result))
